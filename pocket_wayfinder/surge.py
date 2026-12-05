"""Search the Vermilion Gym switch puzzle through normal interactions."""

from .model import DIRECTIONS, Observation
from .ship import Contact

SURGE_GOAL = ("Earn the Thunder Badge from Lt. Surge.", "Conquistar a Insígnia do Trovão de Lt. Surge.")
VERMILION_GYM = 0x5C
FIRST_LOCK = "surge_first_lock_open"
SECOND_LOCK = "surge_second_lock_open"
TREE_APPROACH = (15, 17)
TREE = (15, 18)

_CANS = tuple((x, y) for x in range(1, 10, 2) for y in range(7, 12, 2))
_CAN_INDEX = {point: index for index, point in enumerate(_CANS)}


class SurgePuzzle:
    def __init__(self):
        self.checked: set[int] = set()
        self.first: int | None = None
        self.attempts: dict[int, int] = {}
        self.pending: int | None = None

    def contacts(self, view: Observation) -> tuple[tuple[Contact, ...], tuple[str, str]]:
        if SECOND_LOCK in view.story_flags:
            return (Contact(5, 2, "up"), Contact(4, 1, "right")), (
                "Challenge Lt. Surge.", "Desafiar Lt. Surge.",
            )
        if FIRST_LOCK in view.story_flags and self.first is not None:
            x, y = _CANS[self.first]
            choices = [index for index, (other_x, other_y) in enumerate(_CANS)
                       if abs(x - other_x) + abs(y - other_y) == 2 or index == 0]
            candidate = choices[self.attempts.get(self.first, 0) % len(choices)]
        else:
            if len(self.checked) == len(_CANS):
                self.checked.clear()
            candidate = min(index for index in range(len(_CANS)) if index not in self.checked)
        x, y = _CANS[candidate]
        approaches = tuple(Contact(x - dx, y - dy, facing) for facing, (dx, dy) in DIRECTIONS.items()
                           if 0 <= x - dx < 10)
        return approaches, ("Check a trash can for a switch.", "Procurar um interruptor na lixeira.")

    def observe(self, before: Observation, action: str, after: Observation) -> None:
        if before.map_id != VERMILION_GYM or after.map_id != VERMILION_GYM or SECOND_LOCK in before.story_flags:
            self.pending = None
            return
        if action == "a" and before.mode == "overworld" and before.facing in DIRECTIONS:
            dx, dy = DIRECTIONS[before.facing]
            self.pending = _CAN_INDEX.get((before.x + dx, before.y + dy))
        if before.position != after.position:
            self.pending = None
        target = self.pending
        if target is None:
            return
        if FIRST_LOCK in before.story_flags and FIRST_LOCK not in after.story_flags:
            if self.first is not None:
                self.attempts[self.first] = self.attempts.get(self.first, 0) + 1
            self.first = None
            self.checked.clear()
            self.pending = None
        elif FIRST_LOCK not in before.story_flags and FIRST_LOCK in after.story_flags:
            self.first = target
            self.pending = None
        elif after.mode in ("dialogue", "yes_no") and FIRST_LOCK not in before.story_flags:
            self.checked.add(target)
            self.pending = None

    def dump(self) -> dict:
        return {"checked": sorted(self.checked), "first": self.first, "attempts": self.attempts, "pending": self.pending}

    def restore(self, state: dict) -> None:
        self.checked = set(state.get("checked", ()))
        self.first = state.get("first")
        self.attempts = {int(index): attempts for index, attempts in state.get("attempts", {}).items()}
        self.pending = state.get("pending")
