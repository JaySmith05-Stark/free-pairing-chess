from __future__ import annotations
from dataclasses import dataclass, field
from typing import Literal

ArenaOutcome = Literal["W", "D", "L"]


@dataclass
class ArenaPlayer:
    id: str
    name: str
    rating: int = 1200
    score: int = 0
    win_streak: int = 0
    games_played: int = 0
    last_opponent_id: str | None = None
    in_queue: bool = True
    color_balance: int = 0  # W - B

    @property
    def is_on_fire(self) -> bool:
        return self.win_streak >= 2


@dataclass
class ActiveBoard:
    board_num: int
    white_id: str
    black_id: str
    white_berserk: bool = False
    black_berserk: bool = False


@dataclass
class ArenaTournament:
    duration_minutes: int = 60
    players: dict[str, ArenaPlayer] = field(default_factory=dict)
    idle_queue: list[str] = field(default_factory=list)
    active_boards: dict[int, ActiveBoard] = field(default_factory=dict)
    free_boards: list[int] = field(default_factory=list)
    next_board_num: int = 1
    is_frozen: bool = False

    def register_player(self, player: ArenaPlayer) -> None:
        self.players[player.id] = player
        if player.in_queue and player.id not in self.idle_queue:
            self.idle_queue.append(player.id)

    def _allocate_board_num(self) -> int:
        if self.free_boards:
            self.free_boards.sort()
            return self.free_boards.pop(0)
        num = self.next_board_num
        self.next_board_num += 1
        return num

    def pair_available(self) -> list[ActiveBoard]:
        """Pairs compatible idle players immediately and assigns them to free boards."""
        if self.is_frozen:
            return []

        created: list[ActiveBoard] = []
        # Sort idle queue by score descending, then rating descending
        self.idle_queue.sort(
            key=lambda pid: (-self.players[pid].score, -self.players[pid].rating)
        )

        while len(self.idle_queue) >= 2:
            p1_id = self.idle_queue.pop(0)
            p1 = self.players[p1_id]

            chosen_idx = 0
            for idx, cand_id in enumerate(self.idle_queue):
                if cand_id != p1.last_opponent_id:
                    chosen_idx = idx
                    break

            p2_id = self.idle_queue.pop(chosen_idx)
            p2 = self.players[p2_id]

            # Assign White to the player with lower color_balance
            if p1.color_balance <= p2.color_balance:
                white, black = p1, p2
            else:
                white, black = p2, p1

            white.in_queue = False
            black.in_queue = False
            white.color_balance += 1
            black.color_balance -= 1

            board_num = self._allocate_board_num()
            board = ActiveBoard(board_num=board_num, white_id=white.id, black_id=black.id)
            self.active_boards[board_num] = board
            created.append(board)

        return created

    def report_result(
        self,
        board_num: int,
        outcome: ArenaOutcome,
        white_berserk: bool = False,
        black_berserk: bool = False,
    ) -> None:
        """
        Records a finished board's result (from White's perspective: 'W', 'D', 'L'),
        updates Arena points (with 2x win streak and Berserk bonuses), and returns
        both players to the idle queue unless the tournament clock is frozen.
        """
        board = self.active_boards.pop(board_num)
        white = self.players[board.white_id]
        black = self.players[board.black_id]

        w_berserk = white_berserk or board.white_berserk
        b_berserk = black_berserk or board.black_berserk

        self._apply_score(white, outcome, w_berserk)
        black_outcome: ArenaOutcome = "L" if outcome == "W" else ("W" if outcome == "L" else "D")
        self._apply_score(black, black_outcome, b_berserk)

        white.games_played += 1
        black.games_played += 1
        white.last_opponent_id = black.id
        black.last_opponent_id = white.id

        self.free_boards.append(board_num)

        if not self.is_frozen:
            white.in_queue = True
            black.in_queue = True
            self.idle_queue.extend([white.id, black.id])

    @staticmethod
    def _apply_score(player: ArenaPlayer, outcome: ArenaOutcome, berserk: bool) -> None:
        multiplier = 2 if player.is_on_fire else 1
        if outcome == "W":
            player.score += (2 * multiplier) + (1 if berserk else 0)
            player.win_streak += 1
        elif outcome == "D":
            player.score += 1 * multiplier
            player.win_streak = 0
        else:
            player.win_streak = 0

    def standings(self) -> list[ArenaPlayer]:
        return sorted(
            self.players.values(),
            key=lambda p: (-p.score, -p.win_streak, p.games_played, -p.rating),
        )

    def freeze(self) -> None:
        """Stops new pairings when the global arena clock hits 00:00."""
        self.is_frozen = True
