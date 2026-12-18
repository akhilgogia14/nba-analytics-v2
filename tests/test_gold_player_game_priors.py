import random
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "analysis"))

SCHEMA = ("game_id string, person_id long, team_id long, game_date date, season int, season_type string, is_home boolean, opponent_team_id long, "
          "played boolean, started boolean, minutes double, pts long, reb long, ast long, fg3m long, fga long, fg3a long")
SEASONS = (2023, 2024)
PER_SEASON = 14


def make_data(seed=1):
    """Three players over two seasons (14 regular-season games each), plus rows that must be ignored: a playoff game with huge numbers inside
    each season, a did-not-play row and a 0-minute row. Player 3 takes no shots for his first 12 games."""
    rnd = random.Random(seed)
    rows = []
    for season in SEASONS:
        start = date(season - 1, 10, 20)
        for i in range(PER_SEASON):
            d, gid = start + timedelta(days=2 * i), f"g{season}{i:03d}"
            for pid in (1, 2, 3):
                shots = 0 if pid == 3 and season == 2023 and i < 12 else rnd.randint(5, 20)
                threes = min(shots, rnd.randint(0, 8)) if shots else 0
                rows.append((gid, pid, pid, d, season, "regular-season", i % 2 == 0, 9, True, rnd.random() < 0.6, float(rnd.randint(12, 38)),
                             rnd.randint(2, 35), rnd.randint(0, 12), rnd.randint(0, 10), min(threes, 6), shots, threes))
        rows.append((f"x{season}", 1, 1, start + timedelta(days=100), season, "playoffs", True, 9, True, True, 40.0, 99, 20, 20, 9, 30, 15))
        rows.append((f"y{season}", 2, 2, start + timedelta(days=3), season, "regular-season", True, 9, False, False, 0.0, 0, 0, 0, 0, 0, 0))
        rows.append((f"z{season}", 3, 3, start + timedelta(days=5), season, "regular-season", True, 9, True, False, 0.0, 0, 0, 0, 0, 0, 0))
    return rows


def silver(spark, data):
    return spark.createDataFrame(data, SCHEMA)


def run(spark, data):
    g = pytest.importorskip("gold_player_game_priors")
    return g.transform(silver(spark, data))


def expected(data):
    """The same numbers by hand, in plain Python: filter first, then the 10 appearances before each one."""
    keep = sorted([r for r in data if r[5] == "regular-season" and r[8] and r[10] > 0], key=lambda r: (r[1], r[3], r[0]))
    out = {}
    for pid in (1, 2, 3):
        mine = [r for r in keep if r[1] == pid]
        for i, r in enumerate(mine):
            w = mine[max(0, i - 10):i]
            e = {"prior_games": len(w), "earlier": sum(1 for x in w if x[4] < r[4])}
            if len(w) == 10:
                fga, m = sum(x[15] for x in w), sum(x[10] for x in w)
                e.update(starts=sum(1 for x in w if x[9]), min=m / 10, fga36=36 * fga / m, three=(sum(x[16] for x in w) / fga if fga else None),
                         pts=sum(x[11] for x in w) / 10, fga=fga / 10)
            out[(pid, r[0])] = e
    return out


def rows(df):
    return {(r["person_id"], r["game_id"]): r.asDict() for r in df.collect()}


def test_priors_match_a_hand_computation_and_only_regular_season_played_games_count(spark):
    data = make_data()
    got, want = rows(run(spark, data)), expected(data)
    assert set(got) == set(want)  # no playoff, did-not-play or 0-minute rows
    assert len(got) == 3 * len(SEASONS) * PER_SEASON
    for k, e in want.items():
        g = got[k]
        assert g["prior_games"] == e["prior_games"] and g["prior_games_earlier_season"] == e["earlier"], k
        if e["prior_games"] < 10:
            assert all(g[c] is None for c in ("prior_starts", "prior_minutes_avg", "prior_fga36", "prior_three_share", "prior_avg_pts", "prior_avg_fga")), k
            continue
        assert g["prior_starts"] == e["starts"]
        assert g["prior_minutes_avg"] == pytest.approx(e["min"]) and g["prior_fga36"] == pytest.approx(e["fga36"])
        assert g["prior_avg_pts"] == pytest.approx(e["pts"]) and g["prior_avg_fga"] == pytest.approx(e["fga"])
        if e["three"] is None:
            assert g["prior_three_share"] is None
        else:
            assert g["prior_three_share"] == pytest.approx(e["three"])


