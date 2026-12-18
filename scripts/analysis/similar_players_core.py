"""The arithmetic of "how have similar players done against this defense?" (review assignment 02). Pure pandas/numpy, no Databricks.

Input: one row per PLAYED regular-season appearance (columns in GAME_COLUMNS). Nothing here reads playoffs, play-in or cup games, so the
prior windows are built after filtering, never across game types.

For each appearance the "profile" and the baseline come only from that player's 10 appearances BEFORE it (add_priors). A case is one
target appearance: the opponent's last WINDOW completed games before it (same season, strictly earlier) supply candidate appearances against
that opponent; peers are the candidates that look like the target by their own prior profile (find_peers); the answer is the mean of
(actual minus own prior-10 average) over the peers, each player-game counting once (summarize). Whether it may be shown as a headline is
decided separately (headline_ok), so the arithmetic and the small-sample rule can be tested apart.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

GAME_COLUMNS = ["game_id", "person_id", "game_date", "season", "team_id", "opp_id", "is_home", "started", "minutes",
                "pts", "fg3m", "fga", "fg3a", "reb", "ast", "position"]
STATS = ["pts", "fg3m", "fga", "fg3a", "minutes", "ast", "reb"]  # headline stats first (points, made threes), then the details
PRIOR_GAMES = 10
EPS = 1e-9  # "within 5 minutes" includes exactly 5; this keeps float rounding from excluding it
PARAMS = {
    "window": 20,        # the opponent's last 20 completed games
    "usual_starts": 5,   # "usual starter" = started at least 5 of the prior 10
    "minutes": 5.0,      # within 5 minutes of prior-10 average
    "fga36": 4.0,        # within 4 field-goal attempts per 36 minutes
    "three_share": 0.15, # within 15 percentage points of three-point attempt share
    "min_rows": 15, "min_players": 8, "min_games": 8,  # the headline minimum
}


def family(position, scheme: str = "first"):
    """Broad position family from the listed label, or None when there is no usable label.
    "first": the first letter (G, F, C).  "broad": anything with a C is a big, otherwise G labels are guards, F labels forwards."""
    if position is None or (isinstance(position, float) and np.isnan(position)) or str(position).strip() == "":
        return None
    p = str(position).strip().upper()
    if scheme == "first":
        return p[0] if p[0] in "GFC" else None
    if "C" in p:
        return "C"
    if p[0] in "GF":
        return "G" if p == "G" or p == "G-F" else "F"
    return None


def add_priors(games: pd.DataFrame, family_scheme: str = "first") -> pd.DataFrame:
    """Sort by player and date and add, for each appearance, what the player's previous 10 appearances say. Needs all 10 (else prior_n < 10
    and the appearance is not usable as a target or a peer). The appearance itself is never inside its own window."""
    g = games.sort_values(["person_id", "game_date", "game_id"]).reset_index(drop=True).copy()
    by = g.groupby("person_id", sort=False)
    prior = {}
    for col in ["pts", "fg3m", "fga", "fg3a", "minutes", "ast", "reb"]:
        prior[col] = by[col].transform(lambda s: s.shift(1).rolling(PRIOR_GAMES, min_periods=PRIOR_GAMES).sum())
    g["prior_n"] = by["game_id"].transform(lambda s: s.shift(1).rolling(PRIOR_GAMES, min_periods=1).count()).fillna(0).astype(int)
    g["prior_starts"] = by["started"].transform(lambda s: s.astype(float).shift(1).rolling(PRIOR_GAMES, min_periods=PRIOR_GAMES).sum())
    for col, tot in prior.items():
        g[f"avg_{col}"] = tot / PRIOR_GAMES
    g["prior_minutes_avg"] = g["avg_minutes"]
    g["prior_fga36"] = 36 * prior["fga"] / prior["minutes"]
    g["prior_three_share"] = np.where(prior["fga"] > 0, prior["fg3a"] / prior["fga"].where(prior["fga"] > 0), np.nan)
    g["prior_pts36"] = 36 * prior["pts"] / prior["minutes"]
    g["usual_starter"] = g["prior_starts"] >= PARAMS["usual_starts"]
    g["family"] = g["position"].map(lambda p: family(p, family_scheme))
    g["usable"] = (g["prior_n"] == PRIOR_GAMES) & g["prior_starts"].notna() & g["prior_minutes_avg"].notna()
    for col in STATS:
        g[f"d_{col}"] = g[col] - g[f"avg_{col}"]  # actual minus own prior-10 average; NaN when either is missing
    g["d_pts36"] = 36 * g["pts"] / g["minutes"] - g["prior_pts36"]
    return g


def peer_mask(target, pool: pd.DataFrame, params: dict = PARAMS, use_family: bool = True) -> np.ndarray:
    """Which candidate rows look like the target, using only prior-10 profiles. The target's own appearances are never peers."""
    m = (pool["person_id"].to_numpy() != target["person_id"]) & pool["usable"].to_numpy()
    m &= pool["usual_starter"].to_numpy() == bool(target["usual_starter"])
    if use_family:
        m &= pool["family"].to_numpy() == target["family"]
    with np.errstate(invalid="ignore"):  # a missing three-point share compares False, so the row is left out
        m &= np.abs(pool["prior_minutes_avg"].to_numpy() - target["prior_minutes_avg"]) <= params["minutes"] + EPS
        m &= np.abs(pool["prior_fga36"].to_numpy() - target["prior_fga36"]) <= params["fga36"] + EPS
        m &= np.abs(pool["prior_three_share"].to_numpy() - target["prior_three_share"]) <= params["three_share"] + EPS
    return m


