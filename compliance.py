from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from engine import Participant


@dataclass(frozen=True)
class AuditEvent:
    timestamp: str
    event_type: str  # e.g., "RESULT_EDIT", "MANUAL_SWAP", "LATE_ENTRY", "WITHDRAWAL"
    round_num: int
    description: str
    actor: str = "arbiter"
    metadata: dict[str, Any] = field(default_factory=dict)


class AuditLog:
    """Append-only log for transparency and dispute resolution."""

    def __init__(self) -> None:
        self._events: list[AuditEvent] = []

    def record(
        self,
        event_type: str,
        round_num: int,
        description: str,
        actor: str = "arbiter",
        metadata: dict[str, Any] | None = None,
    ) -> AuditEvent:
        event = AuditEvent(
            timestamp=datetime.now(timezone.utc).isoformat(),
            event_type=event_type,
            round_num=round_num,
            description=description,
            actor=actor,
            metadata=metadata or {},
        )
        self._events.append(event)
        return event

    @property
    def events(self) -> list[AuditEvent]:
        return list(self._events)


def check_preflight_swiss(num_players: int, num_rounds: int) -> list[str]:
    """
    Warns organizers before Round 1 if the tournament configuration risks
    deadlocked pairings ('jamming') or unfair structure.
    """
    warnings: list[str] = []
    if num_players < 2:
        warnings.append("At least 2 players are required to start a tournament.")
    if num_rounds < 1:
        warnings.append("Number of rounds must be at least 1.")
    if num_players >= 2 and num_players <= num_rounds + 2:
        warnings.append(
            f"Jamming risk: {num_players} players for {num_rounds} rounds is too tight. "
            "Consider a Round-Robin format or reducing the number of rounds."
        )
    return warnings


def check_tpn_modification_allowed(current_round: int, freeze_after_round: int = 4) -> bool:
    """FIDE rule: TPNs are provisional until registration closes and locked after Round 4."""
    return current_round <= freeze_after_round


def audit_color_balance(players: list[Participant]) -> dict[str, Any]:
    """
    Scans played-only color histories to verify FIDE absolute color rules:
    1) Color difference |W - B| <= 2
    2) No 3 consecutive games with the same color
    Also summarizes extra-White vs extra-Black counts.
    """
    violations: list[str] = []
    extra_white = 0
    extra_black = 0
    balanced = 0

    for p in players:
        seq = p.color_effective_sequence
        diff = seq.count("W") - seq.count("B")

        if abs(diff) > 2:
            violations.append(f"{p.name} (TPN {p.tpn}): color balance is {diff:+d} (exceeds ±2).")
        if "WWW" in seq or "BBB" in seq:
            violations.append(f"{p.name} (TPN {p.tpn}): received same color 3 times in a row ({seq}).")

        if diff > 0:
            extra_white += 1
        elif diff < 0:
            extra_black += 1
        else:
            balanced += 1

    return {
        "balanced_players": balanced,
        "extra_white_players": extra_white,
        "extra_black_players": extra_black,
        "violations": violations,
    }
