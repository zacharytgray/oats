import datetime as dt
import json
import os
from pathlib import Path
import queue
import re
import subprocess as sp
import sys
import threading
import time
import uuid
import wave
from zoneinfo import ZoneInfo

sys.path.append("/usr/lib/oats")
import audio
import granola

ZONE = ZoneInfo("America/Chicago")
ROOT = Path.home() / "Meetings"
os.umask(0o077)
lock = threading.RLock()
work = queue.Queue()
wake = threading.Event()
recorder = current = active = None
connected = connecting = False
folders = []
message = ""
backend = "Waiting for speech"
meetings = {}


def now():
    return dt.datetime.now(ZONE).isoformat(timespec="milliseconds")


def write(path, text):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text)
    tmp.replace(path)


def save(m):
    with lock:
        meta = {k: v for k, v in m.items() if k not in ("path", "notes")}
        write(m["path"] / "meeting.json", json.dumps(meta, ensure_ascii=False, indent=2))


def relocate(m):
    safe = re.sub(r'[/\x00-\x1f]', "-", m["title"]).strip()[:55] or "Untitled"
    base = dt.datetime.fromisoformat(m["started"]).strftime("%Y-%m-%d %H%M ") + safe
    target = ROOT / base
    if m.get("path") == target:
        return
    if target.exists():
        target = ROOT / (base+" "+m["id"][:6])
    if "path" in m:
        m["path"].rename(target)
    else:
        target.mkdir(parents=True)
    m["path"] = target


def draft():
    global current
    m = dict(id=str(uuid.uuid4()), app="oats", title="Untitled meeting", status="Draft",
             started=now(), notes="", folder="", duration=0, lines=[], pending=[])
    relocate(m)
    write(m["path"] / "notes.md", "")
    write(m["path"] / "transcript.txt", "")
    save(m)
    current = m["id"]
    meetings[current] = m
    return m


def load():
    for file in ROOT.glob("*/meeting.json"):
        try:
            m = json.loads(file.read_text())
            if m.get("app") != "oats":
                continue
            m.update(path=file.parent, notes=(file.parent / "notes.md").read_text())
            if m["status"] in ("Recording", "Paused"):
                m.update(status="Interrupted")
                save(m)
            if m.get("verify_notes"):
                m["check_notes"] = True
            meetings[m["id"]] = m
            for job in m["pending"]:
                work.put((m, job))
        except (OSError, ValueError, KeyError):
            continue


def notify(text):
    sp.Popen(["notify-send", "-a", "Oats", "-t", "4800", "Oats", text],
             stdout=sp.DEVNULL, stderr=sp.DEVNULL)


def submit(m, tag, start, end):
    with lock:
        job = [tag, start, end]
        m["pending"].append(job)
        save(m)
        work.put((m, job))


def finish(m):
    if not m["pending"] and m["status"] == "Transcribing":
        m["status"] = "Queued" if m["lines"] else "No speech"
        wake.set()
    save(m)


def transcribe():
    global backend
    while True:
        m, job = work.get()
        tag, start, end = job
        try:
            with lock, wave.open(str(m["path"] / (tag+".wav")), "rb") as w:
                w.setpos(start)
                raw = w.readframes(end-start)
            if backend == "Waiting for speech":
                backend = f"Trying {audio.REMOTE}…" if audio.REMOTE else "Transcribing locally…"
            label, segments = audio.infer(raw)
            with lock:
                backend = label
                lines = sorted(m["lines"] + [[start/audio.RATE+t, tag, " ".join(text.split())]
                                              for t, text in segments if text.strip()])
                write(m["path"] / "transcript.txt", "\n".join(granola.parts(lines)))
                m["lines"] = lines
                m["pending"].remove(job)
                finish(m)
        except (OSError, sp.SubprocessError, ValueError, KeyError, wave.Error):
            backend = "Transcription delayed · retrying"
            time.sleep(5)
            work.put((m, job))


