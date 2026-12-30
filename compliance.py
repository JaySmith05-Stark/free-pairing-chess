from __future__ import annotations
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from engine import Participant
from presets import PRESETS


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


FORMAT_FAMILY = {
    "swiss": "individual",
    "swiss_wl": "individual",
    "swiss_auto_rounds": "individual",
    "team_swiss": "team",
    "group_round_robin": "group",
}

TEAM_ONLY_TIEBREAKERS = {"olympiad_sb", "game_points", "away_wins"}


def resolve_tournament_config(
    preset_id: str,
    format_override: str | None = None,
    overrides: dict[str, Any] | None = None,
    num_participants: int | None = None,
) -> dict[str, Any]:
    if preset_id not in PRESETS:
        raise ValueError(f"Unknown preset_id: {preset_id}")

    base = deepcopy(PRESETS[preset_id])
    params = base["parameters"]
    modified = False

    if overrides:
        for section, vals in overrides.items():
            if isinstance(vals, dict) and isinstance(params.get(section), dict):
                params[section].update(vals)
            else:
                params[section] = vals
        modified = True

    stage_1 = params.get("stage_1") or {}
    preset_fmt = stage_1.get("format")
    effective_fmt = format_override or preset_fmt
    if format_override and format_override != preset_fmt:
        modified = True

    errors: list[str] = []
    warnings: list[str] = []

    if FORMAT_FAMILY.get(effective_fmt) != FORMAT_FAMILY.get(preset_fmt):
        errors.append(
            f"Format '{effective_fmt}' conflicts with preset '{base['display_name']}' ({preset_fmt})."
        )

    tiebreakers = set(params.get("tiebreakers", []))
    if effective_fmt != "team_swiss" and (tiebreakers & TEAM_ONLY_TIEBREAKERS):
        errors.append("Team-only tie-breakers cannot be used with a non-team format.")

    cut_top = (params.get("stage_2") or {}).get("cut_top")
    if num_participants is not None and cut_top and cut_top > num_participants:
        errors.append(f"Stage 2 cut ({cut_top}) exceeds participant count ({num_participants}).")

    rounds = stage_1.get("rounds")
    if num_participants is not None and rounds and effective_fmt == "swiss":
        if num_participants <= rounds + 2:
            warnings.append(f"Jamming risk: {num_participants} players across {rounds} rounds.")

    tier = base["compliance_tier"]
    if errors:
        tier = "invalid"
    elif modified and tier == "strict_fide":
        tier = "club_hybrid"
    elif modified:
        tier = "custom"

    rules_lines = [
        f"Stage 1: {effective_fmt} ({rounds or 'auto'} rounds)",
        f"Scoring: {params.get('scoring', {})}",
        f"Tie-breaks: {' -> '.join(params.get('tiebreakers', [])) or 'None'}",
    ]

    return {
        "preset_id": preset_id,
        "effective_format": effective_fmt,
        "compliance_tier": tier,
        "modified": modified,
        "rules_lines": rules_lines,
        "errors": errors,
        "warnings": warnings,
        "parameters": params,
    }