def test_a_window_can_reach_into_the_last_season_and_says_how_much(spark):
    got = rows(run(spark, make_data()))
    first_of_2024 = got[(1, "g2024000")]
    assert first_of_2024["prior_games"] == 10 and first_of_2024["prior_games_earlier_season"] == 10
    assert got[(1, "g2024009")]["prior_games_earlier_season"] == 1  # 9 earlier games this season, so one of the 10 is from last season
    assert got[(1, "g2024010")]["prior_games_earlier_season"] == 0


def test_no_shots_in_the_window_leaves_the_share_empty_not_zero(spark):
    got = rows(run(spark, make_data()))
    g = got[(3, "g2023010")]  # his ten earlier games (0 to 9) took no shots
    assert g["prior_games"] == 10 and g["prior_fga36"] == 0.0 and g["prior_three_share"] is None


CUT = date(2023, 10, 20) + timedelta(days=2 * 12)  # game index 12 of the 2023 season: every player has 10 earlier games by then


def scramble_effect(spark, g):
    """Priors on the games from CUT on that move when the CUT game itself (and everything after) is rewritten."""
    data = make_data()
    scrambled = [r if r[3] < CUT else r[:9] + (not r[9], r[10] + 3, r[11] + 17, r[12] + 2, r[13], r[14], r[15] + 5, r[16]) for r in data]
    a, b = rows(g.transform(silver(spark, data))), rows(g.transform(silver(spark, scrambled)))
    return [k for k, v in a.items() if v["game_date"] == CUT and v["prior_games"] is not None
            and any(v[c] != b[k][c] for c in ("prior_avg_pts", "prior_minutes_avg", "prior_fga36", "prior_starts", "prior_avg_reb"))]


def test_no_prior_value_changes_when_the_game_and_everything_after_it_is_scrambled(spark):
    g = pytest.importorskip("gold_player_game_priors")
    assert scramble_effect(spark, g) == []
    # earlier games are not touched either, and the games after the cut do see the cut game (so the check is not vacuous)
    data = make_data()
    scrambled = [r if r[3] < CUT else r[:11] + (r[11] + 50,) + r[12:] for r in data]
    a, b = rows(g.transform(silver(spark, data))), rows(g.transform(silver(spark, scrambled)))
    assert all(a[k]["prior_avg_pts"] == b[k]["prior_avg_pts"] for k, v in a.items() if v["game_date"] <= CUT)
    assert any(a[k]["prior_avg_pts"] != b[k]["prior_avg_pts"] for k, v in a.items() if v["game_date"] > CUT and v["prior_games"] == 10)


def test_the_leakage_test_catches_a_planted_leak(spark, monkeypatch):
    g = pytest.importorskip("gold_player_game_priors")
    monkeypatch.setattr(g, "WINDOW_END", 0)  # the planted leak: the game's own result enters its own window
    assert scramble_effect(spark, g), "the planted leak was not noticed"


def test_it_agrees_with_the_tested_prototype(spark):
    """The prototype (scripts/analysis/similar_players_core.py, tested apart) and this table build the same priors."""
    pd = pytest.importorskip("pandas")
    core = pytest.importorskip("similar_players_core")
    data = make_data()
    got = rows(run(spark, data))
    games = pd.DataFrame([dict(game_id=r[0], person_id=r[1], game_date=pd.Timestamp(r[3]), season=r[4], team_id=r[2], opp_id=r[7], is_home=r[6], started=r[9],
                               minutes=r[10], pts=r[11], fg3m=r[14], fga=r[15], fg3a=r[16], reb=r[12], ast=r[13], position="G")
                          for r in data if r[5] == "regular-season" and r[8] and r[10] > 0])
    p = core.add_priors(games)
    checked = 0
    for r in p[p.usable].itertuples():
        g = got[(r.person_id, r.game_id)]
        assert g["prior_avg_pts"] == pytest.approx(r.avg_pts) and g["prior_starts"] == r.prior_starts and g["prior_fga36"] == pytest.approx(r.prior_fga36)
        assert (g["prior_three_share"] is None) == (r.prior_three_share != r.prior_three_share)
        checked += 1
    assert checked > 20


