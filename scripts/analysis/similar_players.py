"""Read-only prototype for review assignment 02: how have similar players done against this defense? (see docs/similar-players-prototype.md)

Runs the peer rule of similar_players_core.py on TUNING seasons only (regular seasons up to 2024-25; the final test window is never read),
prints coverage by player type, how large the peer answers are compared with chance, whether the defense-specific part repeats, and the
sensitivity checks. Writes nothing to Databricks. Usage:
    DATABRICKS_WAREHOUSE_ID=<id> .venv/bin/python scripts/analysis/similar_players.py [--cache games.parquet] [--out results.json]
"""
import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import similar_players_core as sp  # noqa: E402

LAST_TUNING_SEASON = 2025  # 2024-25. Season 2022 (2021-22) is loaded only so the first prior-10 windows are filled.
SQL = f"""
 SELECT g.game_id, g.person_id, g.game_date, g.season, g.team_id, g.opponent_team_id AS opp_id, g.is_home, g.started,
        CAST(g.minutes AS DOUBLE) AS minutes, g.pts, g.fg3m, g.fga, g.fg3a, g.reb, g.ast, p.position
 FROM workspace.nba_v2_silver.player_game g
 LEFT JOIN workspace.nba_v2_gold.player_season_position p ON p.person_id = g.person_id AND p.season = g.season
 WHERE g.played AND g.season_type = 'regular-season' AND g.season BETWEEN 2022 AND {LAST_TUNING_SEASON} AND g.minutes > 0 AND g.opponent_team_id IS NOT NULL"""


def load(cache):
    if cache and Path(cache).exists():
        return pd.read_parquet(cache)
    from databricks import sql
    from databricks.sdk.core import Config
    cfg = Config(profile=os.environ.get("DATABRICKS_CONFIG_PROFILE", "DEFAULT"))
    conn = sql.connect(server_hostname=cfg.host.replace("https://", ""), http_path=f"/sql/1.0/warehouses/{os.environ['DATABRICKS_WAREHOUSE_ID']}",
                       credentials_provider=lambda: cfg.authenticate)
    with conn.cursor() as cur:
        cur.execute(SQL)
        df = cur.fetchall_arrow().to_pandas()
    if cache:
        df.to_parquet(cache)
    return df


def player_type(r):
    """Coarse types for the coverage table (by the target's own prior-10 profile)."""
    if r.t_minutes < 15:
        return "low-minute (<15 min)"
    if r.t_three_share >= 0.5:
        return "perimeter shooter (3PA share >= 50%)"
    if r.family == "G" and r.t_fga36 >= 17:
        return "high-volume guard (FGA/36 >= 17)"
    if r.family == "any":  # position not used: split by the player's own profile only
        return "high-volume (FGA/36 >= 17)" if r.t_fga36 >= 17 else "other"
    return {"G": "other guard", "F": "wing / forward", "C": "center"}.get(r.family, "other")


def coverage(c, label):
    c = c[c.season >= 2023]  # 2022 only fills prior windows
    print(f"\n== Coverage: {label} ==  cases {len(c):,}, pass the headline rule {c.headline.mean():.1%}")
    c = c.assign(ptype=c.apply(player_type, axis=1))
    t = c.groupby("ptype").agg(cases=("headline", "size"), headline=("headline", "mean"), rows=("rows", "median"), players=("players", "median"), games=("games", "median")).round(2)
    print(t.to_string())
    t = c.groupby(["family", "usual_starter"]).agg(cases=("headline", "size"), headline=("headline", "mean"), rows=("rows", "median")).round(2)
    print(t.to_string())
    return c


