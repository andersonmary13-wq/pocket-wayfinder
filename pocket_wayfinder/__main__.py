"""Operate one campaign and a bounded capture or live broadcast."""

from argparse import ArgumentParser
from dataclasses import asdict
import json
from pathlib import Path
import shutil
import signal
import sys
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

from .storage import Storage, campaign_lock, private_path
from .stream import (
    Encoder, GB_CLOCK, GB_FRAME_CYCLES, VIDEO_RATE, count_at_frame, fit_audio,
    private_encoder_preset, youtube_output,
)


FINALE_SECONDS = 3
FINALE_RECONNECT_SECONDS = 20


def arguments():
    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "status", "start", "stop"):
        command = commands.add_parser(name)
        command.add_argument("--state-dir", type=Path, required=True)
        if name != "run":
            continue
        command.add_argument("--rom", type=Path, required=True)
        command.add_argument("--battery-save", type=Path)
        duration = command.add_mutually_exclusive_group()
        duration.add_argument("--minutes", type=float)
        duration.add_argument("--until-complete", action="store_true")
        command.add_argument("--wait-for-start", action="store_true")
        command.add_argument("--ffmpeg", default="ffmpeg")
        command.add_argument("--font", type=Path)
        command.add_argument("--translations", type=Path)
        command.add_argument("--translation-model", type=Path)
        outputs = command.add_mutually_exclusive_group(required=True)
        outputs.add_argument("--capture", action="store_true")
        outputs.add_argument("--receiver-port", type=int)
        outputs.add_argument("--youtube-key-file", type=Path)
        command.add_argument("--youtube-ingest", default="rtmps://a.rtmps.youtube.com:443/live2")
    args = parser.parse_args()
    if args.command == "run":
        if args.minutes is None and not args.until_complete:
            args.minutes = 120
        if args.minutes is not None and not 0 < args.minutes <= 120:
            parser.error("--minutes must be greater than zero and at most 120")
        if args.receiver_port is not None and not 1 <= args.receiver_port <= 65535:
            parser.error("--receiver-port must be between 1 and 65535")
    return args


def output_options(args, directory: Path, run_id: str, segment: int, preset: Path | None) -> list[str]:
    if args.capture:
        return ["-f", "matroska", str(directory / f"capture-{run_id}-{segment:03}.mkv")]
    if args.receiver_port:
        return ["-flvflags", "no_duration_filesize", "-f", "flv", f"tcp://127.0.0.1:{args.receiver_port}"]
    if preset is None:
        raise ValueError("The YouTube output requires a private encoder preset.")
    return youtube_output(args.youtube_ingest, preset)


def install_stop_handlers(stop: Event):
    def request_stop(_number, _frame):
        stop.set()

    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, request_stop)


def run(args, storage: Storage) -> None:
    from .emulator import Emulator
    from .panel import Panel
    from .policy import Policy
    from .translation import Translator, offline_model_backend

    executable = shutil.which(args.ffmpeg)
    if executable is None:
        raise RuntimeError("FFmpeg was not found. Install it or use --ffmpeg.")
    run_id = uuid4().hex[:12]
    stop = Event()
    install_stop_handlers(stop)
    saved = storage.load()
    backend = offline_model_backend(private_path(args.translation_model)) if args.translation_model else None
    phrases = json.loads(private_path(args.translations).read_text(encoding="utf-8")) if args.translations else None
    panel = Panel(font_path=str(args.font) if args.font else None, translator=Translator(phrases=phrases, backend=backend))
    emulator = None
    try:
        emulator = Emulator(args.rom, battery_save=args.battery_save if saved is None else None)
        policy = Policy(campaign=args.until_complete, topology=emulator.topology)
        if saved is not None:
            emulator.load(saved[0])
            policy.restore(saved[1])
        key_file = private_path(args.youtube_key_file) if args.youtube_key_file else None
        with private_encoder_preset(key_file) as preset:
            output_options(args, storage.directory, run_id, 1, preset)
            play(args, storage, run_id, executable, emulator, panel, policy, stop, preset)
    finally:
        if emulator is not None:
            emulator.close()
        panel.close()


