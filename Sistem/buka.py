"""Run the WebGIS in the Command Prompt that launched it."""

from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import sys
from threading import Lock
import traceback


PORT = 8767
LOG = Path(__file__).resolve().parent / "analyses" / "crowntrace.log"


class ConsoleLog:
    def __init__(self, console, log, lock):
        self.console = console
        self.log = log
        self.lock = lock

    def __getattr__(self, name):
        return getattr(self.console, name)

    def write(self, text):
        with self.lock:
            self.log.write(text)
            self.log.flush()
            return self.console.write(text)

    def flush(self):
        with self.lock:
            self.log.flush()
            self.console.flush()


def main():
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as log:
        lock = Lock()
        with redirect_stdout(ConsoleLog(sys.stdout, log, lock)), redirect_stderr(ConsoleLog(sys.stderr, log, lock)):
            print("CrownTrace | Inspeksi tajuk", flush=True)
            print("Tekan Ctrl+C atau tutup jendela ini untuk menghentikan WebGIS.\n", flush=True)
            try:
                from crowntrace import server

                server.main(["--port", str(PORT), "--open-browser", "--browser-page", "/rencana-inspeksi"])
            except KeyboardInterrupt:
                pass
            except OSError as error:
                if getattr(error, "winerror", None) == 10048:
                    print(f"Port {PORT} sedang dipakai. Hentikan CrownTrace yang masih berjalan sebelum membuka lagi.")
                else:
                    traceback.print_exc()
                return 1
            except Exception:
                traceback.print_exc()
                return 1
            print("WebGIS berhenti.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
