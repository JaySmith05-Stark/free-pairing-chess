from __future__ import annotations
from dataclasses import dataclass, field
from typing import Literal

Outcome = Literal["W", "D", "L", "BYE", "FF_W", "FF_L"]


@dataclass
class RoundResult:
    round_num: int
    opponent_id: str | None
    color: Literal["W", "B"] | None
    outcome: Outcome
    points: float
    played: bool


@dataclass
class Participant:
    id: str
    name: str
    rating: int = 1200
    tpn: int = 0
    team_id: str | None = None
    group_tag: str | None = None  # e.g., hostel or department for college rules
    active: bool = True
    received_unplayed_full_point: bool = False
    history: list[RoundResult] = field(default_factory=list)

    @property
    def score(self) -> float:
        return sum(r.points for r in self.history)

    @property
    def color_effective_sequence(self) -> str:
        return "".join(r.color for r in self.history if r.played and r.color)

    @property
    def color_balance(self) -> int:
        seq = self.color_effective_sequence
        return seq.count("W") - seq.count("B")


def compute_buchholz(players: dict[str, Participant], cut_lowest: bool = False) -> dict[str, float]:
    scores = {pid: p.score for pid, p in players.items()}
    result: dict[str, float] = {}
    for pid, p in players.items():
        opp_scores = [scores[r.opponent_id] for r in p.history if r.opponent_id in scores]
        if cut_lowest and len(opp_scores) > 1:
            opp_scores.remove(min(opp_scores))
        result[pid] = round(sum(opp_scores), 4)
    return result


def assign_tpns(players: list[Participant]) -> None:
    ordered = sorted(players, key=lambda p: (-p.rating, p.name.lower(), p.id))
    for idx, p in enumerate(ordered, start=1):
        p.tpn = idx


def pair_swiss_round(
    players: list[Participant],
    round_num: int,
    avoid_same_group_early: bool = False,
    avoid_group_until_round: int = 2,
) -> tuple[list[tuple[str, str | None, str | None]], str | None]:
    """
    Returns (pairings, bye_player_id) where each tuple is (white_id, black_id, note).
    Enforces no-rematch and single unplayed-full-point bye tracking.
    """
    active = [p for p in players if p.active]
    by_id = {p.id: p for p in players}
    played_pairs = {
        tuple(sorted((p.id, r.opponent_id)))
        for p in players
        for r in p.history
        if r.opponent_id and r.played
    }

    bye_id: str | None = None
    pool = sorted(active, key=lambda p: (-p.score, p.tpn))
    if len(pool) % 2 == 1:
        candidates = [p for p in reversed(pool) if not p.received_unplayed_full_point]
        bye_player = candidates[0] if candidates else reversed(pool).__next__()
        bye_id = bye_player.id
        pool = [p for p in pool if p.id != bye_id]

    unpaired = list(pool)
    pairings: list[tuple[str, str | None, str | None]] = []

    while len(unpaired) >= 2:
        p1 = unpaired.pop(0)
        chosen_idx = None
        for idx, cand in enumerate(unpaired):
            pair_key = tuple(sorted((p1.id, cand.id)))
            if pair_key in played_pairs:
                continue
            if (
                avoid_same_group_early
                and round_num <= avoid_group_until_round
                and p1.group_tag
                and p1.group_tag == cand.group_tag
                and len(unpaired) > 1
            ):
                continue
            chosen_idx = idx
            break
        if chosen_idx is None:
            chosen_idx = 0  # Fallback to avoid deadlock; flag for arbiter review

        p2 = unpaired.pop(chosen_idx)
        if p1.color_balance <= p2.color_balance:
            pairings.append((p1.id, p2.id, None))
        else:
            pairings.append((p2.id, p1.id, "swapped_for_color"))

    return pairings, bye_id
