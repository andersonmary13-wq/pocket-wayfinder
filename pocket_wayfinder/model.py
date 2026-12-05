"""Observations from the emulator and inputs selected by the agent."""

from dataclasses import dataclass

DIRECTIONS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}
BUTTONS = frozenset((*DIRECTIONS, "a", "b", "start", "select", "wait"))


@dataclass(frozen=True)
class TeamMember:
    name: str
    level: int
    hp: int
    max_hp: int


@dataclass(frozen=True)
class Move:
    name: str
    pp: int
    power: int


@dataclass(frozen=True)
class Observation:
    mode: str = "boot"
    map_id: int = -1
    map_name: str = ""
    x: int = -1
    y: int = -1
    facing: str = ""
    badges: int = 0
    team: tuple[TeamMember, ...] = ()
    moves: tuple[Move, ...] = ()
    active_slot: int = 0
    enemy_name: str = ""
    enemy_hp: int = 0
    battle_kind: int = 0
    cursor: int = 0
    screen_text: tuple[str, ...] = ()
    message: str = ""
    inventory: tuple[str, ...] = ()
    story_flags: tuple[str, ...] = ()

    @property
    def position(self) -> tuple[int, int, int]:
        return (self.map_id, self.x, self.y)


@dataclass(frozen=True)
class Decision:
    button: str
    goal_en: str
    goal_pt: str
    reason_en: str
    reason_pt: str
    hold_frames: int = 2
    settle_frames: int = 10

    def __post_init__(self) -> None:
        if self.button not in BUTTONS:
            raise ValueError(f"Unsupported button: {self.button}")
        if self.hold_frames < 1 or self.settle_frames < 1:
            raise ValueError("Frame counts must be positive")
