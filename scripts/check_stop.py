#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Tell the examples to stop, as a service manager does, and see what is lost.

    check_stop.py bazel-bin/tasks bazel-bin/more

A test in the program itself cannot do this: a program has to ask for signals
before it starts a thread, and a test runs in one.
"""

import http.client
import signal
import socket
import subprocess
import sys
import threading
import time


def ask(port, path, method="GET", headers={}, body=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    connection.request(method, path, body, headers)
    answer = connection.getresponse()
    text = answer.read().decode()
    connection.close()
    return answer.status, text


def listens(port):
    try:
        socket.create_connection(("127.0.0.1", port), timeout=1).close()
        return True
    except OSError:
        return False


def start(program, *ports):
    assert not any(map(listens, ports)), f"something else listens on {ports}"
    process = subprocess.Popen([program], stderr=subprocess.PIPE, text=True)
    end = time.monotonic() + 10
    while not all(map(listens, ports)):
        assert process.poll() is None and time.monotonic() < end, "it did not start"
        time.sleep(0.02)
    return process


def stop(process, how, port):
    """Send the signal, and say how long the program went on."""
    begun = time.monotonic()
    process.send_signal(how)
    try:
        code = process.wait(10)
    except subprocess.TimeoutExpired:
        process.kill()
        sys.exit(f"{how.name} did not stop it")
    took = time.monotonic() - begun
    assert code == 0, f"it ended with {code} after {how.name}: {process.stderr.read()}"
    assert not listens(port), "somebody still listens"
    return took


def main():
    tasks, more = sys.argv[1:]
    for how in (signal.SIGTERM, signal.SIGINT):
        # The app in README.md, which nobody is asking anything.
        process = start(tasks, 8080)
        json = {"Content-Type": "application/json"}
        assert ask(8080, "/health") == (200, "ok")
        task = '{"title":"ship","done":true}'
        assert ask(8080, "/tasks/7", "PUT", json, task)[0] == 401
        assert ask(8080, "/tasks/7", "PUT", {**json, "X-Me": "ana"}, task) == (200, task)
        assert ask(8080, "/tasks/77", "PUT", {**json, "X-Me": "ana"}, task)[0] == 404
        # An open connection that asks nothing must not hold it up.
        idle = socket.create_connection(("127.0.0.1", 8080))
        assert stop(process, how, 8080) < 2
        idle.close()

        # One with a thread of its own, in the middle of an answer.
        process = start(more, 8081, 8082)
        assert ask(8081, "/report") == (200, "row 0\nrow 1\nrow 2\n")
        assert ask(8082, "/notes/7", headers={"X-Me": "ana", "X-Name": "ana"}) == (200, "ana 7")
        assert ask(8082, "/notes/7", headers={"X-Me": "ana", "X-Name": "eve"})[0] == 503
        answers = []
        slow = threading.Thread(target=lambda: answers.append(ask(8081, "/slow")))
        slow.start()
        time.sleep(0.3)
        took = stop(process, how, 8081)
        slow.join()
        assert answers == [(200, "done")], f"the answer was lost: {answers}"
        assert 0.3 < took < 4, f"it went on for {took:.1f} s"
        print(f"{how.name}: both stop, and the open request is answered")


if __name__ == "__main__":
    main()