# ---- the gates (sql/gold/player_game_priors_gates.sql): clean on a good table, and each fires on its own corruption ----

def gate_results(spark, table_df, data):
    from silver_build import gates_sql
    text = (Path(__file__).resolve().parent.parent / "sql" / "gold" / "player_game_priors_gates.sql").read_text().replace("workspace.nba_v2_silver.player_game", "silver_v")
    silver(spark, data).createOrReplaceTempView("silver_v")
    table_df.createOrReplaceTempView("priors_v")
    return {r[0]: int(r[1]) for r in spark.sql(gates_sql(text, "priors_v")).collect()}


def test_gates_pass_on_a_clean_table(spark):
    data = make_data()
    res = gate_results(spark, run(spark, data), data)
    assert len(res) == 12 and all(v == 0 for v in res.values()), res


def _f():
    from pyspark.sql import functions as F
    return F


@pytest.mark.parametrize("gate, corrupt", [
    ("key_not_unique", lambda df: df.union(df.limit(1))),
    ("key_has_null", lambda df: df.withColumn("game_id", _f().when(_f().col("game_id") == "g2023003", _f().lit(None)).otherwise(_f().col("game_id")))),
    ("row_count_differs_from_silver", lambda df: df.limit(df.count() - 1)),
    ("rows_missing_or_extra", lambda df: df.filter(_f().col("game_id") != "g2024007")),
    ("actual_result_differs_from_silver", lambda df: df.withColumn("pts", _f().col("pts") + 1)),
    ("prior_games_wrong", lambda df: df.withColumn("prior_games", _f().col("prior_games") + 1)),
    ("earlier_season_count_wrong", lambda df: df.withColumn("prior_games_earlier_season", _f().col("prior_games_earlier_season") + 1)),
    ("prior_values_missing_or_extra", lambda df: df.withColumn("prior_avg_pts", _f().when(_f().col("prior_games") == 10, _f().lit(None).cast("double")).otherwise(_f().col("prior_avg_pts")))),
    ("prior_averages_differ_from_recompute", lambda df: df.withColumn("prior_avg_reb", _f().col("prior_avg_reb") + 0.5)),
    ("prior_profile_differs_from_recompute", lambda df: df.withColumn("prior_starts", _f().col("prior_starts") + 1)),
    ("prior_value_out_of_range", lambda df: df.withColumn("prior_three_share", _f().when(_f().col("prior_three_share").isNotNull(), _f().lit(2.0)))),
    ("required_value_missing", lambda df: df.withColumn("pts", _f().lit(None).cast("long"))),
])
def test_each_player_game_priors_gate_fires_on_its_own_corruption(spark, gate, corrupt):
    data = make_data()
    res = gate_results(spark, corrupt(run(spark, data)), data)
    assert res[gate] > 0, (gate, res)


def test_the_warnings_query_runs_and_flags_a_long_gap_and_an_empty_share(spark):
    data = make_data()
    # player 1 misses nearly two months inside the 2024 season
    gap = [r if not (r[1] == 1 and r[0] == "g2024008") else r[:3] + (r[3] + timedelta(days=60),) + r[4:] for r in data]
    df = run(spark, gap)
    df.createOrReplaceTempView("w_v")
    text = (Path(__file__).resolve().parent.parent / "sql" / "gold" / "player_game_priors_warnings.sql").read_text().replace("{T}", "w_v")
    names = {r[0] for r in spark.sql(text).collect()}
    assert {"long_gap_since_previous_game", "no_shot_attempts_in_prior_10"} <= names, names
