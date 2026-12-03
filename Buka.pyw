"""Open CrownTrace's inspection workspace from Windows Explorer."""

from ctypes import windll
from http.client import HTTPConnection, HTTPException
import json
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep
import webbrowser


ROOT = Path(__file__).resolve().parent
SYSTEM = ROOT / "Sistem"
PORT = 8767
URL = f"http://127.0.0.1:{PORT}/rencana-inspeksi"
LOG = SYSTEM / "analyses" / "crowntrace.log"


def ready():
    connection = HTTPConnection("127.0.0.1", PORT, timeout=0.5)
    try:
        connection.request("GET", "/api/field-plan/status")
        with connection.getresponse() as response:
            if response.status != 200:
                return False
            status = json.load(response)
            return status.get("ready") is True and status.get("survey_previews") is True
    except (OSError, HTTPException, ValueError, AttributeError):
        return False
    finally:
        connection.close()


def start():
    interpreter = ROOT / ".venv" / "Scripts" / "python.exe"
    if not interpreter.is_file():
        interpreter = Path(sys.executable)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("ab") as log:
        process = subprocess.Popen(
            [str(interpreter), "-u", "-m", "crowntrace.server", "--port", str(PORT)],
            cwd=SYSTEM, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    deadline = monotonic() + 45
    while process.poll() is None and monotonic() < deadline:
        if ready():
            return
        sleep(0.25)
    if process.poll() is None:
        process.terminate()
        process.wait()
    if not ready():
        raise RuntimeError(f"WebGIS belum bisa dibuka. Periksa instalasi Python di README.md.\n\nLog: {LOG}")


def main():
    try:
        if not ready():
            start()
        if not webbrowser.open(URL):
            windll.user32.MessageBoxW(None, f"Buka alamat ini di browser:\n\n{URL}", "CrownTrace", 0x40)
    except (OSError, RuntimeError) as error:
        windll.user32.MessageBoxW(None, str(error), "CrownTrace", 0x10)


if __name__ == "__main__":
    main()