def summarize(peers: pd.DataFrame, stats=STATS) -> dict:
    """Mean paired change over the peer player-games, with the counts that go with it. A stat with no usable pair is None, never zero."""
    out = {"rows": len(peers), "players": int(peers["person_id"].nunique()), "games": int(peers["game_id"].nunique())}
    for s in stats:
        d = peers[f"d_{s}"].dropna()
        out[f"mean_{s}"] = float(d.mean()) if len(d) else None
        out[f"n_{s}"] = int(len(d))
    d = peers["d_pts"].dropna()
    if len(d) > 1:  # the games are the independent units (players on one team in one game share it), so the error is clustered by game
        resid = (peers.loc[d.index, "d_pts"] - d.mean()).groupby(peers.loc[d.index, "game_id"]).sum()
        out["se_pts"] = float(np.sqrt((resid**2).sum()) / len(d))
    else:
        out["se_pts"] = None
    out["max_player_share"] = float(peers["person_id"].value_counts(normalize=True).iloc[0]) if len(peers) else None
    out["median_pts"] = float(d.median()) if len(d) else None  # outlier check: mean vs median
    if len(d) and out["players"] > 1:  # repeated-player check: the most the mean moves when one player's games are left out
        pid = peers.loc[d.index, "person_id"]
        out["loo_shift_pts"] = float(max(abs(d[pid != p].mean() - d.mean()) for p in pid.unique()))
    else:
        out["loo_shift_pts"] = None
    return out


def headline_ok(s: dict, params: dict = PARAMS) -> bool:
    return s["rows"] >= params["min_rows"] and s["players"] >= params["min_players"] and s["games"] >= params["min_games"]


