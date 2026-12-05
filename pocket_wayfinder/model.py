"""Observations from the emulator and inputs selected by the agent."""

from dataclasses import dataclass

DIRECTIONS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}
BUTTONS = frozenset((*DIRECTIONS, "a", "b", "start", "select", "wait"))


@dataclass(frozen=True)
class Move:
    """Base hit chance and type matchup for a cartridge move."""

    name: str
    pp: int
    power: int
    effectiveness: float = 1.0
    accuracy: float = 1.0
    stab: bool = False
    type_id: int | None = None
    damage_estimate: int | None = None


@dataclass(frozen=True)
class TeamMember:
    name: str
    level: int
    hp: int
    max_hp: int
    moves: tuple[Move, ...] = ()
    can_learn_cut: bool = False
    can_learn_dig: bool = False
    status: int = 0  # Sleep turns in bits 0–2; poison, burn, freeze, paralysis in bits 3–6.
    can_learn_surf: bool = False
    can_learn_strength: bool = False
    can_learn_bubble_beam: bool = False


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
    map_width: int = 0
    map_height: int = 0
    last_outdoor: int | None = None
    cuttable_ahead: bool = False
    terrain_changes: tuple[tuple[int, int, bool], ...] = ()
    enemy_status: int = 0
    safari_steps_remaining: int | None = None
    surfing: bool = False
    strength_active: bool = False
    boulders: tuple[tuple[int, int], ...] = ()
    viridian_aisle_blocked: bool = False
    last_blackout_map: int | None = None
    map_blocks: bytes = b""
    inventory_quantities: tuple[int, ...] = ()
    money: int | None = None
    shop_item_id: int | None = None
    shop_quantity: int | None = None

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
