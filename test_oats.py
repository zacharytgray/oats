from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

import audio
import engine
import granola


class OatsTests(TestCase):
    def test_boundaries(self):
        vad = audio.Boundary()
        for _ in range(15):
            self.assertFalse(vad.push(b'\x00\x04'*(audio.FRAME//2)))
        for _ in range(5):
            self.assertFalse(vad.push(bytes(audio.FRAME)))
        self.assertTrue(vad.push(bytes(audio.FRAME)))
        self.assertEqual(vad.voiced, 15)

    def test_upload(self):
        api = mock.Mock()
        api.call.side_effect = [{"upload_id": "token"}, {"meeting_id": "n", "url": "link"}, {}, {}]
        m = dict(id="stable", title="Test", started="2026-07-20T10:00:00-05:00",
                 ended="2026-07-20T11:05:00-05:00", notes="## Hello", folder="f",
                 lines=[[3610, "Them", "B"*1000], [0, "You", "A"*99000], [3610, "You", "Hi"]])
        granola.sync(api, m, lambda m: None)
        first, second, notes, folder = api.call.call_args_list
        self.assertEqual(first.kwargs["source"], dict(app="oats", meeting_id="stable"))
        self.assertTrue(first.kwargs["more_parts"])
        self.assertLessEqual(len(first.kwargs["transcript"]), 100000)
        self.assertEqual(second.kwargs["upload_id"], "token")
        self.assertIn("You [1:00:10]: Hi", second.kwargs["transcript"])
        self.assertEqual(notes.kwargs["operations"], [dict(op="append", text="## Hello")])
        self.assertEqual(folder.kwargs, dict(note_id="n", folder_id="f"))
        self.assertEqual(m["status"], "Synced")

    def test_retry(self):
        api = mock.Mock()
        api.call.side_effect = [{"meeting_id": "n", "url": "link"}, {}, OSError(), {}]
        m = dict(id="stable", title="Test", started="2026-12-01T09:00:00-06:00",
                 ended="2026-12-01T09:10:00-06:00", notes="Hello", folder="f", lines=[[0, "You", "Hi"]])
        with self.assertRaises(OSError):
            granola.sync(api, m, lambda m: None)
        granola.sync(api, m, lambda m: None)
        self.assertEqual([c.args[0] for c in api.call.call_args_list],
                         ["create_meeting_note_from_transcript", "update_private_notes",
                          "add_note_to_folder", "add_note_to_folder"])

    def test_draft(self):
        with TemporaryDirectory() as tmp, mock.patch.object(engine, "ROOT", Path(tmp)):
            m = engine.draft()
            engine.handle(dict(op="edit", id=m["id"], title="Weekly / design", notes="- [ ] Ship", folder="f"))
            engine.meetings.clear()
            engine.load()
            self.assertEqual(engine.snapshot()["detail"]["notes"], "- [ ] Ship")
            self.assertEqual(engine.meetings[m["id"]]["folder"], "f")
            self.assertEqual(m["path"].parent, Path(tmp))

    def test_folder_permissions(self):
        api = object.__new__(granola.MCP)
        item = dict(id="f", title="Group", visibility="workspace", audience="all")
        api.call = mock.Mock(return_value={"folders": [dict(item, role="owner"), dict(item, role="viewer")]})
        self.assertEqual(api.folders(), [dict(id="f", name="Group", visibility="workspace", audience="all")])

    def test_devices(self):
        with mock.patch("audio.sp.check_output", side_effect=["mic\n", "speakers\n", "headphones\n"]):
            self.assertEqual(audio.device("You"), "mic")
            self.assertEqual(audio.device("Them"), "speakers.monitor")
            self.assertEqual(audio.device("Them"), "headphones.monitor")

    def test_echo_reference(self):
        # the mic track records through echo cancel pinned to the current mic and speakers
        confs = []
        proc = mock.Mock()
        proc.poll.return_value = None

        def start(cmd, **kwargs):
            confs.append(Path(cmd[2]).read_text())
            return proc
        with TemporaryDirectory() as tmp, mock.patch.dict("os.environ", XDG_RUNTIME_DIR=tmp), \
                mock.patch("audio.sp.Popen", side_effect=start), \
                mock.patch("audio.sp.check_output", side_effect=lambda cmd, **k: "1\tmic\n2\t"+name+"\n"):
            name = f"oats-mic-{audio.os.getpid()}"
            self.assertEqual(audio.canceller("mic", "speakers.monitor"), (proc, name))
            self.assertEqual(list(Path(tmp).iterdir()), [])
        conf = " ".join(confs[0].split())
        self.assertIn("monitor.mode = true", conf)
        self.assertIn('target.object = "mic"', conf)
        self.assertIn('target.object = "speakers" stream.capture.sink = true node.dont-fallback = true', conf)
        with mock.patch("audio.sp.check_output", side_effect=["mic\n", "speakers\n"]):
            self.assertEqual(audio.route("You"), ("mic", "speakers.monitor"))

    def test_pause(self):
        with mock.patch("audio.threading.Thread.start"), mock.patch("audio.time.monotonic", return_value=10) as clock:
            r = audio.Recording(None, None)
            clock.return_value = 14
            r.pause()
            clock.return_value = 40
            self.assertEqual(r.duration(), 4)
            r.pause()
            clock.return_value = 43
            self.assertEqual(r.duration(), 7)

    def test_fallback(self):
        response = b'{"transcription":[{"offsets":{"from":300},"text":"hello"}]}'
        with mock.patch("audio.REMOTE", "gpu-box"), \
                mock.patch("audio.sp.check_output", side_effect=[OSError(),response]):
            result = audio.infer(b"speech")
            self.assertEqual(result[1], [(.3, "hello")])
            self.assertTrue(result[0].startswith("Local"))

    def test_schema(self):
        api = object.__new__(granola.MCP)
        api.schemas = {"tool": {"properties": {"name": {}}, "required": ["name"]}}
        with self.assertRaises(ValueError):
            api.call("tool", unknown=True)