def _summ(person, game, D, mask) -> dict:
    """summarize() on arrays (the fast path used by build_cases; tests check the two agree)."""
    n = int(mask.sum())
    out = {"rows": n, "players": 0, "games": 0}
    for k, st in enumerate(STATS):
        out[f"mean_{st}"], out[f"n_{st}"] = None, 0
    out.update({"se_pts": None, "max_player_share": None, "median_pts": None, "loo_shift_pts": None})
    if n == 0:
        return out
    pp, gg, dd = person[mask], game[mask], D[mask]
    upl, pinv, pcnt = np.unique(pp, return_inverse=True, return_counts=True)
    out["players"], out["games"] = len(upl), len(np.unique(gg))
    out["max_player_share"] = float(pcnt.max() / n)
    for k, st in enumerate(STATS):
        ok = ~np.isnan(dd[:, k])
        out[f"n_{st}"] = int(ok.sum())
        out[f"mean_{st}"] = float(dd[ok, k].mean()) if ok.any() else None
    ok = ~np.isnan(dd[:, 0])  # column 0 is points
    d, gq, pq = dd[ok, 0], gg[ok], pinv[ok]
    if len(d):
        out["median_pts"] = float(np.median(d))
    if len(d) > 1:
        m = d.mean()
        _, ginv = np.unique(gq, return_inverse=True)
        out["se_pts"] = float(np.sqrt((np.bincount(ginv, weights=d - m) ** 2).sum()) / len(d))
    if len(d) and out["players"] > 1:
        tot, cnt = np.bincount(pq, weights=d, minlength=len(upl)), np.bincount(pq, minlength=len(upl))
        left = cnt < len(d)  # leaving out a player who has no usable points pair changes nothing
        out["loo_shift_pts"] = float(np.max(np.abs((d.sum() - tot[left]) / (len(d) - cnt[left]) - d.mean()))) if left.any() else 0.0
    return out


def build_cases(g: pd.DataFrame, params: dict = PARAMS, use_family: bool = True, first_season: int | None = None) -> pd.DataFrame:
    """One row per usable target appearance: the peer summary from the opponent's last `window` completed games before it."""
    g = g.assign(_fam=pd.factorize(g["family"])[0], _gid=pd.factorize(g["game_id"])[0])
    g.loc[g["family"].isna(), "_fam"] = -1
    dcols = [f"d_{st}" for st in STATS]
    rows = []
    for (opp, season), d in g.groupby(["opp_id", "season"], sort=False):
        if first_season is not None and season < first_season:
            continue
        d = d.sort_values(["game_date", "game_id"])
        order = {gid: i for i, gid in enumerate(dict.fromkeys(d["game_id"]))}  # this opponent's games, oldest first
        idx = d["game_id"].map(order).to_numpy()
        person, game, D = d["person_id"].to_numpy(), d["_gid"].to_numpy(), d[dcols].to_numpy(dtype=float)
        usable, starter, fam = d["usable"].to_numpy(), d["usual_starter"].to_numpy(), d["_fam"].to_numpy()
        mins, fga36, three = d["prior_minutes_avg"].to_numpy(), d["prior_fga36"].to_numpy(), d["prior_three_share"].to_numpy()
        starts = np.searchsorted(idx, np.arange(len(order) + 1), side="left")  # first row of each game
        for i in range(1, len(order)):
            lo, hi = starts[max(0, i - params["window"])], starts[i]
            sl = slice(lo, hi)
            for j in range(starts[i], starts[i + 1]):
                if not usable[j] or fam[j] < 0:
                    continue
                m = usable[sl] & (person[sl] != person[j]) & (starter[sl] == starter[j])
                if use_family:
                    m &= fam[sl] == fam[j]
                with np.errstate(invalid="ignore"):  # a missing three-point share compares False, so the row is left out
                    m &= np.abs(mins[sl] - mins[j]) <= params["minutes"] + EPS
                    m &= np.abs(fga36[sl] - fga36[j]) <= params["fga36"] + EPS
                    m &= np.abs(three[sl] - three[j]) <= params["three_share"] + EPS
                s = _summ(person[sl], game[sl], D[sl], m)
                everyone = usable[sl] & (person[sl] != person[j])
                od = D[sl][everyone, 0]
                od = od[~np.isnan(od)]
                row = d.iloc[j]
                s.update({"person_id": person[j], "game_id": row["game_id"], "game_date": row["game_date"], "season": season, "opp_id": opp,
                          "family": row["family"], "usual_starter": bool(starter[j]), "is_home": bool(row["is_home"]),
                          "t_minutes": mins[j], "t_fga36": fga36[j], "t_three_share": three[j],
                          "own_pts": D[j, 0], "own_fg3m": D[j, 1], "own_minutes": D[j, 4],
                          "overall_pts": float(od.mean()) if len(od) else None, "window_games": int(len(np.unique(game[sl]))),
                          "headline": headline_ok(s, params)})
                rows.append(s)
    return pd.DataFrame(rows)
