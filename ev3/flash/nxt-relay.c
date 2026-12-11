#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/socket.h>
#include <unistd.h>

/* Linux RFCOMM sockaddr and SPP channel, independent of libbluetooth. */
struct rfcomm_address {
    sa_family_t family;
    uint8_t address[6];
    uint8_t channel;
};

static int read_exact(int socket, void *buffer, size_t size)
{
    uint8_t *data = buffer;
    while (size) {
        ssize_t count = recv(socket, data, size, 0);
        if (count <= 0)
            return -1;
        data += count;
        size -= (size_t)count;
    }
    return 0;
}

static int connect_nxt(struct rfcomm_address *address)
{
    int link = socket(AF_BLUETOOTH, SOCK_STREAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 3);
    if (link < 0)
        return -1;
    if (connect(link, (struct sockaddr *)address, sizeof(*address)) < 0) {
        struct pollfd ready = {link, POLLOUT, 0};
        int error;
        socklen_t size = sizeof(error);
        if (errno != EINPROGRESS || poll(&ready, 1, 4000) != 1 ||
            getsockopt(link, SOL_SOCKET, SO_ERROR, &error, &size) < 0 || error) {
            close(link);
            return -1;
        }
    }
    if (fcntl(link, F_SETFL, 0) < 0) {
        close(link);
        return -1;
    }
    struct timeval timeout = {.tv_usec = 400000};
    setsockopt(link, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout));
    setsockopt(link, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof(timeout));
    return link;
}

static int send_motor(int link, uint8_t port, int power)
{
    /* NXT direct SET_OUTPUT_STATE, with brake and a 90-degree limit. */
    uint8_t frame[] = {12, 0, 0, 4, port, (uint8_t)power, power ? 3 : 2,
                       0, 0, power ? 0x20 : 0, power ? 90 : 0, 0, 0, 0};
    uint8_t reply[5];
    static const uint8_t acknowledgment[] = {3, 0, 2, 4, 0};
    if (send(link, frame, sizeof(frame), MSG_NOSIGNAL) != sizeof(frame) ||
        read_exact(link, reply, sizeof(reply)) < 0 ||
        memcmp(reply, acknowledgment, sizeof(reply)))
        return -1;
    return 0;
}

static void relay(int client)
{
    uint8_t hello[8];
    struct timeval idle = {.tv_sec = 5};
    setsockopt(client, SOL_SOCKET, SO_RCVTIMEO, &idle, sizeof(idle));
    setsockopt(client, SOL_SOCKET, SO_SNDTIMEO, &idle, sizeof(idle));
    if (read_exact(client, hello, sizeof(hello)) < 0 || hello[0] != 1 ||
        memcmp(hello + 1, "\x00\x16\x53", 3) || !hello[7] || hello[7] > 30)
        return;

    struct rfcomm_address destination = {.family = AF_BLUETOOTH, .channel = hello[7]};
    for (size_t i = 0; i < 6; i++)
        destination.address[i] = hello[6 - i];

    char lock_name[64];
    snprintf(lock_name, sizeof(lock_name), "/run/nxt-%02x%02x%02x",
             hello[4], hello[5], hello[6]);
    int lock = open(lock_name, O_CREAT | O_RDONLY | O_CLOEXEC, 0600);
    if (lock < 0)
        return;
    int link = flock(lock, LOCK_EX | LOCK_NB) == 0 ? connect_nxt(&destination) : -1;
    if (link < 0) {
        (void)write(client, "ERR\n", 4);
        close(lock);
        return;
    }
    idle.tv_sec = 0;
    idle.tv_usec = 650000;
    setsockopt(client, SOL_SOCKET, SO_RCVTIMEO, &idle, sizeof(idle));

    unsigned active = 0;
    if (write(client, "OK\n", 3) == 3) {
        for (;;) {
            struct timeval lease = {.tv_usec = active ? 650000 : 0};
            setsockopt(client, SOL_SOCKET, SO_RCVTIMEO, &lease, sizeof(lease));
            uint8_t command[2];
            if (read_exact(client, command, sizeof(command)) < 0)
                break;
            int power = (int8_t)command[1];
            unsigned port = command[0];
            if (port > 2 || power < -100 || power > 100)
                break;
            if (power)
                active |= 1U << port;
            if (send_motor(link, (uint8_t)port, power) < 0 || write(client, "OK\n", 3) != 3)
                break;
            if (!power)
                active &= ~(1U << port);
        }
    }
    for (uint8_t port = 0; port < 3; port++)
        if (active & (1U << port))
            (void)send_motor(link, port, 0);
    close(link);
    close(lock);
}

int main(void)
{
    signal(SIGPIPE, SIG_IGN);
    signal(SIGCHLD, SIG_IGN);
    int server = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (server < 0)
        return 1;
    int one = 1;
    setsockopt(server, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
    struct sockaddr_in address = {.sin_family = AF_INET, .sin_port = htons(16231)};
    inet_pton(AF_INET, "192.168.77.1", &address.sin_addr);
    if (bind(server, (struct sockaddr *)&address, sizeof(address)) < 0 || listen(server, 4) < 0)
        return 1;

    for (;;) {
        int client = accept4(server, NULL, NULL, SOCK_CLOEXEC);
        if (client < 0)
            return 1;
        /* Share four exclusive slots among children to bound radio and memory use. */
        for (int i = 0; i < 4; i++) {
            char path[] = "/run/comodo-relay-slot0";
            path[sizeof(path) - 2] = '0' + i;
            int slot = open(path, O_CREAT | O_RDONLY | O_CLOEXEC, 0600);
            if (slot < 0)
                break;
            if (flock(slot, LOCK_EX | LOCK_NB) == 0) {
                pid_t child = fork();
                if (child == 0) {
                    close(server);
                    relay(client);
                    close(client);
                    close(slot);
                    _exit(0);
                }
                close(slot);
                break;
            }
            close(slot);
        }
        close(client);
    }
}
