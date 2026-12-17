# Oats

Builds target Arch Linux on x86_64 and aarch64. Use a temporary build copy. Keep Hyprland configuration and other services unchanged.

- `main.rs` runs the Tauri 2 window, D-Bus single instance, command bridge and close protection. `app.ts`, `style.css` and `index.html` implement the UI. Run `bash build.sh` to compile TypeScript, generate the icon and build Rust.
- The Rust binary embeds `engine.py` and starts system Python with isolated imports. Python manages the audio and sync threads so the desktop can use its installed PipeWire and Secret Service tools. The engine speaks newline-delimited JSON on private pipes. The packaged modules live in `/usr/lib/oats`.
- `audio.py` records **You** through a private `pipewire -c` process running the WebRTC echo canceller. Its reference is the default sink monitor, so speaker playback that leaks into the mic stays out of **You**. Both streams are pinned to the current devices and fail instead of falling back to another device. It uses 100 ms PCM frames, an energy threshold, 600 ms of silence and a 12 second ceiling. Pending ranges point into the WAV files. When `OATS_REMOTE_HOST` is set, it sends audio to `remote.py` on that host over SSH, then falls back to local whisper.cpp. `remote.py` starts the on-demand service through systemd and sends audio to the loopback server. Only the x86 package ships the unit.
- `granola.py` implements PKCE, Secret Service, MCP discovery, transcript batching and checkpointed sync. Never log authentication, MCP payloads or user recordings.
- Use system Python explicitly. A mise or pyenv interpreter may lack the Arch packages. Do not enable native ARM CMake probes. They can crash on some ARM machines.

## How to verify

From a copy of the worktree with all tracked files, run

```sh
makepkg -si
/usr/bin/python -m unittest -v
desktop-file-validate /usr/share/applications/oats.desktop
pacman -Q oats
```

Use `makepkg -ef` for a repeat build with an existing extracted source tree. Install that artifact with `yay -U "$(makepkg --packagelist | head -1)"`. The package check runs the unit tests. The first build needs network access for crates, whisper.cpp and the model.

### Smoke test

Close Oats first. Use a generated six-second speech WAV. The smoke test needs Sway, grim, jq, pw-loopback, wtype and an active user bus. From the build directory run

```sh
TYPE_NOTES=1 bash smoke.sh /path/to/generated.wav
```

The script sets a temporary home, blocks keyring access, uses a private headless Sway display, and restricts capture to synthetic PipeWire devices. It plays the speech through the synthetic speakers, which leak into the synthetic mic, then into the mic alone. It exercises show, toggle, typing, transcription and offline queuing. Check `home.png` and `meeting.png` in the working directory. Keep screenshots with synthetic data only.

To check local transcription, run this from a build directory holding the generated WAV as `oats-test.wav`.

```sh
/usr/bin/python -I -c 'import sys,wave; sys.path.append("/usr/lib/oats"); import audio; print(audio.infer(wave.open("oats-test.wav").readframes(200000)))'
```

Expect **Local · Vulkan** on aarch64 or **Local · CPU** on x86_64, with recognizable text. Check the kernel journal for GPU faults. A failed GPU run should retry on CPU.

### Echo check

Run `/usr/bin/python check_echo.py far.wav near.wav` with two different generated speech WAVs. It drives `engine.py` from the worktree with the installed whisper.cpp, without the UI. It uses the same synthetic room as the smoke test, with the speakers leaking into the mic 80 ms late at about half their level. It checks three meetings: playback alone must give **Them** lines and no **You** lines; mic speech alone must give **You**; mic speech over playback must give **You** without the playback's words. It prints each track's level. With the old raw-mic capture, **You** sits near half the **Them** level during playback alone.

Run `/usr/bin/python check_picker.py` after building the frontend. The test uses Python GObject, WebKitGTK 4.1 and headless Sway. It substitutes a simulated folder list and checks the private default, audience prompt, cancellation and selection without connecting to Granola.

### Live checks

Get permission before a mic test, browser login or real import. Never import the whole smoke fixture directory. It includes synthetic list entries. With approval, use one generated meeting titled **Oats test import**. Check the folder picker and leave the destination private unless a specific folder was authorized. Verify the returned note link and private notes. Do not repeat a real import to test retries.
