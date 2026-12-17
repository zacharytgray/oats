"""Remote GPU transcription. Reached locally or over the user's own SSH connection."""
from pathlib import Path
import json
import os
import subprocess
import sys
import time

import requests

URL = "http://127.0.0.1:18765"
STAMP = Path(os.environ["XDG_RUNTIME_DIR"]) / "oats-whisper.last"


def serve():
    server = subprocess.Popen([
        Path.home() / ".local/bin/whisper-server", "--host", "127.0.0.1",
        "--port", "18765", "-m", "/usr/lib/oats/base.bin", "-bs", "1",
    ])
    while server.poll() is None:
        if time.time() - STAMP.stat().st_mtime > 90:
            server.terminate()
            server.wait()
            return 0
        time.sleep(5)
    return server.wait()


def transcribe():
    subprocess.run(["systemctl", "--user", "is-active", "--quiet", "llama-swap"], check=True)
    STAMP.touch()
    subprocess.run(["systemctl", "--user", "start", "oats-whisper"], check=True)
    session = requests.Session()
    session.trust_env = False
    data = sys.stdin.buffer.read()
    for _ in range(40):
        try:
            response = session.post(URL + "/inference", files={"file": ("track.wav", data)},
                                    data={"response_format": "verbose_json", "max_len": "500"}, timeout=20)
            response.raise_for_status()
            print(json.dumps(response.json()["segments"]))
            return
        except requests.ConnectionError:
            time.sleep(.15)
    sys.exit(1)


if __name__ == "__main__":
    if sys.argv[1:] == ["serve"]:
        sys.exit(serve())
    transcribe()
