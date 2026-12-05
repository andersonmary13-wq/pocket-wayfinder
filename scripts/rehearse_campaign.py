"""Exercise the real cartridge at full emulator speed without opening a stream."""

from argparse import ArgumentParser
import json
from pathlib import Path
from time import monotonic

from pocket_wayfinder.cut import knows_cut
from pocket_wayfinder.emulator import Emulator
from pocket_wayfinder.model import Observation
from pocket_wayfinder.policy import Policy
from pocket_wayfinder.rock_tunnel import LAVENDER
from pocket_wayfinder.rocket_hideout import has_silph_scope, inside_hideout
from pocket_wayfinder.storage import Storage, campaign_lock
from pocket_wayfinder.stream import GB_CLOCK, GB_FRAME_CYCLES
from pocket_wayfinder.tower import has_poke_flute


def milestone_reached(view: Observation, target: str) -> bool:
    if target == "cut_learned":
        return knows_cut(view)
    if target == "lavender_reached":
        return view.map_id == LAVENDER and view.mode == "overworld"
    if target == "rainbow_badge":
        return bool(view.badges & 8)
    if target == "silph_scope_extracted":
        return has_silph_scope(view) and not inside_hideout(view)
    if target == "poke_flute_received":
        return has_poke_flute(view)
    return target in view.story_flags


def rehearse(rom: Path, storage: Storage, max_frames: int, target_event: str) -> bool:
    started = monotonic()
    emulator = Emulator(rom)
    try:
        topology = emulator.topology
        policy = Policy(campaign=True, topology=topology)
        checkpoint = storage.load()
        if checkpoint is not None:
            emulator.load(checkpoint[0])
            policy.restore(checkpoint[1])

        frames = 0
        decisions = 0
        before = emulator.observe()
        last_report = None
        last_milestone = None
        next_scene_report = 0
        next_report = 0
        while frames < max_frames and not milestone_reached(before, target_event):
            decision = policy.choose(before)
            scene = (before.map_id, decision.goal_en)
            milestone = (before.badges, before.story_flags)
            scene_changed = scene != last_report and frames >= next_scene_report and before.mode == "overworld"
            if milestone != last_milestone or scene_changed or frames >= next_report:
                print(json.dumps({"frame": frames, "map": before.map_name, "position": before.position,
                                  "badges": before.badges.bit_count(), "flags": before.story_flags,
                                  "goal": decision.goal_en, "mode": before.mode, "button": decision.button,
                                  "candidate_maps": sorted({exit.destination for exit in
                                                            topology.possible_exits(before.map_id, before.last_outdoor)})}),
                      flush=True)
                last_report = scene
                last_milestone = milestone
                next_scene_report = frames + 600
                next_report = frames + 20000

            emulator.press(decision.button, decision.hold_frames)
            elapsed = decision.hold_frames + decision.settle_frames
            if not emulator.rehearse(elapsed):
                raise RuntimeError("The emulator stopped before campaign completion.")
            frames += elapsed
            after = emulator.observe()
            policy.learn(before, decision, after)
            if (after.badges, after.story_flags) != (before.badges, before.story_flags):
                storage.save(emulator.save(), policy.dump())
            before = after
            decisions += 1

        storage.save(emulator.save(), policy.dump())
        reached = milestone_reached(before, target_event)
        print(json.dumps({"target_event": target_event, "reached": reached,
                          "completed": "hall_of_fame" in before.story_flags, "frames": frames, "decisions": decisions,
                          "wall_seconds": round(monotonic() - started, 2),
                          "emulated_seconds": round(frames * GB_FRAME_CYCLES / GB_CLOCK, 2),
                          "position": before.position, "badges": before.badges.bit_count(),
                          "flags": before.story_flags,
                          "team": [{"name": member.name, "level": member.level, "hp": member.hp}
                                   for member in before.team]}), flush=True)
        return reached
    finally:
        emulator.close()


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--max-frames", type=int, required=True)
    parser.add_argument("--target-event", default="hall_of_fame")
    args = parser.parse_args()
    if args.max_frames <= 0:
        parser.error("--max-frames must be positive")
    storage = Storage(args.state_dir)
    with campaign_lock(storage.directory):
        return 0 if rehearse(args.rom, storage, args.max_frames, args.target_event) else 2


if __name__ == "__main__":
    raise SystemExit(main())
