import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from pocket_wayfinder.__main__ import arguments, play
from pocket_wayfinder.model import Decision, Observation
from pocket_wayfinder.storage import Storage, campaign_lock
from pocket_wayfinder.stream import GB_CLOCK, GB_FRAME_CYCLES, count_at_frame, fit_audio, private_encoder_preset, youtube_output


class ClockTests(unittest.TestCase):
    def test_sample_budget_across_signed_32_bit_boundary(self):
        rate = 44_100
        boundary = ((2**31) * GB_CLOCK + rate * GB_FRAME_CYCLES - 1) // (rate * GB_FRAME_CYCLES)
        self.assertLess(count_at_frame(boundary - 1, rate), 2**31)
        self.assertGreaterEqual(count_at_frame(boundary, rate), 2**31)
        packet = fit_audio(boundary, rate, b"\x1a\xe6" * 900)
        self.assertEqual(len(packet) // 2, count_at_frame(boundary, rate) - count_at_frame(boundary - 1, rate))
        self.assertTrue(packet.startswith(b"\x1a\xe6"))

    def test_audio_silence_fills_only_missing_samples(self):
        audio = fit_audio(1, 48_000, b"\x15\xa1")
        self.assertEqual(audio, b"\x15\xa1" + bytes(len(audio) - 2))
        with self.assertRaises(ValueError):
            fit_audio(1, 48_000, b"\x04")


class StorageTests(unittest.TestCase):
    def test_checkpoint_and_stop_request_are_scoped_to_campaign(self):
        with TemporaryDirectory() as directory:
            storage = Storage(Path(directory))
            storage.save(b"recorded emulator state", {"actions": 10})
            self.assertEqual(storage.load(), (b"recorded emulator state", {"actions": 10}))
            storage.set_status(phase="running", run_id="first")
            self.assertTrue(storage.request_stop())
            self.assertTrue(storage.should_stop("first"))
            self.assertFalse(storage.should_stop("second"))
            storage.record("checkpoint", position=(0, 2, 4))
            self.assertEqual(json.loads((Path(directory) / "events.jsonl").read_text())["position"], [0, 2, 4])

    def test_second_writer_is_rejected(self):
        with TemporaryDirectory() as directory, campaign_lock(Path(directory)):
            with self.assertRaises(RuntimeError), campaign_lock(Path(directory)):
                self.fail("second campaign acquired the same lock")

    def test_start_request_is_scoped_to_the_waiting_run(self):
        with TemporaryDirectory() as directory:
            storage = Storage(Path(directory))
            self.assertFalse(storage.request_start())
            storage.set_status(phase="running", run_id="first", waiting_for_start=False)
            self.assertFalse(storage.request_start())
            storage.set_status(phase="running", run_id="first", waiting_for_start=True)
            self.assertTrue(storage.request_start())
            self.assertTrue(storage.should_start("first"))
            self.assertFalse(storage.should_start("second"))


class StartGateTests(unittest.TestCase):
    def test_default_is_bounded_and_completion_mode_rejects_a_time_limit(self):
        argv = ["pocket_wayfinder", "run", "--state-dir", "state", "--rom", "red.gb", "--capture"]
        with patch("sys.argv", argv):
            default = arguments()
            self.assertEqual(default.minutes, 120)
            self.assertFalse(default.until_complete)
            self.assertFalse(default.wait_for_start)
        with patch("sys.argv", [*argv, "--until-complete", "--wait-for-start"]):
            unbounded = arguments()
            self.assertIsNone(unbounded.minutes)
            self.assertTrue(unbounded.until_complete)
            self.assertTrue(unbounded.wait_for_start)
        with (patch("sys.argv", [*argv, "--until-complete", "--minutes", "1"]),
              patch("sys.stderr"), self.assertRaises(SystemExit) as error):
            arguments()
        self.assertEqual(error.exception.code, 2)

    def test_gate_streams_before_release_and_accepts_a_stop_or_time_limit(self):
        for request in ("start", "resumed", "stop", "stop_without_output", "timeout", "hall_of_fame", "hall_of_fame_missing_output",
                        "hall_of_fame_reconnected", "hall_of_fame_lost_after_earlier_output",
                        "hall_of_fame_partial_output"):
            with self.subTest(request=request), TemporaryDirectory() as directory:
                storage = Storage(Path(directory))
                if request == "resumed":
                    storage.release_start_gate("earlier")
                clock = [0.0]
                stop = Event()

                def advance_time(delay):
                    clock[0] += delay

                emulator = Mock(sample_rate=48_000)
                emulator.audio.return_value = b""
                emulator.save.side_effect = lambda: str(emulator.tick.call_count).encode("ascii")
                panel = Mock()
                policy = Mock()
                policy.dump.return_value = {}
                policy.learn.return_value = True
                policy.choose.return_value = Decision("a", "Goal", "Objetivo", "Act", "Agir")
                encoder = Mock(output_frames=0)
                replacement = Mock(output_frames=0)
                complete = request.startswith("hall_of_fame")
                reconnects = request in ("hall_of_fame_reconnected", "hall_of_fame_lost_after_earlier_output")
                output_missing = request in ("hall_of_fame_missing_output", "hall_of_fame_lost_after_earlier_output")
                partial_output = request == "hall_of_fame_partial_output"

                def observe():
                    flags = ("hall_of_fame",) if complete and emulator.tick.call_count >= 7 else ()
                    return Observation(story_flags=flags)

                def push(_audio, video):
                    if reconnects and emulator.tick.call_count == 13:
                        # Delayed progress for the queued pre-finale frames.
                        encoder.output_frames = count_at_frame(12, 30)
                        return False
                    if video is not None and not output_missing and not reconnects and request != "stop_without_output":
                        if not partial_output or emulator.tick.call_count <= 18:
                            encoder.output_frames += 1
                    if emulator.tick.call_count == 5 and not complete and request != "resumed":
                        self.assertTrue(storage.status()["waiting_for_start"])
                        if request != "stop_without_output":
                            self.assertGreater(encoder.output_frames, 0)
                        policy.choose.assert_not_called()
                        emulator.press.assert_not_called()
                        if request == "start":
                            self.assertTrue(storage.request_start())
                        elif request in ("stop", "stop_without_output"):
                            self.assertTrue(storage.request_stop())
                    if clock[0] > 25:
                        stop.set()
                    return True

                def push_reconnected(_audio, video):
                    if video is not None and not output_missing:
                        replacement.output_frames += 1
                    if clock[0] > 25:
                        stop.set()
                    return True

                emulator.observe.side_effect = observe
                encoder.push.side_effect = push
                replacement.push.side_effect = push_reconnected
                args = SimpleNamespace(minutes=None if complete else 0.04, capture=True,
                                       wait_for_start=not complete, until_complete=complete)
                with (patch("pocket_wayfinder.__main__.Encoder", side_effect=(encoder, replacement)),
                      patch("pocket_wayfinder.__main__.monotonic", side_effect=lambda: clock[0]),
                      patch("pocket_wayfinder.__main__.sleep", side_effect=advance_time)):
                    if output_missing or partial_output:
                        with self.assertRaisesRegex(RuntimeError, "did not report sufficient encoded finale output"):
                            play(args, storage, "current", "ffmpeg", emulator, panel, policy, stop, None)
                    else:
                        play(args, storage, "current", "ffmpeg", emulator, panel, policy, stop, None)

                if request in ("start", "resumed") or complete:
                    policy.choose.assert_called()
                    emulator.press.assert_called_with("a", 2)
                else:
                    policy.choose.assert_not_called()
                    emulator.press.assert_not_called()
                if complete:
                    emulator.press.assert_called_once()
                    emulator.save.assert_called_once()
                    self.assertEqual(storage.load()[0], b"12")
                    self.assertGreater(emulator.tick.call_count, 120)
                    self.assertEqual(storage.status()["finale_output_frames"] == 0, output_missing)
                if reconnects:
                    self.assertEqual(storage.status()["segment"], 2)
                    self.assertGreater(storage.status()["output_frames"], 0)
                expected = "failed" if output_missing or partial_output else "completed" if complete else "stopped"
                self.assertEqual(storage.status()["phase"], expected)
                self.assertFalse(storage.status()["waiting_for_start"])
                self.assertEqual(storage.start_gate_released(), request in ("start", "resumed"))


class DestinationTests(unittest.TestCase):
    def test_only_private_preset_path_is_passed_to_ffmpeg(self):
        with TemporaryDirectory() as directory:
            key = Path(directory) / "stream.key"
            key.touch(mode=0o600)
            key.write_bytes(b"example-key")
            with private_encoder_preset(key) as preset:
                output = youtube_output("rtmps://a.rtmps.youtube.com:443/live2", preset)
                self.assertEqual(output[output.index("-fpre") + 1], str(preset))
                self.assertNotIn("example-key", " ".join(output))
                self.assertEqual(preset.read_bytes(), b"rtmp_playpath=example-key\n")
                for destination in ("rtmp://a.rtmps.youtube.com/live2", "rtmps://example.test/live2",
                                    "rtmps://a.rtmps.youtube.com/live2/secret"):
                    with self.subTest(destination=destination), self.assertRaises(ValueError):
                        youtube_output(destination, preset)
            self.assertFalse(preset.exists())

    def test_key_cannot_add_an_option_to_the_preset(self):
        with TemporaryDirectory() as directory:
            key = Path(directory) / "stream.key"
            key.touch(mode=0o600)
            key.write_bytes(b"example-key\ntls_verify=0")
            with self.assertRaises(ValueError), private_encoder_preset(key):
                self.fail("accepted multiple preset lines from key input")