def report(base, g3, label):
    """The answers, whether they carry to the target's own next result, whether the defense-specific part repeats, and sensitivity."""
    print(f"\n################ {label} ################")
    base = base[base.season >= 2023].copy()
    c = base[base.headline].copy()
    print(f"headline cases {len(c):,} of {len(base):,}")
    c["specific"] = c.mean_pts - c.overall_pts  # the peers' change minus the same defense's change for everyone on those dates
    print("== The answers ==")
    print(f"peer mean points change: mean {c.mean_pts.mean():+.2f}, sd {c.mean_pts.std():.2f}; middle 80% {c.mean_pts.quantile(.1):+.2f} to {c.mean_pts.quantile(.9):+.2f}")
    print(f"typical chance noise in one peer mean (game-clustered se): {c.se_pts.mean():.2f}; share whose mean is more than 2 se from zero: {(c.mean_pts.abs() > 2 * c.se_pts).mean():.1%} (about 5% if it were all chance)")
    print(f"defense-specific part (peer minus everyone, same dates): sd {c.specific.std():.2f}; share beyond +/-2: {(c.specific.abs() >= 2).mean():.1%}")
    role = base.groupby("usual_starter").own_pts.mean()
    print(f"league-wide change vs own prior 10, starters/bench: {role.get(True, float('nan')):+.2f} / {role.get(False, float('nan')):+.2f}")
    print("== Does it carry to the target's own next result? (cases overlap, so read as descriptive) ==")
    for col in ["mean_pts", "specific", "overall_pts"]:
        x = c[[col, "own_pts"]].dropna()
        print(f"  {col:12s} correlation with the target's own change {np.corrcoef(x[col], x.own_pts)[0, 1]:+.3f}; points per 1 point {np.polyfit(x[col], x.own_pts, 1)[0]:+.3f}")
    print("== Does the defense-specific part repeat? team-season, first half vs second half, and season to next ==")
    base["specific"] = base.mean_pts - base.overall_pts
    for grp, d in base[base.headline].groupby(["family", "usual_starter"]):
        d = d.assign(half=np.where(d.game_date < d.groupby(["opp_id", "season"]).game_date.transform("median"), 1, 2))
        h = d.groupby(["opp_id", "season", "half"]).specific.agg(["mean", "size"]).reset_index()
        h = h[h["size"] >= 20].pivot_table(index=["opp_id", "season"], columns="half", values="mean").dropna()
        s = d.groupby(["opp_id", "season"]).specific.agg(["mean", "size"]).reset_index()
        s = s[s["size"] >= 40]
        nxt = s.merge(s.assign(season=s.season - 1), on=["opp_id", "season"])
        r_half = np.corrcoef(h[1], h[2])[0, 1] if len(h) > 5 else float("nan")
        r_next = np.corrcoef(nxt.mean_x, nxt.mean_y)[0, 1] if len(nxt) > 5 else float("nan")
        print(f"  {grp[0]} {'starter' if grp[1] else 'bench  '} halves r {r_half:+.2f} (n={len(h)})   next season r {r_next:+.2f} (n={len(nxt)})")
    print("== Sensitivity ==")
    print(f"one player supplies more than 40% of the rows: {(c.max_player_share > .4).mean():.1%}; leaving out the most influential player moves the mean by a median of {c.loo_shift_pts.median():.2f} pts (chance noise {c.se_pts.median():.2f})")
    print(f"mean vs median differ by more than 1.0 pts in {((c.mean_pts - c.median_pts).abs() > 1).mean():.1%} of cases")
    print(f"headline-case share by home/away target: home {base[base.is_home].headline.mean():.1%}, away {base[~base.is_home].headline.mean():.1%}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache")
    ap.add_argument("--out")
    a = ap.parse_args()
    games = load(a.cache)
    games["game_date"] = pd.to_datetime(games["game_date"])
    assert games["season"].max() <= LAST_TUNING_SEASON, "the final test window must not be read"
    print(f"appearances {len(games):,}; seasons {sorted(games.season.unique())}; no listed position {games.position.isna().mean():.1%}")
    results = {}
    cases = {}
    for name, scheme, use_family in [("first-letter families (G, F, C)", "first", True), ("broad families (guard, forward, big)", "broad", True), ("no position (role and profile only)", "first", False)]:
        g = sp.add_priors(games, scheme)
        if not use_family:
            g["family"] = "any"  # role and profile only: the unlisted-position rows become usable too
        c = sp.build_cases(g, use_family=use_family)
        cases[name] = c
        results[name] = coverage(c, name)
    report(results["first-letter families (G, F, C)"], None, "PROPOSED RULE")
    g3 = sp.add_priors(games, "first")
    loose = {**sp.PARAMS, "minutes": 8, "fga36": 6, "three_share": 0.25, "window": 99}
    report(sp.build_cases(g3, loose), g3, "EXPLORATORY: profile loosened (8 min, 6 FGA/36, 25 pts) and the whole season so far")
    decided = {**sp.PARAMS, "minutes": 8, "fga36": 6, "three_share": 0.25}  # the owner's choice (2026-12-17): widened bands, role and profile only
    gn = g3.assign(family="any")
    for label, window in [("DECIDED RULE, last 20 games", 20), ("DECIDED RULE, whole season so far (the broader comparison)", 99)]:
        c = sp.build_cases(gn, {**decided, "window": window}, use_family=False)
        coverage(c, label)
        c = c[c.season >= 2023]
        print(f"share of cases that would say a direction (headline minimum met and |change| > 2 clustered errors): {(c.headline & (c.mean_pts.abs() > 2 * c.se_pts)).mean():.1%} of all cases, {(c.mean_pts.abs() > 2 * c.se_pts)[c.headline].mean():.1%} of those that meet the minimum")
        report(c, None, label)
    league = g3[g3.usable & (g3.season >= 2023)]
    print(f"\nleague-wide change vs own prior 10 by venue: home {league[league.is_home].d_pts.mean():+.2f}, away {league[~league.is_home].d_pts.mean():+.2f}")
    tight = sp.build_cases(g3, {**sp.PARAMS, "minutes": 3.0})
    print(f"minutes band 3 instead of 5 (proposed rule): headline coverage {tight[tight.season >= 2023].headline.mean():.1%}")
    print("pace: not in the silver player table, so not tested in this prototype")
    print("\n== What limits the sample? Share of cases that pass the headline rule when one part of the rule is loosened (first-letter families) ==")
    rows = []
    for label, over, fam in [("proposed rule", {}, True), ("no 3PA-share filter", {"three_share": 9}, True), ("no FGA/36 filter", {"fga36": 99}, True),
                             ("no minutes filter", {"minutes": 99}, True), ("no role (starter/bench) filter -> see note", {}, True),
                             ("window 40 games", {"window": 40}, True), ("window = whole season so far", {"window": 99}, True),
                             ("minutes 8, FGA/36 6, 3PA share 25 pts", {"minutes": 8, "fga36": 6, "three_share": 0.25}, True),
                             ("profile loosened + whole season", {"minutes": 8, "fga36": 6, "three_share": 0.25, "window": 99}, True)]:
        if "no role" in label:
            continue  # the role rule is not a distance, so it is not loosened here
        v = sp.build_cases(g3, {**sp.PARAMS, **over}, use_family=fam)
        v = v[v.season >= 2023].assign(ptype=lambda x: x.apply(player_type, axis=1))
        rows.append({"variant": label, "all": v.headline.mean(), **v.groupby("ptype").headline.mean().to_dict()})
    print(pd.DataFrame(rows).set_index("variant").round(3).to_string())


if __name__ == "__main__":
    main()
