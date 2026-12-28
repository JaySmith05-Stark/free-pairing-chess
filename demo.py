import json
from pathlib import Path
from engine import (
    Participant,
    RoundResult,
    assign_tpns,
    compute_buchholz,
    pair_swiss_round,
)

def load_preset(filename: str) -> dict:
    preset_path = Path(__file__).parent / filename
    return json.loads(preset_path.read_text(encoding="utf-8"))

def record_result(p1: Participant, p2: Participant, round_num: int, outcome: str) -> None:
    """outcome is from p1's perspective: 'W', 'D', or 'L'."""
    if outcome == "W":
        p1_pts, p2_pts, p2_out = 1.0, 0.0, "L"
    elif outcome == "L":
        p1_pts, p2_pts, p2_out = 0.0, 1.0, "W"
    else:
        p1_pts, p2_pts, p2_out = 0.5, 0.5, "D"

    p1.history.append(RoundResult(round_num, p2.id, "W", outcome, p1_pts, True))
    p2.history.append(RoundResult(round_num, p1.id, "B", p2_out, p2_pts, True))

def print_standings(players: dict[str, Participant], title: str) -> None:
    bh = compute_buchholz(players, cut_lowest=False)
    bh_cut1 = compute_buchholz(players, cut_lowest=True)
    ranked = sorted(
        players.values(),
        key=lambda p: (-p.score, -bh_cut1[p.id], -bh[p.id], p.tpn),
    )
    print(f"\n=== {title} ===")
    print(f"{'Rank':<5} {'Name':<14} {'TPN':<4} {'Score':<6} {'BH-Cut1':<8} {'BH':<6} {'Group'}")
    print("-" * 55)
    for rank, p in enumerate(ranked, start=1):
        print(
            f"{rank:<5} {p.name:<14} {p.tpn:<4} {p.score:<6.1f} "
            f"{bh_cut1[p.id]:<8.1f} {bh[p.id]:<6.1f} {p.group_tag}"
        )

def main() -> None:
    preset = load_preset("fide_world_blitz.json")
    print(f"Loaded preset: {preset['display_name']} ({preset['parameters']['meta']['time_control']})")

    roster = [
        Participant("p1", "Aarav", rating=1650, group_tag="Hostel-A"),
        Participant("p2", "Diya", rating=1580, group_tag="Hostel-A"),
        Participant("p3", "Rohan", rating=1520, group_tag="Hostel-B"),
        Participant("p4", "Ananya", rating=1490, group_tag="Hostel-B"),
        Participant("p5", "Kabir", rating=1430, group_tag="Hostel-C"),
        Participant("p6", "Meera", rating=1380, group_tag="Hostel-C"),
        Participant("p7", "Vikram", rating=1310, group_tag="Hostel-D"),
        Participant("p8", "Sneha", rating=1250, group_tag="Hostel-D"),
    ]
    assign_tpns(roster)
    players = {p.id: p for p in roster}

    # Simulated results per board for 3 rounds (from White's perspective)
    simulated_outcomes = [
        ["W", "W", "D", "L"],  # Round 1
        ["D", "W", "L", "W"],  # Round 2
        ["W", "D", "W", "L"],  # Round 3
    ]

    for rnd, outcomes in enumerate(simulated_outcomes, start=1):
        pairings, bye_id = pair_swiss_round(
            list(players.values()),
            round_num=rnd,
            avoid_same_group_early=True,
            avoid_group_until_round=2,
        )
        print(f"\n--- Round {rnd} Pairings ---")
        for board, (w_id, b_id, note) in enumerate(pairings, start=1):
            w_player, b_player = players[w_id], players[b_id]
            res = outcomes[board - 1]
            note_txt = f" [{note}]" if note else ""
            print(f"Board {board}: {w_player.name} (W) vs {b_player.name} (B) -> {res}{note_txt}")
            record_result(w_player, b_player, rnd, res)
        if bye_id:
            print(f"Bye: {players[bye_id].name}")

        print_standings(players, f"Standings After Round {rnd}")

if __name__ == "__main__":
    main()
