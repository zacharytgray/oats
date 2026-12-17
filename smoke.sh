#!/bin/bash
# run from the active Omarchy session with a generated WAV
set -euo pipefail
wav=$(realpath "${1:?Supply a synthetic speech WAV}")
out=$PWD
export XDG_RUNTIME_DIR=/run/user/$(id -u)
unset HYPRLAND_INSTANCE_SIGNATURE WAYLAND_DISPLAY DISPLAY
export DBUS_SESSION_BUS_ADDRESS=unix:path=$XDG_RUNTIME_DIR/bus
if busctl --user list | grep com.zgray.oats; then
  echo "Close Oats first."
  exit 1
fi
export HOME=$(mktemp -d)
cd "$HOME"
echo "Synthetic meeting directory: $HOME"
mkdir bin
# deny keyring access and restrict both streams to virtual nodes
ln -s /usr/bin/false bin/secret-tool
printf '%s\n' '#!/bin/sh' 'case "$1" in get-default-source) echo oats-test-mic;; get-default-sink) echo oats-test-speakers;; list) exec /usr/bin/pactl "$@";; *) exit 1;; esac' >bin/pactl
printf '%s\n' '#!/bin/sh' 'case "$1" in --device=oats-mic-*|--device=oats-test-speakers.monitor) exec /usr/bin/parec "$@";; *) exit 1;; esac' >bin/parec
chmod +x bin/{pactl,parec}
export PATH=$HOME/bin:/usr/bin
# a room sink feeds the mic, the speakers leak into the room in their own link group like an air gap
pw-loopback -n oats-room -c 1 -i 'media.class=Audio/Sink node.name=oats-test-room priority.session=1 node.virtual=true' \
  -o 'media.class=Audio/Source node.name=oats-test-mic priority.session=1 node.virtual=true' &
room=$!
pw-loopback -n oats-speakers -c 1 -i 'media.class=Audio/Sink node.name=oats-test-speakers priority.session=1 node.virtual=true node.link-group=oats-test-speakers' \
  -o 'node.name=oats-test-air target.object=oats-test-room node.dont-fallback=true node.link-group=oats-test-air' &
loop=$!
printf '%s\n' 'output HEADLESS-1 mode 1100x720' 'default_border none' 'exec echo $WAYLAND_DISPLAY > "$HOME/display"' > "$HOME/sway.conf"
WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1 sway -c "$HOME/sway.conf" >sway.log 2>&1 &
compositor=$!
trap 'kill "${pid:-}" "$loop" "$room" "$compositor" 2>/dev/null || true' EXIT
sleep 1
export WAYLAND_DISPLAY=$(cat "$HOME/display")
export SWAYSOCK=$XDG_RUNTIME_DIR/sway-ipc.$UID.$compositor.sock
swaymsg -t get_outputs | jq -e 'length==1 and .[0].name=="HEADLESS-1"' >/dev/null
focused(){
  swaymsg -t get_tree | jq -e --argjson pid "$pid" '.. | objects | select(.focused==true and .pid==$pid)' >/dev/null
}
/usr/bin/pactl list short sources | grep oats-test-mic
/usr/bin/pactl list short sources | grep oats-test-speakers.monitor
/usr/bin/python - <<'PY'
from pathlib import Path
import json
for i,(name,status,day,hour,duration) in enumerate([
    ("Weekly design review","Queued",16,11,1427),
    ("Research group","Synced",16,9,2718),
    ("Planning the winter workshop","Synced",15,15,981),
    ("Office hours","Synced",15,10,3342),
    ("Reading group","Synced",14,14,2453)]):
    p=Path.home()/'Meetings'/str(i)
    p.mkdir(parents=True)
    (p/'notes.md').touch()
    (p/'meeting.json').write_text(json.dumps(dict(app='oats',id=str(i),title=name,status=status,
        started=f'2026-12-{day}T{hour:02}:00:00-06:00',duration=duration,lines=[],folder="",pending=[])))
PY
oats show > smoke.log 2>&1 &
pid=$!
sleep 3
oats show
sleep .5
focused
shot(){
  focused
  grim -o HEADLESS-1 "$out/$1.png"
}
shot home
oats toggle
sleep 2
if [[ ${TYPE_NOTES:-0} == 1 ]]; then
  focused
  wtype -d 24 -k Home -s 250 'Oats test import' -k Tab -k Tab -k Tab -k Tab '## Design review' -k Return -k Return \
    'Test the recording controls on both machines.' -k Return -k Return -k minus ' [ ] Check the transcript'
fi
pw-play --target oats-test-speakers "$wav"
pw-play --target oats-test-room "$wav"
sleep 5
shot meeting
oats toggle
sleep 3
cat smoke.log
for i in {1..20}; do
  grep -q 'Them ' Meetings/*/transcript.txt && grep -q 'You ' Meetings/*/transcript.txt && break
  sleep 1
done
cat Meetings/*/transcript.txt
grep -q 'Them ' Meetings/*/transcript.txt
grep -q 'You ' Meetings/*/transcript.txt
grep -q '"status": "Queued"' Meetings/20*/meeting.json
if [[ ${TYPE_NOTES:-0} == 1 ]]; then
  grep -q 'Check the transcript' Meetings/20*/notes.md
  grep -q '"title": "Oats test import"' Meetings/20*/meeting.json
fi
