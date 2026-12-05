import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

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