def play(args, storage, run_id, executable, emulator, panel, policy, stop, preset):
    start = monotonic()
    deadline = None if args.until_complete else start + args.minutes * 60
    pace = start
    next_checkpoint = start + 30
    next_status = start
    next_retry = start
    observation = emulator.observe()
    before = observation
    decision = None
    frames = 0
    next_decision = 0
    encoder = None
    segment = 0
    encoded = 0
    submitted = 0
    phase = "failed"
    waiting_for_start = args.wait_for_start and not storage.start_gate_released()
    finale_deadline = None
    finale_baseline = 0
    finale_encoded = 0
    secret = preset.read_bytes().split(b"=", 1)[1].strip() if preset else b""
    storage.record("run_started", run_id=run_id, position=list(observation.position))
    try:
        with (storage.directory / f"encoder-{run_id}.log").open("ab", buffering=0) as diagnostics:
            while not stop.is_set() and (deadline is None or monotonic() < deadline):
                now = monotonic()
                if finale_deadline is not None:
                    visible_frames = finale_encoded
                    if encoder is not None:
                        visible_frames += max(0, encoder.output_frames - finale_baseline)
                    if visible_frames >= FINALE_SECONDS * VIDEO_RATE or now >= finale_deadline:
                        break
                if now >= next_status:
                    if storage.should_stop(run_id):
                        stop.set()
                        break
                    if waiting_for_start and storage.should_start(run_id):
                        storage.save(emulator.save(), policy.dump())
                        storage.release_start_gate(run_id)
                        waiting_for_start = False
                        next_checkpoint = now + 30
                        storage.record("agent_started", run_id=run_id, frame=frames)
                    storage.set_status(
                        phase="running", run_id=run_id, emulated_frames=frames, segment=segment,
                        waiting_for_start=waiting_for_start,
                        output_frames=encoded + (encoder.output_frames if encoder else 0),
                        position=list(observation.position), badges=observation.badges,
                    )
                    next_status = now + 1
                if not waiting_for_start and finale_deadline is None and frames >= next_decision:
                    observation = emulator.observe()
                    if decision is not None:
                        progress = policy.learn(before, decision, observation)
                        storage.record("decision_result", run_id=run_id, frame=frames,
                                       progress=progress, before=list(before.position), after=list(observation.position),
                                       enemy_hp=observation.enemy_hp, badges=observation.badges, mode=observation.mode)
                    if args.until_complete and "hall_of_fame" in observation.story_flags:
                        storage.save(emulator.save(), policy.dump())
                        storage.record("campaign_completed", run_id=run_id, frame=frames)
                        finale_deadline = now + FINALE_RECONNECT_SECONDS
                        # FFmpeg can report already queued pre-finale video after
                        # this point. Submissions, rather than progress, mark the split.
                        finale_baseline = submitted
                        decision = None
                    else:
                        if now >= next_checkpoint:
                            storage.save(emulator.save(), policy.dump())
                            next_checkpoint = now + 30
                        before = observation
                        decision = policy.choose(before)
                        storage.record("decision", run_id=run_id, frame=frames, **asdict(decision))
                        emulator.press(decision.button, decision.hold_frames)
                        next_decision = frames + decision.hold_frames + decision.settle_frames
                if encoder is None and now >= next_retry:
                    segment += 1
                    output = output_options(args, storage.directory, run_id, segment, preset)
                    encoder = Encoder(executable, emulator.sample_rate, output, diagnostics, redact=secret)
                    storage.record("encoder_started", run_id=run_id, segment=segment)
                if not emulator.tick():
                    raise RuntimeError("The emulator stopped advancing.")
                frames += 1
                if encoder is not None:
                    video = None
                    if count_at_frame(frames, VIDEO_RATE) != count_at_frame(frames - 1, VIDEO_RATE):
                        observation = emulator.observe()
                        video = panel.render(emulator.video(), observation, decision)
                    audio = fit_audio(frames, emulator.sample_rate, emulator.audio())
                    if encoder.push(audio, video):
                        if video is not None:
                            submitted += 1
                    else:
                        encoder.close(graceful=False)
                        encoded += encoder.output_frames
                        if finale_deadline is not None:
                            finale_encoded += max(0, encoder.output_frames - finale_baseline)
                            finale_baseline = 0
                        submitted = 0
                        storage.record("encoder_lost", run_id=run_id, segment=segment)
                        encoder = None
                        next_retry = now + 2
                pace += GB_FRAME_CYCLES / GB_CLOCK
                delay = pace - monotonic()
                if delay > 0:
                    sleep(delay)
                elif delay < -0.25:
                    pace = monotonic()
            phase = "completed" if finale_deadline is not None and not stop.is_set() else "stopped"
    finally:
        try:
            if finale_deadline is None:
                storage.save(emulator.save(), policy.dump())
            observation = emulator.observe()
        except Exception:
            phase = "failed"
            raise
        finally:
            if encoder is not None:
                encoder.close(graceful=phase in ("stopped", "completed"))
                encoded += encoder.output_frames
                if finale_deadline is not None:
                    finale_encoded += max(0, encoder.output_frames - finale_baseline)
            if not stop.is_set() and (encoded == 0 or (
                finale_deadline is not None and finale_encoded < FINALE_SECONDS * VIDEO_RATE
            )):
                phase = "failed"
            finale_status = {"finale_output_frames": finale_encoded} if finale_deadline is not None else {}
            storage.set_status(phase=phase, run_id=run_id, emulated_frames=frames, segment=segment,
                               output_frames=encoded, position=list(observation.position), badges=observation.badges,
                               waiting_for_start=False, **finale_status)
            storage.record("run_ended", run_id=run_id, phase=phase, frames=frames,
                           position=list(observation.position), badges=observation.badges,
                           output_frames=encoded, **finale_status)
    if phase == "failed":
        if finale_deadline is not None:
            raise RuntimeError("FFmpeg did not report sufficient encoded finale output. See the private encoder log.")
        raise RuntimeError("FFmpeg did not report encoded output. See the private encoder log.")


def main() -> int:
    args = arguments()
    try:
        storage = Storage(args.state_dir, create=args.command == "run")
        if args.command == "status":
            print(json.dumps(storage.status(), ensure_ascii=False, indent=2))
        elif args.command == "start":
            print("Start requested." if storage.request_start() else "No campaign is waiting for start.")
        elif args.command == "stop":
            print("Stop requested." if storage.request_stop() else "No campaign is marked running.")
        else:
            with campaign_lock(storage.directory):
                run(args, storage)
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        print(f"Pocket Wayfinder: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
