"""Prospective scheduling. Historical narrative events are sparse, not a duty log."""
from dataclasses import dataclass
from random import Random
from typing import Literal

Kind = Literal["sim", "real"]


@dataclass(frozen=True)
class Duty:
    phase: int
    joined: int
    due: int
    ready: int  # first free week after recovery, preparation and any active task
    last: Kind | None = None

    @property
    def natural(self) -> Kind:
        return "sim" if self.phase == 1 or self.last == "real" else "real"


def settle(team: dict[str, Duty], kind: Kind, start: int, completed: int,
           timeline: dict, rng: Random) -> dict[str, Duty]:
    """One locked card per call, or a solo natural task. Supply actual completion week."""
    paid = len(team) > 1
    if not 1 <= len(team) <= 6 or completed < start or kind not in ("sim", "real"):
        raise ValueError("Invalid task")
    for member, duty in team.items():
        if duty.phase not in (1, 2) or not max(duty.joined, duty.ready) <= start <= duty.due:
            raise ValueError(f"Unavailable: {member}")
        if completed - duty.joined > 104:
            raise ValueError(f"Service limit: {member}")
        if not paid and (start != duty.due or kind != duty.natural):
            raise ValueError("Early or changed task requires a team card")
        if (duty.phase == 1 or duty.last is None) and kind != duty.natural:
            raise ValueError("Phase or first task restriction")
    gap, = rng.choices(timeline["task_interval_citizen_weeks"], timeline["task_interval_weights"])
    return {m: Duty(d.phase, d.joined, completed + gap, completed + 1, kind)
            for m, d in team.items()}
