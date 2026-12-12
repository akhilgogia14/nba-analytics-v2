import math
import random
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

LOG = ("person_id long, game_id string, player_name string, team_id long, opponent_team_id long, is_home boolean, game_date date, season int, "
       "season_label string, season_type string, started boolean, minutes double, pts long, reb long, ast long")
CTX = ("team_id long, game_id string, days_rest int, is_b2b boolean, games_in_4 long, games_in_6 long, is_3_in_4 boolean, is_4_in_6 boolean, "
       "stint_game_number int, opp_days_rest int, rest_edge int")
TEAM = "team_id long, game_id string, game_date date, season int, game_type string, pts long, opp_pts long, margin long"
POS = "person_id long, season int, position string"
GAMES_PER_SEASON = 30
SEASONS = (2022, 2023, 2024)


def make_data(seed=1):
    """Two players, one per team, who play each other 30 times a season for 3 seasons, plus some playoff games that must be ignored."""
    rnd = random.Random(seed)
    log, ctx, team, pos = [], [], [], []
    for season in SEASONS:
        start = date(season - 1, 10, 20)
        for i in range(GAMES_PER_SEASON):
            d, gid, home = start + timedelta(days=2 * i), f"g{season}{i:03d}", i % 2 == 0
            pts = {1: rnd.randint(10, 35), 2: rnd.randint(8, 30)}
            for pid, tid, opp in ((1, 1, 2), (2, 2, 1)):
                log.append((pid, gid, f"P{pid}", tid, opp, home if pid == 1 else not home, d, season, f"{season - 1}-{str(season)[2:]}", "regular-season",
                            rnd.random() < 0.8, float(rnd.randint(18, 38)), pts[pid], rnd.randint(1, 12), rnd.randint(0, 10)))
                ctx.append((tid, gid, 2, False, 2, 3, False, False, 1 + i % 3, 2, 0))
                team.append((tid, gid, d, season, "regular-season", pts[pid] + 80, pts[opp] + 80, pts[pid] - pts[opp]))
        for pid in (1, 2):
            pos.append((pid, season, "G" if pid == 1 else None))
        # a playoff game that must never reach the features
        log.append((1, f"p{season}", "P1", 1, 2, True, start + timedelta(days=200), season, "x", "playoffs", True, 40.0, 99, 20, 20))
    return log, ctx, team, pos


def run(spark, data):
    g = pytest.importorskip("gold_ml_features")
    log, ctx, team, pos = data
    return g.transform(spark.createDataFrame(log, LOG), spark.createDataFrame(ctx, CTX), spark.createDataFrame(team, TEAM), spark.createDataFrame(pos, POS))


def rows(df):
    return {(r["person_id"], r["game_id"]): r.asDict() for r in df.collect()}


def pct(values, p):
    s = sorted(values)
    pos = p * (len(s) - 1)
    lo, hi = math.floor(pos), math.ceil(pos)
    return s[lo] + (pos - lo) * (s[hi] - s[lo])


def ew(values):  # oldest to newest; the newest weighs 1, each older game 0.75 of the next
    n = len(values)
    w = [0.75 ** (n - 1 - i) for i in range(n)]
    return sum(v * x for v, x in zip(values, w)) / sum(w)


