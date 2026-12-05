"""Encode real-time RGB frames and emulator PCM with an external FFmpeg process."""

from contextlib import contextmanager
import os
from pathlib import Path
from queue import Empty, Full, Queue
import re
import socket
from subprocess import PIPE, Popen, TimeoutExpired
from tempfile import TemporaryDirectory
from threading import Event, Thread
from urllib.parse import urlsplit


VIDEO_RATE = 30
FRAME_WIDTH = 1280
FRAME_HEIGHT = 720
BYTES_PER_SAMPLE = 2
GB_CLOCK = 4_194_304
GB_FRAME_CYCLES = 70_224


def count_at_frame(frame: int, rate: int) -> int:
    return frame * GB_FRAME_CYCLES * rate // GB_CLOCK


def fit_audio(frame: int, rate: int, audio: bytes) -> bytes:
    samples = count_at_frame(frame, rate) - count_at_frame(frame - 1, rate)
    size = samples * BYTES_PER_SAMPLE
    if len(audio) % BYTES_PER_SAMPLE:
        raise ValueError("Emulator PCM ends mid-sample.")
    return audio[:size].ljust(size, b"\0")


@contextmanager
def private_encoder_preset(key_file: Path | None):
    if key_file is None:
        yield None
        return
    if os.name != "nt" and key_file.stat().st_mode & 0o077:
        raise PermissionError("Use owner-only permissions on the stream key file.")
    key = key_file.read_bytes()
    if not re.fullmatch(rb"[A-Za-z0-9_-]{8,200}", key):
        raise ValueError("The key file must contain the stream key without a trailing newline.")
    with TemporaryDirectory(prefix="wayfinder-encoder-") as directory:
        preset = Path(directory) / "youtube.ffpreset"
        preset.touch(mode=0o600)
        preset.write_bytes(b"rtmp_playpath=" + key + b"\n")
        yield preset


def youtube_output(url: str, preset: Path) -> list[str]:
    endpoint = urlsplit(url)
    if (
        endpoint.scheme != "rtmps"
        or endpoint.hostname not in {"a.rtmps.youtube.com", "b.rtmps.youtube.com"}
        or endpoint.port not in {None, 443}
        or endpoint.path != "/live2"
        or endpoint.username is not None
        or endpoint.password is not None
        or endpoint.query
        or endpoint.fragment
    ):
        raise ValueError("Use the YouTube RTMPS server URL without a stream key.")
    return [
        "-rw_timeout", "5000000", "-tls_verify", "1",
        "-fpre", str(preset), "-flvflags", "no_duration_filesize", "-f", "flv", url,
    ]


def ffmpeg_command(executable: str, audio_port: int, rate: int, output: list[str]) -> list[str]:
    return [
        executable, "-hide_banner", "-nostdin", "-loglevel", "warning", "-n",
        "-nostats", "-stats_period", "0.5", "-progress", "pipe:1",
        "-thread_queue_size", "8", "-f", "rawvideo", "-pixel_format", "rgb24",
        "-video_size", f"{FRAME_WIDTH}x{FRAME_HEIGHT}", "-framerate", str(VIDEO_RATE), "-i", "pipe:0",
        "-thread_queue_size", "16", "-probesize", "32", "-analyzeduration", "0",
        "-f", "s8", "-ar", str(rate), "-ac", "2", "-i", f"tcp://127.0.0.1:{audio_port}",
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-preset", "veryfast",
        "-tune", "zerolatency", "-pix_fmt", "yuv420p", "-g", "60", "-keyint_min", "60",
        "-sc_threshold", "0", "-b:v", "4M", "-minrate", "4M", "-maxrate", "4M",
        "-bufsize", "8M", "-x264-params", "nal-hrd=cbr", "-threads", "2",
        "-c:a", "aac", "-ar", "44100", "-b:a", "128k", *output,
    ]


class Encoder:
    """A bounded pair of inputs. A failed or lagging output can be replaced."""

    def __init__(self, executable: str, rate: int, output: list[str], diagnostics, *, redact: bytes = b""):
        self.failed = Event()
        self.stopping = Event()
        self.output_frames = 0
        self.audio_queue: Queue[bytes | None] = Queue(maxsize=128)
        self.video_queue: Queue[bytes | None] = Queue(maxsize=16)
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            self.listener.bind(("127.0.0.1", 0))
            self.listener.listen(1)
            self.listener.settimeout(0.25)
            port = self.listener.getsockname()[1]
            command = ffmpeg_command(executable, port, rate, output)
            environment = {name: value for name, value in os.environ.items() if name != "FFREPORT"}
            self.process = Popen(command, stdin=PIPE, stdout=PIPE,
                                 stderr=PIPE if redact else diagnostics, env=environment)
        except BaseException:
            self.listener.close()
            raise
        self.threads = tuple(Thread(target=target) for target in
                             (self._write_video, self._write_audio, self._read_progress))
        if redact:
            self.threads += (Thread(target=self._write_diagnostics, args=(diagnostics.name, redact)),)
        for thread in self.threads:
            thread.start()

    @property
    def healthy(self) -> bool:
        return not self.failed.is_set() and self.process.poll() is None

    def push(self, audio: bytes, video: bytes | None) -> bool:
        if not self.healthy:
            return False
        try:
            self.audio_queue.put_nowait(audio)
            if video is not None:
                self.video_queue.put_nowait(video)
        except Full:
            self.failed.set()
            return False
        return True

    def _drain(self, queue: Queue[bytes | None], send) -> None:
        while not self.stopping.is_set():
            try:
                data = queue.get(timeout=0.25)
            except Empty:
                continue
            if data is None:
                return
            send(data)

    def _write_video(self) -> None:
        try:
            with self.process.stdin as stream:
                self._drain(self.video_queue, stream.write)
        except OSError:
            self.failed.set()

    def _write_audio(self) -> None:
        try:
            while not self.stopping.is_set():
                try:
                    connection, _ = self.listener.accept()
                except TimeoutError:
                    continue
                with connection:
                    connection.settimeout(3)
                    self._drain(self.audio_queue, connection.sendall)
                return
        except OSError:
            self.failed.set()

    def _read_progress(self) -> None:
        with self.process.stdout as progress:
            for line in progress:
                key, _, value = line.strip().partition(b"=")
                if key == b"frame" and value.isdigit():
                    self.output_frames = int(value)

    def _write_diagnostics(self, path: str, secret: bytes) -> None:
        with self.process.stderr as stream, open(path, "ab", buffering=0) as log:
            for line in stream:
                log.write(line.replace(secret, b"[redacted]"))

    def close(self, *, graceful: bool) -> None:
        try:
            if graceful and self.healthy:
                self.video_queue.put(None, timeout=0.25)
                self.audio_queue.put(None, timeout=0.25)
                self.process.wait(timeout=5)
        except (Full, TimeoutExpired):
            pass
        finally:
            self.stopping.set()
            self.listener.close()
            if self.process.poll() is None:
                self.process.kill()
                self.process.wait(timeout=5)
            for thread in self.threads:
                thread.join(timeout=4)
