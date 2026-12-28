from __future__ import annotations
from copy import deepcopy
from typing import Any

PRESETS: dict[str, dict[str, Any]] = {
    "fide_world_blitz": {
        "preset_id": "fide_world_blitz",
        "display_name": "FIDE World Blitz Championship",
        "category": "Chess",
        "compliance_tier": "strict_fide",
        "parameters": {
            "stage_1": {"format": "swiss", "rounds": 13, "color_balance": True},
            "stage_2": {"format": "single_elimination", "cut_top": 8},
            "scoring": {"win": 1.0, "draw": 0.5, "loss": 0.0, "bye": 1.0},
            "tiebreakers": ["buchholz_cut_1", "buchholz", "aroc_1", "direct_encounter"],
            "meta": {"time_control": "3+2", "tpn_freeze_after_round": 4},
        },
    },
    "fide_world_rapid": {
        "preset_id": "fide_world_rapid",
        "display_name": "FIDE World Rapid Championship",
        "category": "Chess",
        "compliance_tier": "strict_fide",
        "parameters": {
            "stage_1": {"format": "swiss", "rounds": 13, "color_balance": True},
            "stage_2": {"format": "playoff_tie_for_first", "time_control": "3+2"},
            "scoring": {"win": 1.0, "draw": 0.5, "loss": 0.0, "bye": 1.0},
            "tiebreakers": ["buchholz_cut_1", "buchholz", "aroc_1", "direct_encounter"],
            "meta": {"time_control": "15+10", "tpn_freeze_after_round": 4},
        },
    },
    "fide_chess_olympiad": {
        "preset_id": "fide_chess_olympiad",
        "display_name": "FIDE Chess Olympiad (Team Swiss)",
        "category": "Team Chess",
        "compliance_tier": "strict_fide",
        "parameters": {
            "stage_1": {"format": "team_swiss", "rounds": 11, "boards": 4, "color_balance": True},
            "stage_2": None,
            "scoring": {"match_win": 2.0, "match_draw": 1.0, "match_loss": 0.0, "bye": 2.0},
            "tiebreakers": ["olympiad_sb", "game_points", "direct_encounter", "buchholz_cut_1"],
            "meta": {"time_control": "90+30", "tpn_freeze_after_round": 4},
        },
    },
    "fide_world_team_rapid": {
        "preset_id": "fide_world_team_rapid",
        "display_name": "FIDE World Team Rapid",
        "category": "Team Chess",
        "compliance_tier": "club_hybrid",
        "parameters": {
            "stage_1": {"format": "group_round_robin", "boards": 4},
            "stage_2": {"format": "single_elimination", "cut_top": 16},
            "scoring": {"match_win": 2.0, "match_draw": 1.0, "match_loss": 0.0},
            "tiebreakers": ["match_points", "direct_encounter", "game_points"],
            "meta": {"time_control": "15+10"},
        },
    },
    "fide_grand_swiss": {
        "preset_id": "fide_grand_swiss",
        "display_name": "FIDE Grand Swiss",
        "category": "Chess",
        "compliance_tier": "strict_fide",
        "parameters": {
            "stage_1": {"format": "swiss", "rounds": 11, "color_balance": True},
            "stage_2": None,
            "scoring": {"win": 1.0, "draw": 0.5, "loss": 0.0, "bye": 1.0},
            "tiebreakers": ["buchholz_cut_1", "buchholz", "sonneborn_berger", "direct_encounter"],
            "meta": {"time_control": "100/40 + 50/20 + 15 + 30s", "tpn_freeze_after_round": 4},
        },
    },
    "uefa_champions_league": {
        "preset_id": "uefa_champions_league",
        "display_name": "UEFA Champions League (League Phase)",
        "category": "Sports",
        "compliance_tier": "custom",
        "parameters": {
            "stage_1": {"format": "swiss", "rounds": 8, "color_balance": False},
            "stage_2": {"format": "play_in_and_r16", "auto_qualify": 8, "play_in": [9, 24]},
            "scoring": {"win": 3.0, "draw": 1.0, "loss": 0.0},
            "tiebreakers": ["score_differential", "total_scored", "away_wins"],
            "meta": {},
        },
    },
    "esports_major_swiss": {
        "preset_id": "esports_major_swiss",
        "display_name": "Valorant / CS Major (Esports Swiss)",
        "category": "Esports",
        "compliance_tier": "custom",
        "parameters": {
            "stage_1": {"format": "swiss_wl", "rounds": 5, "wins_to_advance": 3, "losses_to_eliminate": 3},
            "stage_2": {"format": "single_elimination", "cut_top": 8},
            "scoring": {"win": 1.0, "loss": 0.0},
            "tiebreakers": ["buchholz", "initial_seed", "direct_encounter"],
            "meta": {"elimination_and_advancement_bo": 3},
        },
    },
    "vgc_regional": {
        "preset_id": "vgc_regional",
        "display_name": "VGC / Pokemon Regional",
        "category": "Gaming",
        "compliance_tier": "custom",
        "parameters": {
            "stage_1": {"format": "swiss_auto_rounds", "color_balance": False},
            "stage_2": {"format": "single_elimination", "cut_top": 8},
            "scoring": {"win": 3.0, "draw": 1.0, "loss": 0.0},
            "tiebreakers": ["opponent_win_pct", "opponents_opponent_win_pct"],
            "meta": {"best_of": 3},
        },
    },
    "wsdc_debate": {
        "preset_id": "wsdc_debate",
        "display_name": "WSDC Debate (World Schools)",
        "category": "Debate",
        "compliance_tier": "custom",
        "parameters": {
            "stage_1": {"format": "swiss", "rounds": 6, "side_balance": True},
            "stage_2": {"format": "single_elimination", "cut_top": 8},
            "scoring": {"win": 1.0, "loss": 0.0, "track_speaker_points": True},
            "tiebreakers": ["team_wins", "total_speaker_points", "adjusted_speaker_points"],
            "meta": {"speaker_scale": "0-100"},
        },
    },
    "fifa_world_cup": {
        "preset_id": "fifa_world_cup",
        "display_name": "FIFA World Cup (Classic)",
        "category": "Sports",
        "compliance_tier": "custom",
        "parameters": {
            "stage_1": {"format": "group_round_robin", "group_size": 4, "advance_per_group": 2},
            "stage_2": {"format": "single_elimination", "cross_seed": True},
            "scoring": {"win": 3.0, "draw": 1.0, "loss": 0.0},
            "tiebreakers": ["score_differential", "total_scored", "direct_encounter"],
            "meta": {},
        },
    },
}


def list_presets() -> list[tuple[str, str, str]]:
    """Returns [(preset_id, display_name, category), ...]."""
    return [(k, v["display_name"], v["category"]) for k, v in PRESETS.items()]


def get_preset(preset_id: str, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """
    Loads a preset by ID and optionally applies parameter overrides.
    Automatically appends ' (Modified)' to display_name if any override is applied.
    """
    if preset_id not in PRESETS:
        raise ValueError(f"Unknown preset_id: {preset_id}")
    cfg = deepcopy(PRESETS[preset_id])
    if overrides:
        for section, values in overrides.items():
            if section in cfg["parameters"] and isinstance(values, dict) and isinstance(cfg["parameters"][section], dict):
                cfg["parameters"][section].update(values)
            else:
                cfg["parameters"][section] = values
        cfg["display_name"] = f"{cfg['display_name']} (Modified)"
        cfg["modified"] = True
    else:
        cfg["modified"] = False
    return cfg
