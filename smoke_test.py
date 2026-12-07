"""Run a fresh example simulation and verify the HTTP resources used by the GUI."""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent


def main():
    with tempfile.TemporaryDirectory() as tmp:
        model = Path(tmp) / "example.inp"
        shutil.copyfile(ROOT / "example.inp", model)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        with tempfile.TemporaryFile(mode="w+b") as log:
            proc = subprocess.Popen(
                [sys.executable, "-u", str(ROOT / "server.py"), str(model), "--port", str(port)],
                cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                # Exercise the original Windows redirected-output failure on every OS.
                env={**os.environ, "PYTHONIOENCODING": "cp1252"},
            )
            try:
                deadline = time.monotonic() + 90
                while time.monotonic() < deadline:
                    if proc.poll() is not None:
                        raise RuntimeError("Server exited")
                    try:
                        with urlopen(base + "/api/state", timeout=2) as response:
                            state = json.load(response)
                        break
                    except OSError:
                        time.sleep(0.5)
                else:
                    raise RuntimeError("Server startup timeout")
                assert state["sim"]["state"] == "ok", state
                assert not state["loadError"], state
                with urlopen(base + "/api/model", timeout=5) as response:
                    network = json.load(response)
                assert network["nodes"] and network["links"], network
                with urlopen(base + "/plotly.min.js", timeout=10) as response:
                    assert response.status == 200 and len(response.read()) > 100_000
                with urlopen(base + "/", timeout=5) as response:
                    assert response.status == 200 and b"plotly.min.js" in response.read()
                print("PASS: fresh SWMM simulation, network API, Plotly and GUI HTML")
            except Exception:
                log.seek(0)
                print(log.read().decode("utf-8", errors="replace"), file=sys.stderr)
                raise
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


if __name__ == "__main__":
    main()