def cloud():
    global connected, connecting, folders, message
    api = None
    while True:
        wake.clear()
        try:
            if connecting or api is None:
                auth = granola.login() if connecting else granola.credentials()
                api = granola.MCP(auth)
                folders = api.folders()
                connected = True
                message = ""
            for m in list(meetings.values()):
                if m["status"] == "Queued" and not m.get("verify_notes"):
                    try:
                        granola.sync(api, m, save)
                    except Exception:
                        if m.get("verify_notes"):
                            m["check_notes"] = True
                        raise
            message = ""
        except granola.LoginRequired:
            if connecting or connected:
                message = "Login canceled or expired. Reconnect Granola."
            connected = False
            api = None
        except Exception:
            # never forward OAuth or MCP error bodies
            api = None
            message = "Granola unavailable. Check your connection or keyring. Retrying."
            if connecting:
                connected = False
        finally:
            connecting = False
        wake.wait(60)


def snapshot():
    with lock:
        items = [{k: m[k] for k in ("id", "title", "started", "duration", "status")}
                 for m in sorted(meetings.values(), key=lambda m: m["started"], reverse=True)]
        state = dict(items=items, active=active, connected=connected, connecting=connecting,
                     folders=folders, message=message, backend=backend, detail=None)
        if recorder:
            state["audio"] = " · ".join(recorder.errors.copy().values())
        if current:
            m = meetings[current]
            state["detail"] = {k: m.get(k) for k in ("id", "title", "started", "duration", "notes",
                              "lines", "status", "folder", "url")}
            state["detail"]["verify_notes"] = m.get("check_notes", False)
        return state


def handle(req):
    global recorder, current, active, backend, connecting
    op = req["op"]
    if recorder:
        meetings[active]["duration"] = int(recorder.duration())
    if op == "toggle":
        op = "stop" if active else "record"
        current = active or current
    if op == "new":
        draft()
    elif op == "home":
        current = None
    elif op == "open":
        current = req["id"]
    elif op == "edit":
        m = meetings[req["id"]]
        if m["status"] not in ("Draft", "Recording", "Paused"):
            return
        m.update(notes=req["notes"], title=req["title"].strip() or "Untitled meeting", folder=req["folder"])
        write(m["path"] / "notes.md", m["notes"])
        save(m)
    elif op == "record" and not active:
        m = meetings.get(current)
        if not m or m["status"] != "Draft":
            m = draft()
        m.update(started=now(), status="Recording")
        relocate(m)
        save(m)
        active = current
        backend = "Waiting for speech"
        notify("Recording started. Make sure everyone consents.")
        recorder = audio.Recording(m["path"], lambda *args: submit(m, *args))
    elif op == "pause" and active:
        recorder.pause()
        meetings[active]["status"] = "Paused" if recorder.paused else "Recording"
        save(meetings[active])
    elif op == "stop" and active:
        m = meetings[active]
        m.update(ended=now(), duration=int(recorder.duration()))
        recorder.stop()
        with lock:
            active = recorder = None
            relocate(m)
            m.update(status="Transcribing")
            finish(m)
        notify("Recording stopped. Saved in Meetings.")
    elif op == "connect" and not connecting:
        connecting = True
        wake.set()
    elif op in ("retry", "confirm") and current:
        m = meetings[current]
        if m.get("verify_notes"):
            m.update(verify_notes=False, check_notes=False, notes_sent=op == "confirm")
            save(m)
        wake.set()
    elif op == "link" and current:
        url = meetings[current].get("url", "")
        if url.startswith(("https://notes.granola.ai/", "https://app.granola.ai/", "https://granola.ai/")):
            sp.Popen(["xdg-open", url], stdout=sp.DEVNULL, stderr=sp.DEVNULL)


if __name__ == "__main__":
    load()
    for fn in (transcribe, cloud):
        threading.Thread(target=fn, daemon=True).start()
    for line in sys.stdin:
        try:
            handle(json.loads(line))
            print(json.dumps(snapshot()))
        except Exception:
            print(json.dumps(dict(error="Could not save. Check your Meetings folder and free space.")))
    if recorder:
        recorder.stop()
