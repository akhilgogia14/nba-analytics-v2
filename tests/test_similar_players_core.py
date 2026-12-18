import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "analysis"))
import similar_players_core as sp  # noqa: E402

PRIOR = dict(minutes=30.0, pts=22, fg3m=2, fga=18, fg3a=6, reb=5, ast=4, started=True)


def appearances(pid, days_prior=10, prior=None, position="G", **_):
    """The player's 10 earlier appearances against a team that is not the one under study (opp 99), one a day in October."""
    p = {**PRIOR, **(prior or {})}
    return [dict(game_id=f"p{pid}-{d}", person_id=pid, game_date=f"2025-10-{d + 1:02d}", season=2026, team_id=pid, opp_id=99, is_home=True,
                 position=position, **p) for d in range(days_prior)]


def vs_defense(pid, gid, date, position="G", team=None, **stats):
    s = {**PRIOR, **stats}
    return dict(game_id=gid, person_id=pid, game_date=date, season=2026, team_id=team or pid, opp_id=1, is_home=False, position=position, **s)


def league(rows):
    return sp.add_priors(pd.DataFrame(rows))


def test_the_brief_example_mean_change_is_minus_three():
    # one player scores 18 against a prior 22, another 28 against a prior 30
    rows = appearances(1) + appearances(2, prior=dict(pts=30)) + [vs_defense(1, "d0", "2025-11-01", pts=18), vs_defense(2, "d0", "2025-11-01", pts=28)]
    g = league(rows)
    s = sp.summarize(g[g.opp_id == 1])
    assert (s["rows"], s["players"], s["games"]) == (2, 2, 1)
    assert s["mean_pts"] == -3.0 and s["n_pts"] == 2
    assert not sp.headline_ok(s)  # the arithmetic is separate from the small-sample rule


def test_headline_minimum_is_15_rows_8_players_8_games_and_nothing_is_filled_with_zero():
    ok = lambda r, p, g: sp.headline_ok({"rows": r, "players": p, "games": g})  # noqa: E731
    assert ok(15, 8, 8) and not ok(14, 8, 8) and not ok(15, 7, 8) and not ok(15, 8, 7)
    empty = sp.summarize(pd.DataFrame({c: [] for c in ["person_id", "game_id", "d_pts"] + [f"d_{s}" for s in sp.STATS]}))
    assert empty["rows"] == 0 and empty["mean_pts"] is None and empty["se_pts"] is None  # no peers: unavailable, not 0.0


def test_a_missing_value_drops_that_pair_for_that_stat_only():
    rows = appearances(1) + appearances(2) + [vs_defense(1, "d0", "2025-11-01", pts=20, fg3m=4), vs_defense(2, "d0", "2025-11-01", pts=26, fg3m=np.nan)]
    g = league(rows)
    s = sp.summarize(g[g.opp_id == 1])
    assert s["n_pts"] == 2 and s["n_fg3m"] == 1 and s["mean_fg3m"] == 2.0  # 4 against a prior 2
    assert s["mean_pts"] == 1.0  # (20-22 + 26-22) / 2


def test_prior_window_is_ten_earlier_appearances_only():
    g = league(appearances(1, days_prior=9) + [vs_defense(1, "d0", "2025-11-01")])
    assert not g[g.opp_id == 1].usable.iloc[0]  # nine earlier appearances is not a profile
    g = league(appearances(1) + [vs_defense(1, "d0", "2025-11-01", pts=99, minutes=48.0)])
    row = g[g.opp_id == 1].iloc[0]
    assert row.avg_pts == 22.0 and row.prior_minutes_avg == 30.0  # the game's own result is not in its own baseline


def edge(target_over=None, **cand):
    """A target and one candidate (in an earlier defended game) whose prior profile differs by `cand`."""
    pos = cand.pop("position", "G")
    rows = appearances(1, prior=target_over) + appearances(2, prior=cand.pop("prior", None), position=pos)
    rows += [vs_defense(2, "d0", "2025-11-01", position=pos), vs_defense(1, "d1", "2025-11-03")]
    c = sp.build_cases(league(rows))
    return c[c.person_id == 1].iloc[0]


