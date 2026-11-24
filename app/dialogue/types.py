from __future__ import annotations

from dataclasses import dataclass

from app.schemas import Action


@dataclass
class MachineResult:
    next_stage: str
    reply: str
    action: Action