def test_features_match_a_hand_computation(spark):
    data = make_data()
    out = rows(run(spark, data))
    player1 = [r for r in data[0] if r[0] == 1 and r[9] == "regular-season"]       # chronological, regular season only
    i = GAMES_PER_SEASON + 12                                                        # his 13th game of 2023: 12 earlier games this season
    target, history = player1[i], player1[:i]
    row = out[(1, target[1])]
    last10 = [r[12] for r in history[-10:]]
    assert row["label_pts"] == target[12]
    assert row["pts_l10_mean"] == pytest.approx(sum(last10) / 10, abs=0.001)
    assert row["pts_l5_mean"] == pytest.approx(sum(last10[-5:]) / 5, abs=0.001)
    mean = sum(last10) / 10
    assert row["pts_l10_std"] == pytest.approx(math.sqrt(sum((x - mean) ** 2 for x in last10) / 9), abs=0.001)
    assert row["pts_l10_p10"] == pytest.approx(pct(last10, 0.1), abs=0.001) and row["pts_l10_p90"] == pytest.approx(pct(last10, 0.9), abs=0.001)
    assert row["pts_ew10"] == pytest.approx(ew(last10), abs=0.001)
    season = [r[12] for r in history[GAMES_PER_SEASON:]]
    assert row["season_games"] == 12 and row["pts_season_mean"] == pytest.approx(sum(season) / 12, abs=0.001)
    assert row["baseline_pts"] == pytest.approx(0.5 * mean + 0.5 * sum(season) / 12, abs=0.002)
    minutes = [r[11] for r in history]
    assert row["baseline_minutes"] == pytest.approx(ew(minutes[-12:]), abs=0.002)    # 12 games this season: the smoother over 12 games
    assert row["minutes_trend"] == pytest.approx(sum(minutes[-5:]) / 5 - sum(minutes[-10:]) / 10, abs=0.002)
    assert row["is_rotation"] == (sum(minutes[-10:]) / 10 >= 20)
    assert row["start_share_l10"] == pytest.approx(sum(1 for r in history[-10:] if r[10]) / 10, abs=0.001)
    assert (row["is_home"], row["position"], row["days_rest"], row["opponent_team_id"]) == (target[5], "G", 2, 2)


def test_first_game_of_a_season_uses_the_last_10_alone_and_a_missing_position_is_not_listed(spark):
    data = make_data()
    out = rows(run(spark, data))
    first = f"g2023{0:03d}"
    row1, row2 = out[(1, first)], out[(2, first)]
    assert row1["season_games"] == 0 and row1["pts_season_mean"] is None and row1["baseline_pts"] == row1["pts_l10_mean"]
    assert row2["position"] == "Not listed"


def test_only_regular_season_games_from_2022_23_with_ten_prior_games(spark):
    data = make_data()
    out = rows(run(spark, data))
    assert min(r["season"] for r in out.values()) == 2023
    assert not any(k[1].startswith("p") for k in out)                               # the playoff games are not rows
    assert len(out) == 2 * 2 * GAMES_PER_SEASON                                       # 2 players x seasons 2023 and 2024 x 30 games
    assert all(r["pts_l10_mean"] is not None for r in out.values())


def test_the_opponent_features_use_only_the_opponents_earlier_games(spark):
    data = make_data()
    out = rows(run(spark, data))
    team2 = [t for t in data[2] if t[0] == 2]                                         # team 2's games in order
    i = GAMES_PER_SEASON + 12
    earlier = team2[:i]
    row = out[(1, team2[i][1])]                                                       # player 1 (team 1) faces team 2 in that game
    assert row["opp_allowed_l10"] == pytest.approx(sum(t[6] for t in earlier[-10:]) / 10, abs=0.001)
    assert row["opp_margin_l10"] == pytest.approx(sum(t[7] for t in earlier[-10:]) / 10, abs=0.001)
    assert row["opp_allowed_season"] == pytest.approx(sum(t[6] for t in earlier[GAMES_PER_SEASON:]) / 12, abs=0.001)


# ---- the leakage test (docs/ml-contract.md section 5) ----

def scramble_from(data, cut):
    """Change every OUTCOME (the player's stats, started, and the team's scores) of every game on or after `cut`. The schedule stays."""
    log, ctx, team, pos = data
    rnd = random.Random(999)
    new_log = [r if r[6] < cut else r[:10] + (not r[10], float(rnd.randint(1, 48)), rnd.randint(0, 60), rnd.randint(0, 25), rnd.randint(0, 20)) for r in log]
    new_team = [t if t[2] < cut else t[:5] + (rnd.randint(60, 150), rnd.randint(60, 150), rnd.randint(-40, 40)) for t in team]
    return new_log, ctx, new_team, pos


def leaking_columns(spark, cut):
    """Features that moved on rows up to and including the cut date when the cut game and everything after it was scrambled."""
    g = pytest.importorskip("gold_ml_features")
    data = make_data()
    before, after = rows(run(spark, data)), rows(run(spark, scramble_from(data, cut)))
    bad = set()
    for key, a in before.items():
        if a["game_date"] > cut:
            continue
        b = after[key]
        for col in g.FEATURES:
            if a[col] != b[col]:
                bad.add(col)
    return bad, before, after


