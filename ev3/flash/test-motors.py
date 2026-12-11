"""Exercise the ARM motor service under qemu-arm with simulated motor sysfs files."""
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

source = Path(__file__).resolve().with_name("motor-service.c")
with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)
    for index, port in enumerate("AB"):
        motor = root / f"motor{index}"
        motor.mkdir()
        (motor / "address").write_text(f"ev3-ports:out{port}\n")
        for attribute in ("stop_action", "duty_cycle_sp", "command"):
            (motor / attribute).touch()

    binary = root / "motor-service"
    compiler, *runner = sys.argv[1:]
    subprocess.run([compiler, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
                    "-static", f'-DMOTOR_CLASS="{root}"', str(source), "-o", str(binary)],
                   check=True)
    process = subprocess.Popen([*runner, str(binary), "127.0.0.1"])
    try:
        for attempt in range(50):
            try:
                client = socket.create_connection(("127.0.0.1", 16230), timeout=2)
                break
            except ConnectionRefusedError:
                time.sleep(0.03)
        else:
            raise RuntimeError("motor service never listened")

        with client, client.makefile("rb") as reader:
            for command in (b"0 -25\n", b"1 30\n"):
                client.sendall(command)
                assert reader.readline() == b"OK\n"
            assert (root / "motor0/duty_cycle_sp").read_text() == "-25"
            assert (root / "motor1/duty_cycle_sp").read_text() == "30"

            # Refresh B independently while allowing A's lease to expire.
            for _ in range(4):
                time.sleep(0.23)
                client.sendall(b"1 30\n")
                assert reader.readline() == b"OK\n"
            assert (root / "motor0/command").read_text() == "stop"
            assert (root / "motor1/command").read_text() == "run-direct"

        for _ in range(30):
            if (root / "motor1/command").read_text() == "stop":
                break
            time.sleep(0.03)
        else:
            raise AssertionError("disconnect failed to stop the motor")
    finally:
        process.terminate()
        process.wait(timeout=3)
print("ARM service: motor writes, independent timeout, and disconnect stop passed.")
