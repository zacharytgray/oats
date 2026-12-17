# speaker playback that leaks into the mic must stay Them, real mic speech must stay You
import array
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile
import time
import wave

HERE = Path(__file__).resolve().parent
FAR, NEAR = map(Path.resolve, map(Path, sys.argv[1:3]))
home = Path(tempfile.mkdtemp())
stubs = home / "stubs"
stubs.mkdir()
# only synthetic nodes, no keyring, no desktop notifications
(stubs / "pactl").write_text("#!/bin/sh\ncase \"$1\" in get-default-source) echo oats-test-mic;; "
                           "get-default-sink) echo oats-test-speakers;; list) exec /usr/bin/pactl \"$@\";; "
                           "*) exit 1;; esac\n")
(stubs / "parec").write_text("#!/bin/sh\ncase \"$1\" in --device=oats-test-mic|--device=oats-test-speakers.monitor"
                           "|--device=oats-mic-*) exec /usr/bin/parec \"$@\";; *) exit 1;; esac\n")
for name in ("pactl", "parec"):
    (stubs / name).chmod(0o755)
for name in ("secret-tool", "notify-send"):
    (stubs / name).symlink_to("/usr/bin/false")
env = dict(os.environ, HOME=str(home), PATH=f"{stubs}:/usr/bin")


def node(name):
    for _ in range(50):
        if name in sp.check_output(["pactl", "list", "short", "sources"], text=True).split():
            return
        time.sleep(.1)
    sys.exit(f"{name} did not appear")


# the room is a sink feeding the mic, the speakers leak into it 80 ms late at about
# half their level, close to the bleed measured on a desk setup.
# separate link groups stand in for the air gap, wireplumber refuses graph loops
room = sp.Popen(["pw-loopback", "-n", "oats-test-room", "-c", "1",
                 "-i", "media.class=Audio/Sink node.name=oats-test-room node.virtual=true priority.session=1",
                 "-o", "media.class=Audio/Source node.name=oats-test-mic node.virtual=true priority.session=1"])
node("oats-test-mic")
speakers = sp.Popen(["pw-loopback", "-n", "oats-test-speakers", "-c", "1", "-d", ".08",
                     "-i", "media.class=Audio/Sink node.name=oats-test-speakers node.virtual=true priority.session=1 "
                     "node.link-group=oats-test-speakers",
                     "-o", "node.name=oats-test-bleed target.object=oats-test-room node.dont-fallback=true "
                     "node.link-group=oats-test-air"])
node("oats-test-speakers.monitor")
time.sleep(.5)
bleed = next(o["id"] for o in json.loads(sp.check_output(["pw-dump"]))
             if o["type"] == "PipeWire:Interface:Node" and o["info"]["props"].get("node.name") == "oats-test-bleed")
# wpctl volumes are cubic, .77 is about .46 linear
sp.run(["wpctl", "set-volume", str(bleed), ".77"], check=True)


def level(path):
    with wave.open(str(path)) as w:
        samples = array.array("h", w.readframes(w.getnframes()))
    return (sum(v*v for v in samples) / max(1, len(samples))) ** .5


def words(lines, who):
    return set(re.findall(r"[a-z]+", " ".join(t for _, w, t in lines if w == who).lower()))


def meeting(plays):
    engine = sp.Popen(["/usr/bin/python", str(HERE / "engine.py")], cwd=home, env=env, text=True,
                      stdin=sp.PIPE, stdout=sp.DEVNULL)
    engine.stdin.write('{"op": "record"}\n')
    engine.stdin.flush()
    time.sleep(3)
    players = []
    for wav, target, delay in plays:
        time.sleep(delay)
        players.append(sp.Popen(["pw-play", "--target", target, str(wav)]))
    for p in players:
        p.wait()
    time.sleep(2)
    engine.stdin.write('{"op": "stop"}\n')
    engine.stdin.flush()
    for _ in range(240):
        time.sleep(.5)
        m = json.loads(max((home / "Meetings").glob("*/meeting.json"), key=os.path.getmtime).read_text())
        if m["status"] != "Transcribing" and not m["pending"]:
            break
    engine.stdin.close()
    engine.wait()
    folder = max((home / "Meetings").glob("*/meeting.json"), key=os.path.getmtime).parent
    print(f"  level You {level(folder / 'You.wav'):.0f} Them {level(folder / 'Them.wav'):.0f}")
    for line in m["lines"]:
        print(f"  {line[1]} {line[0]:5.1f} {line[2]}")
    return m["lines"]


far_only = {"quarterly", "budget", "spreadsheet", "vendor", "contracts", "thursday"}
near_only = {"purple", "elephants", "swimming", "lighthouse", "morning"}
failed = []
try:
    print("playback alone")
    lines = meeting([(FAR, "oats-test-speakers", 0)])
    if not words(lines, "Them") & far_only:
        failed.append("playback missing from Them")
    if words(lines, "You"):
        failed.append("playback leaked into You")
    print("mic alone")
    lines = meeting([(NEAR, "oats-test-room", 0)])
    if not words(lines, "You") & near_only:
        failed.append("mic speech missing from You")
    print("mic over playback")
    lines = meeting([(FAR, "oats-test-speakers", 0), (NEAR, "oats-test-room", 1.5)])
    if not words(lines, "You") & near_only:
        failed.append("mic speech during playback missing from You")
    if words(lines, "You") & far_only:
        failed.append("playback leaked into You during mic speech")
finally:
    speakers.terminate()
    room.terminate()
print("FAIL: " + "; ".join(failed) if failed else "PASS")
sys.exit(bool(failed))
