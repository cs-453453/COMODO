#define _POSIX_C_SOURCE 200809L

#include <arpa/inet.h>
#include <fcntl.h>
#include <glob.h>
#include <limits.h>
#include <poll.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

#ifndef MOTOR_CLASS
#define MOTOR_CLASS "/sys/class/tacho-motor"
#endif
#define LEASE_MS 750
#define PORT_COUNT 4
#define TCP_PORT 16230

struct motor {
    char path[PATH_MAX];
    long long deadline;
};

static volatile sig_atomic_t stopping;

static void shutdown_service(int signal_number)
{
    (void)signal_number;
    stopping = 1;
}

static long long milliseconds(void)
{
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return 1000LL * now.tv_sec + now.tv_nsec / 1000000;
}

static int attribute(const char *motor, const char *key, const char *value)
{
    char path[PATH_MAX + 32];
    snprintf(path, sizeof(path), "%s/%s", motor, key);
    int fd = open(path, O_WRONLY | O_TRUNC);
    if (fd < 0)
        return -1;
    size_t size = strlen(value);
    ssize_t count = write(fd, value, size);
    close(fd);
    return count == (ssize_t)size ? 0 : -1;
}

static int find_motor(char path[PATH_MAX], int output)
{
    glob_t matches = {0};
    int result = -1;
    char expected[32];
    snprintf(expected, sizeof(expected), "ev3-ports:out%c", 'A' + output);
    if (glob(MOTOR_CLASS "/motor*", 0, NULL, &matches) == 0) {
        for (size_t index = 0; index < matches.gl_pathc; index++) {
            char filename[PATH_MAX + 32], address[64];
            const char *candidate = matches.gl_pathv[index];
            snprintf(filename, sizeof(filename), "%s/address", candidate);
            FILE *file = fopen(filename, "r");
            if (!file)
                continue;
            int fields = fscanf(file, "%63s", address);
            fclose(file);
            if (fields == 1 && strcmp(address, expected) == 0 && strlen(candidate) < PATH_MAX) {
                strcpy(path, candidate);
                result = 0;
                break;
            }
        }
    }
    globfree(&matches);
    return result;
}

static int stop_motor(struct motor *motor)
{
    if (motor->path[0] && attribute(motor->path, "command", "stop") < 0)
        return -1;
    motor->path[0] = '\0';
    motor->deadline = 0;
    return 0;
}

static int run_motor(struct motor *motor, int output, int power)
{
    if (!motor->path[0] && find_motor(motor->path, output) < 0)
        return -1;
    if (!power)
        return stop_motor(motor);

    char duty[8];
    snprintf(duty, sizeof(duty), "%d", power);
    if (attribute(motor->path, "stop_action", "brake") < 0 ||
        attribute(motor->path, "duty_cycle_sp", duty) < 0 ||
        attribute(motor->path, "command", "run-direct") < 0)
        return -1;
    motor->deadline = milliseconds() + LEASE_MS;
    return 0;
}

static void session(int client)
{
    struct motor motors[PORT_COUNT] = {0};
    char line[16];
    size_t used = 0;
    struct pollfd input = {.fd = client, .events = POLLIN};

    while (!stopping) {
        long long now = milliseconds();
        int timeout = -1;
        for (size_t i = 0; i < PORT_COUNT; i++) {
            if (!motors[i].deadline)
                continue;
            long long remaining = motors[i].deadline - now;
            if (remaining <= 0) {
                if (stop_motor(&motors[i]) < 0)
                    goto cleanup;
            } else if (timeout < 0 || remaining < timeout) {
                timeout = (int)remaining;
            }
        }
        int ready = poll(&input, 1, timeout);
        if (ready < 0)
            break;
        if (!ready)
            continue;
        char byte;
        if (read(client, &byte, 1) != 1 || used == sizeof(line) - 1)
            break;
        if (byte != '\n' && byte != '\0') {
            line[used++] = byte;
            continue;
        }

        line[used] = '\0';
        char *separator, *end;
        long output = strtol(line, &separator, 10);
        long power = strtol(separator, &end, 10);
        bool valid = byte == '\n' && separator != line && *separator == ' '
                     && end != separator && *end == '\0'
                     && output >= 0 && output < PORT_COUNT && power >= -100 && power <= 100;
        if (!valid || run_motor(&motors[output], output, power) < 0) {
            (void)write(client, "ERR\n", 4);
            break;
        }
        if (write(client, "OK\n", 3) != 3)
            break;
        used = 0;
    }
cleanup:
    for (size_t i = 0; i < PORT_COUNT; i++) {
        if (stop_motor(&motors[i]) < 0)
            fprintf(stderr, "COMODO: stop failed on output %c\n", (int)('A' + i));
    }
}

int main(int argc, char **argv)
{
    const char *host = argc == 2 ? argv[1] : "192.168.77.1";
    struct sockaddr_in address = {.sin_family = AF_INET, .sin_port = htons(TCP_PORT)};
    if (argc > 2 || inet_pton(AF_INET, host, &address.sin_addr) != 1)
        return EXIT_FAILURE;

    struct sigaction handler = {.sa_handler = shutdown_service};
    sigemptyset(&handler.sa_mask);
    sigaction(SIGTERM, &handler, NULL);
    sigaction(SIGINT, &handler, NULL);
    signal(SIGPIPE, SIG_IGN);

    int server = socket(AF_INET, SOCK_STREAM, 0);
    if (server < 0) {
        perror("COMODO socket");
        return EXIT_FAILURE;
    }
    int reuse = 1;
    setsockopt(server, SOL_SOCKET, SO_REUSEADDR, &reuse, sizeof(reuse));
    if (bind(server, (struct sockaddr *)&address, sizeof(address)) < 0 || listen(server, 1) < 0) {
        perror("COMODO listener");
        close(server);
        return EXIT_FAILURE;
    }
    while (!stopping) {
        int client = accept(server, NULL, NULL);
        if (client < 0) {
            if (!stopping)
                perror("COMODO accept");
            break;
        }
        if (fcntl(client, F_SETFL, O_NONBLOCK) == 0)
            session(client);
        close(client);
    }
    close(server);
    return EXIT_SUCCESS;
}
