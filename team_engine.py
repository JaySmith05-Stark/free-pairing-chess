from __future__ import annotations
from dataclasses import dataclass, field
from typing import Literal

BoardOutcome = Literal["W", "D", "L", "BYE", "FF_W", "FF_L"]


@dataclass
class BoardResult:
    round_num: int
    board_num: int
    player_id: str
    opponent_player_id: str | None
    color: Literal["W", "B"] | None
    outcome: BoardOutcome
    points: float
    played: bool


@dataclass
class TeamMatch:
    round_num: int
    opponent_team_id: str | None
    is_home_white: bool  # True = odd boards White (1,3..), even boards Black (2,4..)
    match_points: float
    game_points: float
    played: bool
    board_results: list[BoardResult] = field(default_factory=list)


@dataclass
class Team:
    id: str
    name: str
    boards: list[str]  # Locked board order (player IDs for Board 1..K)
    average_rating: int = 1200
    tpn: int = 0
    active: bool = True
    received_unplayed_full_point: bool = False
    matches: list[TeamMatch] = field(default_factory=list)

    @property
    def match_points(self) -> float:
        return sum(m.match_points for m in self.matches)

    @property
    def game_points(self) -> float:
        return sum(m.game_points for m in self.matches)


def assign_team_tpns(teams: list[Team]) -> None:
    ordered = sorted(teams, key=lambda t: (-t.average_rating, t.name.lower(), t.id))
    for idx, t in enumerate(ordered, start=1):
        t.tpn = idx


def assign_board_colors(num_boards: int, is_home_white: bool) -> list[Literal["W", "B"]]:
    """FIDE C.04.6: First-named team gets White on odd boards (1,3..), Black on even (2,4..)."""
    colors: list[Literal["W", "B"]] = []
    for board in range(1, num_boards + 1):
        if is_home_white:
            colors.append("W" if board % 2 == 1 else "B")
        else:
            colors.append("B" if board % 2 == 1 else "W")
    return colors


def compute_olympiad_sb(teams: dict[str, Team], drop_lowest: bool = False) -> dict[str, float]:
    """
    Olympiad / Extended Sonneborn-Berger (ESB):
    Sum of (opponent's final Match Points * game points earned against that opponent).
    """
    mp_map = {tid: t.match_points for tid, t in teams.items()}
    result: dict[str, float] = {}
    for tid, t in teams.items():
        terms = [
            mp_map[m.opponent_team_id] * m.game_points
            for m in t.matches
            if m.opponent_team_id in mp_map and m.played
        ]
        if drop_lowest and len(terms) > 1:
            terms.remove(min(terms))
        result[tid] = round(sum(terms), 4)
    return result


def pair_team_swiss_round(teams: list[Team]) -> tuple[list[tuple[str, str]], str | None]:
    """
    Pairs teams by Match Points, Game Points, and TPN without rematches.
    Returns ([(home_team_id, away_team_id), ...], bye_team_id).
    """
    active = [t for t in teams if t.active]
    played_pairs = {
        tuple(sorted((t.id, m.opponent_team_id)))
        for t in teams
        for m in t.matches
        if m.opponent_team_id and m.played
    }

    pool = sorted(active, key=lambda t: (-t.match_points, -t.game_points, t.tpn))
    bye_id: str | None = None
    if len(pool) % 2 == 1:
        candidates = [t for t in reversed(pool) if not t.received_unplayed_full_point]
        bye_team = candidates[0] if candidates else pool[-1]
        bye_id = bye_team.id
        pool = [t for t in pool if t.id != bye_id]

    unpaired = list(pool)
    pairings: list[tuple[str, str]] = []
    while len(unpaired) >= 2:
        t1 = unpaired.pop(0)
        chosen_idx = 0
        for idx, cand in enumerate(unpaired):
            if tuple(sorted((t1.id, cand.id))) not in played_pairs:
                chosen_idx = idx
                break
        t2 = unpaired.pop(chosen_idx)
        pairings.append((t1.id, t2.id))

    return pairings, bye_id
