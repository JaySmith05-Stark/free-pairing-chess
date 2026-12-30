from engine import (
    Participant,
    RoundResult,
    assign_tpns,
    compute_buchholz,
    pair_swiss_round,
)
from team_engine import (
    Team,
    TeamMatch,
    assign_board_colors,
    assign_team_tpns,
    compute_olympiad_sb,
    pair_team_swiss_round,
)
from arena_engine import ArenaPlayer, ArenaTournament
from presets import get_preset, list_presets
from compliance import (
    AuditLog,
    audit_color_balance,
    check_preflight_swiss,
    check_tpn_modification_allowed,
)


def test_individual_swiss() -> None:
    roster = [
        Participant("p1", "Aarav", rating=1650, group_tag="Hostel-A"),
        Participant("p2", "Diya", rating=1580, group_tag="Hostel-A"),
        Participant("p3", "Rohan", rating=1520, group_tag="Hostel-B"),
        Participant("p4", "Ananya", rating=1490, group_tag="Hostel-B"),
        Participant("p5", "Kabir", rating=1430, group_tag="Hostel-C"),
    ]
    assign_tpns(roster)
    assert roster[0].tpn == 1 and roster[0].name == "Aarav"

    # Odd player count (5) -> must produce 2 boards + 1 bye
    pairings, bye_id = pair_swiss_round(roster, round_num=1, avoid_same_group_early=True)
    assert len(pairings) == 2
    assert bye_id is not None

    # Mark bye player as having received an unplayed full point
    players = {p.id: p for p in roster}
    players[bye_id].received_unplayed_full_point = True
    players[bye_id].history.append(RoundResult(1, None, None, "BYE", 1.0, False))

    # Next round bye must go to a different player
    _, bye_id_r2 = pair_swiss_round(roster, round_num=2)
    assert bye_id_r2 is not None and bye_id_r2 != bye_id

    # Buchholz smoke check
    bh = compute_buchholz(players, cut_lowest=False)
    assert len(bh) == 5
    print("[PASS] Individual Swiss engine")


def test_team_swiss() -> None:
    teams = [
        Team("t1", "Alpha", boards=["a1", "a2", "a3", "a4"], average_rating=1600),
        Team("t2", "Beta", boards=["b1", "b2", "b3", "b4"], average_rating=1550),
        Team("t3", "Gamma", boards=["c1", "c2", "c3", "c4"], average_rating=1500),
        Team("t4", "Delta", boards=["d1", "d2", "d3", "d4"], average_rating=1450),
    ]
    assign_team_tpns(teams)
    assert teams[0].tpn == 1

    # Alternating board colors check (FIDE C.04.6)
    assert assign_board_colors(4, is_home_white=True) == ["W", "B", "W", "B"]
    assert assign_board_colors(4, is_home_white=False) == ["B", "W", "B", "W"]

    pairings, bye_id = pair_team_swiss_round(teams)
    assert len(pairings) == 2 and bye_id is None

    # Record a match and check Olympiad SB
    teams[0].matches.append(TeamMatch(1, "t2", True, match_points=2.0, game_points=3.0, played=True))
    teams[1].matches.append(TeamMatch(1, "t1", False, match_points=0.0, game_points=1.0, played=True))
    team_map = {t.id: t for t in teams}
    osb = compute_olympiad_sb(team_map)
    assert osb["t2"] == 2.0  # t1 has 2 MP * t2's 1.0 GP
    print("[PASS] Team Swiss engine")


def test_offline_arena() -> None:
    arena = ArenaTournament(duration_minutes=60)
    for pid, name, rating in [
        ("a1", "Aarav", 1600),
        ("a2", "Diya", 1550),
        ("a3", "Rohan", 1500),
        ("a4", "Ananya", 1450),
    ]:
        arena.register_player(ArenaPlayer(pid, name, rating))

    boards = arena.pair_available()
    assert len(boards) == 2

    # First win gives 2 pts (streak=1), second win gives 2 pts (streak=2 -> On Fire)
    b1 = boards[0]
    w_id = b1.white_id
    arena.report_result(b1.board_num, "W")
    assert arena.players[w_id].score == 2
    assert arena.players[w_id].win_streak == 1

    # Simulate a 3rd win after entering On Fire state + Berserk (+1)
    arena.players[w_id].win_streak = 2
    arena._apply_score(arena.players[w_id], "W", berserk=True)
    assert arena.players[w_id].score == 7  # 2 + (2*2 + 1)

    arena.freeze()
    assert arena.pair_available() == []
    print("[PASS] Offline Arena engine")


def test_presets() -> None:
    all_presets = list_presets()
    assert len(all_presets) == 10

    modified = get_preset("fide_world_blitz", {"stage_1": {"rounds": 7}})
    assert modified["modified"] is True
    assert "(Modified)" in modified["display_name"]
    assert modified["parameters"]["stage_1"]["rounds"] == 7

    # Original preset must stay untouched
    original = get_preset("fide_world_blitz")
    assert original["parameters"]["stage_1"]["rounds"] == 13
    print("[PASS] Presets registry & override loader")


def test_compliance() -> None:
    # Jamming warning when players <= rounds + 2
    warnings = check_preflight_swiss(num_players=6, num_rounds=5)
    assert len(warnings) == 1 and "Jamming risk" in warnings[0]

    # TPN freeze after Round 4
    assert check_tpn_modification_allowed(4) is True
    assert check_tpn_modification_allowed(5) is False

    # Color balance audit (3 consecutive Whites must be flagged)
    p = Participant("x1", "TestPlayer", tpn=1)
    for r in range(1, 4):
        p.history.append(RoundResult(r, f"opp{r}", "W", "W", 1.0, True))
    audit = audit_color_balance([p])
    assert len(audit["violations"]) >= 1

    # Immutable audit log
    log = AuditLog()
    log.record("MANUAL_SWAP", 2, "Swapped Board 3 and Board 4 for accessibility")
    assert len(log.events) == 1
    print("[PASS] Compliance & audit log")


def main() -> None:
    test_individual_swiss()
    test_team_swiss()
    test_offline_arena()
    test_presets()
    test_compliance()
    print("\nAll 5 backend modules passed!")


if __name__ == "__main__":
    main()
