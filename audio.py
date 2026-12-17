"""Two independent PipeWire streams through the PulseAudio compatibility layer."""
import array
import io
import json
import os
from pathlib import Path
import platform
import select
import subprocess as sp
import threading
import time
import wave

RATE = 16000
FRAME = RATE // 10 * 2
LIB = Path("/usr/lib/oats")
gpu_ok = platform.machine() == "aarch64"
# optional ssh host running remote.py, empty means local only
REMOTE = os.environ.get("OATS_REMOTE_HOST", "")


def configure(w):
    w.setparams((1, 2, RATE, 0, "NONE", ""))


def infer(raw):
    global gpu_ok
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        configure(w)
        w.writeframes(raw.ljust(2 * RATE * 2, b"\0"))
    if REMOTE:
        command = ["/usr/bin/python", "-I", str(LIB / "remote.py")]
        if platform.node() != REMOTE:
            command = ["ssh", "-oBatchMode=yes", "-oConnectTimeout=2", "-oStrictHostKeyChecking=yes",
                       "-T", REMOTE, *command]
        try:
            result = sp.check_output(command, input=buf.getvalue(), stderr=sp.DEVNULL, timeout=30)
            segments = json.loads(result)
            return f"{REMOTE} · GPU", [(float(s["start"]), s["text"]) for s in segments]
        except (OSError, sp.SubprocessError, ValueError, KeyError, TypeError):
            pass
    command = [LIB / "whisper-cli", "-m", LIB / "base.bin", "-t", "4", "-bs", "1", "-oj", "-f", "-"]
    for gpu in ([True, False] if gpu_ok else [False]):
        try:
            data = sp.check_output(command + ([] if gpu else ["-ng"]), input=buf.getvalue(),
                                   stderr=sp.DEVNULL, timeout=16 if gpu else 60).decode()
            return ("Local · Vulkan" if gpu else "Local · CPU"), [
                (s["offsets"]["from"]/1000, s["text"]) for s in json.loads(data)["transcription"]]
        except (sp.SubprocessError, ValueError, KeyError):
            if not gpu:
                raise
            gpu_ok = False


class Boundary:
    def __init__(self):
        self.quiet = self.voiced = self.count = 0

    def push(self, frame):
        samples = array.array("h", frame)
        voice = sum(v*v for v in samples) > len(samples)*200**2
        self.voiced += int(voice)
        self.count += 1
        self.quiet = 0 if voice else self.quiet+1
        return self.count >= 120 or self.quiet >= 6 and self.count >= 20


def device(who):
    kind = "source" if who == "You" else "sink"
    default = sp.check_output(["pactl", "get-default-"+kind], timeout=2, text=True).strip()
    return default if who == "You" else default + ".monitor"


class Recording:
    def __init__(self, path, submit):
        self.submit = submit
        self.path = path
        self.halt = threading.Event()
        self.paused = False
        self.errors = {}
        self.elapsed = 0
        self.started = time.monotonic()
        self.threads = [threading.Thread(target=self.track, args=(tag,), daemon=True)
                        for tag in ("You", "Them")]
        for t in self.threads:
            t.start()

    def duration(self):
        return self.elapsed + (0 if self.paused else time.monotonic()-self.started)

    def pause(self):
        self.elapsed = self.duration()
        self.started = time.monotonic()
        self.paused = not self.paused

    def stop(self):
        self.halt.set()
        for t in self.threads:
            t.join()

    def track(self, who):
        try:
            with wave.open(str(self.path / (who + ".wav")), "wb") as w:
                configure(w)
                while not self.halt.is_set():
                    if self.paused:
                        self.halt.wait(.1)
                        continue
                    try:
                        self.stream(who, w, device(who))
                    except (OSError, sp.SubprocessError):
                        self.errors[who] = "Audio unavailable for " + who + ". Retrying…"
                        self.halt.wait(1)
        except (OSError, wave.Error):
            self.errors[who] = "Cannot write " + who + ".wav. Check disk space."

    def stream(self, who, w, source):
        proc = sp.Popen(["parec", "--device="+source, "--raw", "--rate=16000", "--channels=1",
                         "--format=s16le", "--latency-msec=100", "--client-name=Oats"],
                        stdout=sp.PIPE, stderr=sp.DEVNULL)
        boundary = Boundary()
        start = w.tell()
        last = time.monotonic()
        pending = bytearray()
        try:
            while not self.halt.is_set() and not self.paused:
                if time.monotonic()-last > 2:
                    if source != device(who):
                        break
                    last = time.monotonic()
                if not select.select([proc.stdout], [], [], .3)[0]:
                    if time.monotonic()-last > 1.8:
                        raise OSError
                    continue
                part = os.read(proc.stdout.fileno(), FRAME-len(pending))
                if not part:
                    raise OSError
                self.errors.pop(who, None)
                pending.extend(part)
                if len(pending) < FRAME:
                    continue
                # align a reconnected track with the active recording clock
                gap = int(self.duration()*RATE) - w.tell()
                if gap > RATE//2:
                    w.writeframes(bytes((gap-RATE//10)*2))
                    if not boundary.count:
                        start = w.tell()
                w.writeframes(pending)
                cut = boundary.push(pending)
                pending.clear()
                if cut:
                    if boundary.voiced >= 2:
                        self.submit(who, start, w.tell())
                    boundary = Boundary()
                    start = w.tell()
        finally:
            proc.terminate()
            proc.wait()
            proc.stdout.close()
            if boundary.voiced >= 2:
                self.submit(who, start, w.tell())
