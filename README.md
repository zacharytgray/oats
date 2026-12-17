# Oats

A meeting notebook for Omarchy and other Arch-based Linux desktops. Write Markdown notes, record two audio tracks and watch the transcript appear next to your notes. When the meeting ends, Oats imports it into your own Granola account.

![Meetings with synthetic data](screenshots/home.png)

## Why this exists

Granola has no Linux desktop app yet. Oats is a temporary bridge for Linux users who already use Granola. It is not a replacement for Granola and not a competing service.

- Oats needs your own Granola account and plan. It does not unlock any Granola feature you don't already pay for.
- Your meetings end up in Granola. Granola writes the summary, and you read and share notes there.
- Oats talks to Granola only through Granola's public MCP server, using its documented transcript import. You sign in with your own account.
- Once Granola ships a Linux app, use that instead.

Oats is an unofficial project. It is not affiliated with or endorsed by Granola, Inc. "Granola" is their trademark.

## Install

Run `makepkg -si` from the checkout. The build downloads the pinned whisper.cpp source and the English base model. The package includes the model, a desktop launcher and the icon. Keep the checkout when rebuilding. The PKGBUILD uses the local source files directly.

Open Oats from the launcher or run `oats show`. Choose **New meeting** to start writing. Select **Record** after getting everyone's consent. Pause leaves the paused time out of the files and the transcript clock. Stop saves the meeting and queues it for import when transcription finishes. Finished meetings are read-only in Oats.

`oats toggle` starts recording in the selected draft or a new meeting. If recording is active, it stops it. A suggested line for `~/.config/hypr/bindings.lua` is

```lua
o.bind("SUPER + ALT + O", "Toggle Oats recording", "oats toggle")
```

## Audio and privacy

Oats records the default source as **You** and the default sink monitor as **Them** using PipeWire's PulseAudio interface. The monitor includes all sound playing through that output. Speakers leak into the microphone, so Oats runs PipeWire's WebRTC echo canceller on **You** with the speaker output as its reference. Call audio that plays through speakers stays out of **You**, and you still register when you talk over it. Keep unrelated audio off the call. Device changes may leave a short gap. Check the in-app warning if a device disappears.

Each meeting has a directory in `~/Meetings` named with the local date, time and title. It holds `You.wav`, `Them.wav`, `notes.md`, `transcript.txt` and `meeting.json`. Files are local and unencrypted. Protect your home directory. Interrupted recordings stay local.

Recording laws differ by place. Get consent before you record anyone.

## Transcription

By default, Oats transcribes on the same machine with whisper.cpp. On aarch64 it tries Vulkan first and retries on CPU.

You can send speech to another machine with a GPU instead. Install the x86_64 package there too, put a CUDA build of `whisper-server` at `~/.local/bin/whisper-server`, and set `OATS_REMOTE_HOST` to that machine's SSH host name in your desktop session. Oats connects with your existing SSH keys and never prompts for a password. On the GPU machine, the `oats-whisper` user service starts the server on loopback and stops it after 90 idle seconds. It runs only while a `llama-swap` user service is active, so the GPU is freed when that stops. If the remote machine is unavailable, Oats falls back to local transcription.

## Granola

Connect Granola from the header. Oats uses MCP OAuth with a loopback callback and stores credentials in Secret Service. **Connecting imports queued meetings**. Only the transcript, title, timing, source ID, typed notes and selected folder go to Granola. Audio stays on your machine.

Transcript import works on every Granola plan. Adding your typed notes and filing into folders need a paid plan.

Choose a folder before stopping. A folder can share the note with everyone who has access to it. The default keeps the import private. The link appears after the transcript is accepted. Granola writes the summary in the background. Keep Oats open while syncing or reopen it to resume. Queued imports retry each minute. If the private notes request loses its reply, check the Granola note before choosing whether to resend. This avoids adding the notes twice.

See [CLAUDE.md](CLAUDE.md) for how to build and verify.

## License

MIT. See [LICENSE](LICENSE). The package also includes whisper.cpp and its English base model, both under the MIT license.