def test_peer_rule_boundaries():
    assert edge(prior=dict(minutes=35.0)).rows == 1            # exactly 5 minutes apart counts
    assert edge(prior=dict(minutes=35.5)).rows == 0
    assert edge(prior=dict(fga=18 + 4 * 30 / 36 * 1)).rows == 1  # 4 attempts per 36 apart (30 minutes: +3.33 attempts)
    assert edge(prior=dict(fga=18 + 4.5 * 30 / 36)).rows == 0
    assert edge(prior=dict(fg3a=6 + 0.15 * 18)).rows == 1     # three-point share 15 points apart (fga unchanged)
    assert edge(prior=dict(fg3a=6 + 0.2 * 18)).rows == 0
    assert edge(position="F").rows == 0                        # different position family
    assert edge(prior=dict(started=False)).rows == 0           # different usual role (10 of 10 starts vs 0 of 10)
    assert edge(prior=dict(fga=0, fg3a=0)).rows == 0           # no attempts: share undefined, not comparable, not zero


def test_target_is_never_their_own_peer_and_a_later_game_is_not_in_the_window():
    rows = appearances(1) + [vs_defense(1, "d0", "2025-11-01"), vs_defense(1, "d1", "2025-11-03")]
    c = sp.build_cases(league(rows))
    assert c.rows.tolist() == [0]  # his own earlier game against the defense is "direct meetings", not a peer


def test_changing_a_game_cannot_change_that_games_peers_or_any_earlier_comparison():
    rows = []
    for pid in range(1, 6):
        rows += appearances(pid)
    for k, d in enumerate(["2025-11-01", "2025-11-03", "2025-11-05"]):
        rows += [vs_defense(pid, f"d{k}", d, pts=15 + pid + k) for pid in range(1, 6)]
    before = sp.build_cases(league(rows)).sort_values(["game_id", "person_id"]).reset_index(drop=True)
    changed = [dict(r, pts=r["pts"] + 40) if r["game_id"] == "d2" else r for r in rows]
    after = sp.build_cases(league(changed)).sort_values(["game_id", "person_id"]).reset_index(drop=True)
    keep = ["person_id", "game_id", "rows", "players", "games", "mean_pts", "overall_pts"]
    early = before.game_id != "d2"
    assert early.any() and before[early][keep].equals(after[early][keep])  # earlier comparisons identical
    last = before.game_id == "d2"  # that game's own peers (who they are, and the baselines) are decided before it
    assert before[last][["person_id", "rows", "players", "games"]].equals(after[last][["person_id", "rows", "players", "games"]])
    assert before[last].mean_pts.tolist() == after[last].mean_pts.tolist()  # peers come from games BEFORE d2, so d2's outcomes never enter
    assert (before[last].own_pts + 40).round(6).tolist() == after[last].own_pts.round(6).tolist()  # only the target's own result moved


def test_window_is_the_last_20_games_before_the_game():
    rows = []
    for pid in (1, 2):
        rows += appearances(pid)
    for k in range(23):
        rows += [vs_defense(2, f"d{k:02d}", f"2025-11-{k + 1:02d}", pts=30)]
    rows += [vs_defense(1, "d23", "2025-11-30", pts=22)]
    c = sp.build_cases(league(rows))
    last = c[c.game_id == "d23"].iloc[0]
    assert last.window_games == 20 and last.games == 20 and last.rows == 20


def test_fast_path_equals_the_readable_one_on_random_data():
    rng = np.random.default_rng(3)
    rows = []
    for pid in range(1, 25):
        pr = dict(minutes=float(rng.integers(20, 36)), pts=int(rng.integers(8, 26)), fg3m=int(rng.integers(0, 4)), fga=int(rng.integers(8, 20)), fg3a=int(rng.integers(2, 9)),
                  reb=int(rng.integers(2, 9)), ast=int(rng.integers(1, 8)), started=bool(pid % 2))
        rows += appearances(pid, prior=pr, position="GFC"[pid % 3])
        for k in range(4):
            rows.append(vs_defense(pid, f"d{k}", f"2025-11-{k + 1:02d}", position="GFC"[pid % 3], **{**pr, "pts": int(rng.integers(5, 35)), "fg3m": int(rng.integers(0, 6))}))
    g = league(rows)
    cases = sp.build_cases(g)
    assert cases.rows.sum() > 0
    checked = 0
    for _, c in cases[cases.rows > 1].iterrows():
        t = g[(g.person_id == c.person_id) & (g.game_id == c.game_id)].iloc[0]
        d = g[(g.opp_id == 1) & (g.game_date < t.game_date)]
        slow = sp.summarize(d[sp.peer_mask(t, d)])
        for k in ["rows", "players", "games", "mean_pts", "mean_fg3m", "se_pts", "median_pts", "max_player_share", "loo_shift_pts"]:
            both_missing = pd.isna(c[k]) and slow[k] is None  # no value is not zero, on either path
            assert both_missing or np.isclose(float(c[k]), float(slow[k])), (k, c[k], slow[k])
        checked += 1
    assert checked > 10