CUT = date(2023, 10, 20) + timedelta(days=2 * 12)       # the 13th game of 2023


def test_no_feature_changes_when_the_target_game_and_everything_after_it_is_scrambled(spark):
    bad, before, after = leaking_columns(spark, CUT)
    assert bad == set(), f"features that look at the target game or later: {sorted(bad)}"
    # the scramble really changed things (the test is not vacuous): labels at the cut differ, and later features move
    key = next(k for k, r in before.items() if r["game_date"] == CUT and k[0] == 1)
    assert before[key]["label_pts"] != after[key]["label_pts"] or before[key]["label_minutes"] != after[key]["label_minutes"]
    later = [k for k, r in before.items() if r["game_date"] > CUT + timedelta(days=30)]
    assert any(before[k]["pts_l10_mean"] != after[k]["pts_l10_mean"] for k in later)


def test_the_leakage_test_catches_a_planted_leak(spark, monkeypatch):
    g = pytest.importorskip("gold_ml_features")
    monkeypatch.setattr(g, "WINDOW_END", 0)              # every window now includes the current game: a deliberate leak
    bad, _, _ = leaking_columns(spark, CUT)
    assert bad, "the planted leak was not noticed"
    assert "pts_l10_mean" in bad and "pts_season_mean" in bad and "opp_allowed_l10" in bad


# ---- the gates (sql/gold/ml_features_gates.sql): clean on a good table, and each fires on its own corruption ----

def gate_results(spark, table_df, data):
    from silver_build import gates_sql
    text = (Path(__file__).resolve().parent.parent / "sql" / "gold" / "ml_features_gates.sql").read_text().replace("workspace.nba_v2_gold.player_game_log", "log_v")
    log = spark.createDataFrame(data[0], LOG)
    from pyspark.sql import functions as F
    log.withColumn("is_regular_season", F.col("season_type") == "regular-season").createOrReplaceTempView("log_v")
    table_df.createOrReplaceTempView("ml_v")
    return {r[0]: int(r[1]) for r in spark.sql(gates_sql(text, "ml_v")).collect()}


def test_gates_pass_on_a_clean_table(spark):
    data = make_data()
    res = gate_results(spark, run(spark, data), data)
    assert len(res) == 14 and all(v == 0 for v in res.values()), res


def _f():
    from pyspark.sql import functions as F
    return F


@pytest.mark.parametrize("gate, corrupt", [
    ("key_not_unique", lambda df: df.union(df.limit(1))),
    ("key_has_null", lambda df: df.withColumn("game_id", _f().when(_f().col("game_date") == date(2023, 10, 20), _f().lit(None)).otherwise(_f().col("game_id")))),
    ("row_count_differs_from_log", lambda df: df.limit(df.count() - 1)),
    ("rows_missing_or_extra", lambda df: df.filter(_f().col("game_id") != "g2023015")),
    ("label_differs_from_log", lambda df: df.withColumn("label_pts", _f().col("label_pts") + 1)),
    ("last10_differs_from_recompute", lambda df: df.withColumn("reb_l10_mean", _f().col("reb_l10_mean") + 0.5)),
    ("season_mean_differs_from_recompute", lambda df: df.withColumn("ast_season_mean", _f().col("ast_season_mean") + 0.5)),
    ("baseline_differs_from_recompute", lambda df: df.withColumn("baseline_pts", _f().col("baseline_pts") + 1)),
    ("season_games_wrong", lambda df: df.withColumn("season_games", _f().col("season_games") + 1)),
    ("rotation_flag_wrong", lambda df: df.withColumn("is_rotation", ~_f().col("is_rotation"))),
    ("range_or_spread_invalid", lambda df: df.withColumn("pts_l10_p10", _f().col("pts_l10_p90") + 1)),
    ("required_value_missing", lambda df: df.withColumn("baseline_minutes", _f().lit(None).cast("double"))),
    ("position_not_allowed", lambda df: df.withColumn("position", _f().lit("Wing"))),
    ("rest_or_flags_impossible", lambda df: df.withColumn("days_rest", _f().lit(-1))),
])
def test_each_ml_features_gate_fires_on_its_own_corruption(spark, gate, corrupt):
    data = make_data()
    res = gate_results(spark, corrupt(run(spark, data)), data)
    assert res[gate] > 0, (gate, res)
