"""Trusted host subprocess supervisor: finite output, duration and cleanup."""
import os
import selectors
import signal
import subprocess
import tempfile
import time

def run(args, *, body=b"", timeout=10, limit=1024*1024):
    if len(body) > 65536 or limit <= 0:
        raise ValueError("Invalid subprocess limits")
    with tempfile.TemporaryFile() as stdin:
        stdin.write(body)
        stdin.seek(0)
        with subprocess.Popen(args, stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              start_new_session=True) as process:
            buffer = [bytearray(), bytearray()]
            deadline = time.monotonic() + timeout
            try:
                with selectors.DefaultSelector() as selector:
                    selector.register(process.stdout, selectors.EVENT_READ, 0)
                    selector.register(process.stderr, selectors.EVENT_READ, 1)
                    while selector.get_map():
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise TimeoutError("Subprocess timeout")
                        for key, _ in selector.select(remaining):
                            data = os.read(key.fileobj.fileno(), 8192)
                            if not data:
                                selector.unregister(key.fileobj)
                                continue
                            target = buffer[key.data]
                            if len(target) + len(data) > limit:
                                raise ValueError("Subprocess output bound exceeded")
                            target.extend(data)
                return subprocess.CompletedProcess(args, process.wait(timeout=max(.01, deadline-time.monotonic())),
                                                   bytes(buffer[0]), bytes(buffer[1]))
            finally:
                if process.poll() is None:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.wait(timeout=5)
