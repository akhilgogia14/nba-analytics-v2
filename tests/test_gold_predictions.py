import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

NOW = datetime(2026, 11, 13, 15, 0, tzinfo=timezone.utc)   # 10:00 AM Eastern on Nov 13
FORM = ("person_id long, game_type string, stat string, player_name string, team_id long, last_game_date date, total_games long, "
        "season_games long, l10_games long, l10_mean double, l10_p10 double, l10_p90 double, season_mean double")
GAMES = "person_id long, game_id string, game_date date, game_type string, played boolean, minutes double"
SLATE = "game_id string, game_date date, game_type string, home_team_id long, away_team_id long, is_final boolean"
TIPS = "game_id string, tip24 string"
EXIST = "person_id long, game_id string, stat string, model_version string, made_at timestamp, pred double, p10 double, p90 double"


def form_rows(pid, team, mins, last=date(2026, 11, 12), total=40, season_games=12, l10_games=10):
    """four stat rows (pts, reb, ast, minutes) for one player; `mins` is his last-10 minutes average."""
    out = []
    stats = {"pts": (20.0, 14.0, 26.0, 18.0), "reb": (6.0, 3.0, 9.0, 5.0), "ast": (4.0, 1.0, 7.0, 3.0), "minutes": (mins, mins - 4, mins + 4, mins)}
    for stat, (m, p10, p90, sm) in stats.items():
        out.append((pid, "regular-season", stat, f"P{pid}", team, last, total, season_games, l10_games, m, p10, p90, sm))
    return out


def slate_rows(upcoming):
    rows = [(f"f{i}", date(2026, 11, 1 + i), "regular-season", 1, 2, True) for i in range(12)]   # 12 finals: the last 10 start Nov 3
    rows += [(gid, d, "regular-season", home, away, False) for gid, d, home, away in upcoming]
    return rows


def run(spark, form, games, slate, tips=(), existing=(), now=NOW):
    g = pytest.importorskip("gold_predictions")
    return [r.asDict() for r in g.transform(
        spark.createDataFrame(form, FORM), spark.createDataFrame(games, GAMES), spark.createDataFrame(slate, SLATE),
        spark.createDataFrame(list(tips), TIPS), spark.createDataFrame(list(existing), EXIST), now).collect()]


def minutes_games(pid, minutes_newest_first):
    return [(pid, f"m{pid}-{i}", date(2026, 11, 12) - timedelta(days=i), "regular-season", True, m) for i, m in enumerate(minutes_newest_first)]


TOMORROW = [("g1", date(2026, 11, 14), 1, 2)]


def test_blend_range_and_columns_for_a_rotation_player(spark):
    out = run(spark, form_rows(7, 1, 30.0), minutes_games(7, [30.0] * 12), slate_rows(TOMORROW))
    by = {r["stat"]: r for r in out}
    assert sorted(by) == ["ast", "minutes", "pts", "reb"]
    assert by["pts"]["pred"] == 19.0                        # 0.5 * 20 + 0.5 * 18
    assert (by["pts"]["p10"], by["pts"]["p90"]) == (14.0, 26.0)
    assert by["pts"]["model_version"] == "baseline-v1" and by["pts"]["made_at"] is not None
    assert (by["pts"]["opponent_team_id"], by["pts"]["is_home"], by["pts"]["game_date"]) == (2, True, date(2026, 11, 14))
    assert by["pts"]["data_through"] == date(2026, 11, 12)
    assert by["minutes"]["pred"] == 30.0                    # all 12 games at 30 minutes


def test_no_season_games_uses_the_last_10_alone(spark):
    f = [r[:7] + (0,) + r[8:12] + (None,) for r in form_rows(7, 1, 30.0)]
    out = run(spark, f, minutes_games(7, [30.0] * 10), slate_rows(TOMORROW))
    assert {r["stat"]: r["pred"] for r in out}["pts"] == 20.0


def test_minutes_smoother_weights_newest_games_most(spark):
    mins = [36.0] + [30.0] * 10 + [24.0]
    out = run(spark, form_rows(7, 1, 30.0), minutes_games(7, mins), slate_rows(TOMORROW))
    expected = sum(m * 0.75 ** k for k, m in enumerate(mins)) / sum(0.75 ** k for k in range(12))   # season_games = 12, so all 12 games
    assert {r["stat"]: r["pred"] for r in out}["minutes"] == pytest.approx(expected, abs=0.001)


def test_minutes_use_the_blend_before_the_fifth_game_of_the_season(spark):
    f = [r[:7] + (4,) + r[8:] for r in form_rows(7, 1, 30.0)]
    out = run(spark, f, minutes_games(7, [40.0] + [30.0] * 11), slate_rows(TOMORROW))
    assert {r["stat"]: r["pred"] for r in out}["minutes"] == 30.0   # 0.5 * 30 + 0.5 * 30; the 40 is ignored


def test_only_the_rotation_with_enough_recent_games_is_predicted(spark):
    form = (form_rows(1, 1, 30.0)                                    # in
            + form_rows(2, 1, 19.9)                                  # under 20 minutes
            + form_rows(3, 1, 30.0, total=9, l10_games=9)            # fewer than 10 games
            + form_rows(4, 1, 30.0, last=date(2026, 11, 2))          # did not play in his team's last 10 games
            + form_rows(5, 2, 25.0))                                 # in, other team
    games = [g for p in (1, 5) for g in minutes_games(p, [30.0] * 12)]
    out = run(spark, form, games, slate_rows(TOMORROW))
    assert sorted({r["person_id"] for r in out}) == [1, 5]
    assert {r["person_id"]: r["is_home"] for r in out} == {1: True, 5: False}


def test_placeholder_and_past_unplayed_games_are_skipped(spark):
    slate = slate_rows(TOMORROW + [("g_tbd", date(2026, 11, 15), 0, 0), ("g_past", date(2026, 11, 12), 1, 2)])
    assert {r["game_id"] for r in run(spark, form_rows(1, 1, 30.0), minutes_games(1, [30.0] * 12), slate)} == {"g1"}


def test_fail_closed_on_tipoff(spark):
    f, g = form_rows(1, 1, 30.0), minutes_games(1, [30.0] * 12)
    today = slate_rows([("today", date(2026, 11, 13), 1, 2)])
    assert run(spark, f, g, today) == []                                                     # today, tip-off unknown: not written
    assert len(run(spark, f, g, today, tips=[("today", "19:30")])) == 4                      # 7:30 PM ET is still ahead of 10 AM
    assert run(spark, f, g, today, tips=[("today", "09:30")]) == []                          # 9:30 AM ET has already passed
    assert len(run(spark, f, g, slate_rows(TOMORROW))) == 4                                  # a later Eastern day needs no tip-off


def test_tipoff_is_converted_to_utc(spark):
    out = run(spark, form_rows(1, 1, 30.0), minutes_games(1, [30.0] * 12), slate_rows([("today", date(2026, 11, 13), 1, 2)]), tips=[("today", "19:30")])
    assert out[0]["tipoff_utc"].astimezone(timezone.utc) == datetime(2026, 11, 14, 0, 30, tzinfo=timezone.utc)   # 7:30 PM EST (UTC-5) is 00:30 UTC the next day


def test_a_new_version_only_when_the_numbers_change(spark):
    f, g, slate = form_rows(1, 1, 30.0), minutes_games(1, [30.0] * 12), slate_rows(TOMORROW)
    first = run(spark, f, g, slate)
    logged = [(r["person_id"], r["game_id"], r["stat"], r["model_version"], datetime(2026, 11, 12, 12, 0), r["pred"], r["p10"], r["p90"]) for r in first]
    assert run(spark, f, g, slate, existing=logged) == []                                    # nothing changed: nothing appended
    moved = [(1, "g1", "pts", "baseline-v1", datetime(2026, 11, 12, 12, 0), 99.0, 14.0, 26.0)] + [x for x in logged if x[2] != "pts"]
    again = run(spark, f, g, slate, existing=moved)
    assert [r["stat"] for r in again] == ["pts"] and again[0]["pred"] == 19.0                # only the stat that moved


def test_tipoff_times_read_am_pm_free_strings_and_keep_the_newest_report(spark):
    g = pytest.importorskip("gold_predictions")
    inj = spark.createDataFrame([
        ("a", "07:30 (ET)", datetime(2026, 11, 12)), ("a", "08:00 (ET)", datetime(2026, 11, 13)),
        ("b", "12:00 (ET)", datetime(2026, 11, 13)), ("c", "garbage", datetime(2026, 11, 13)), ("d", None, datetime(2026, 11, 13)),
        ("e", "00:30 (ET)", datetime(2026, 11, 13))], "game_id string, game_time string, report_datetime timestamp")
    assert {r["game_id"]: r["tip24"] for r in g.tipoff_times(inj).collect()} == {"a": "20:00", "b": "12:00"}


# ---- the gates (sql/gold/predictions_gates.sql), run for real on a clean log and then on corrupted copies ----

def gate_results(spark, pred_df, slate_rows_, psg_rows):
    from silver_build import gates_sql, strip_comments  # noqa: F401
    text = (Path(__file__).resolve().parent.parent / "sql" / "gold" / "predictions_gates.sql").read_text()
    text = text.replace("workspace.nba_v2_gold.game_slate", "slate_v").replace("workspace.nba_v2_gold.player_season_games", "psg_v")
    pred_df.createOrReplaceTempView("pred_v")
    spark.createDataFrame(slate_rows_, SLATE).createOrReplaceTempView("slate_v")
    spark.createDataFrame(psg_rows, "person_id long, game_id string, game_date date, season int, game_type string, played boolean, pts long, reb long, ast long") \
        .createOrReplaceTempView("psg_v")
    return {r[0]: int(r[1]) for r in spark.sql(gates_sql(text, "pred_v")).collect()}


def clean_log(spark):
    form = [r[:12] + ((r[12] if r[2] == "pts" else r[9]),) for r in form_rows(7, 1, 30.0)]       # reb, ast, minutes: season average = last-10 average
    slate = slate_rows(TOMORROW)
    out = run(spark, form, minutes_games(7, [30.0] * 12), slate)
    tomorrow = date(2026, 11, 14)
    pts = {(7, "m7-%d" % i): (20 if i < 10 else 8) for i in range(12)}                         # last 10 average 20, 12-game season average 18
    psg = [(7, f"m7-{i}", date(2026, 11, 12) - timedelta(days=i), 2027, "regular-season", True, pts[(7, f"m7-{i}")], 6, 4) for i in range(12)]
    df = spark.createDataFrame([tuple(r[c] for c in ["person_id", "game_id", "stat", "model_version", "made_at", "game_date", "game_type", "team_id",
                                                      "opponent_team_id", "is_home", "player_name", "pred", "p10", "p90", "tipoff_utc", "l10_minutes", "data_through"])
                                for r in out],
                               "person_id long, game_id string, stat string, model_version string, made_at timestamp, game_date date, game_type string, team_id long, "
                               "opponent_team_id long, is_home boolean, player_name string, pred double, p10 double, p90 double, tipoff_utc timestamp, l10_minutes double, data_through date")
    return df, slate, psg, tomorrow


def test_gates_pass_on_a_clean_log(spark):
    df, slate, psg, _ = clean_log(spark)
    res = gate_results(spark, df, slate, psg)
    assert len(res) == 10 and all(v == 0 for v in res.values()), res


@pytest.mark.parametrize("gate, corrupt", [
    ("key_not_unique", lambda df: df.union(df.limit(1))),
    ("key_has_null", lambda df: df.withColumn("model_version", __import__("pyspark.sql.functions", fromlist=["x"]).lit(None).cast("string"))),
    ("stat_or_game_type_wrong", lambda df: df.withColumn("stat", __import__("pyspark.sql.functions", fromlist=["x"]).lit("stl"))),
    ("prediction_or_range_invalid", lambda df: df.withColumn("p10", df.p90 + 1)),
    ("fields_missing_or_not_rotation", lambda df: df.withColumn("l10_minutes", __import__("pyspark.sql.functions", fromlist=["x"]).lit(12.0))),
    ("made_at_not_before_tipoff", lambda df: df.withColumn("tipoff_utc", df.made_at)),
    ("no_tipoff_and_not_a_day_ahead", lambda df: df.withColumn("game_date", __import__("pyspark.sql.functions", fromlist=["x"]).lit(date(2026, 11, 13)))),
    ("data_through_not_before_game_date", lambda df: df.withColumn("data_through", df.game_date)),
    ("latest_batch_game_not_on_slate", lambda df: df.withColumn("opponent_team_id", __import__("pyspark.sql.functions", fromlist=["x"]).lit(99))),
    ("latest_batch_blend_differs_from_recompute", lambda df: df.withColumn("pred", df.pred + 1)),
])
def test_each_gate_fires_on_its_own_corruption(spark, gate, corrupt):
    df, slate, psg, _ = clean_log(spark)
    res = gate_results(spark, corrupt(df), slate, psg)
    assert res[gate] > 0, (gate, res)


def test_only_games_within_the_horizon_are_predicted(spark):
    slate = slate_rows([("near", date(2026, 11, 15), 1, 2), ("edge", date(2026, 11, 15), 2, 1), ("far", date(2026, 11, 16), 1, 2)])
    out = run(spark, form_rows(1, 1, 30.0), minutes_games(1, [30.0] * 12), slate)
    assert {r["game_id"] for r in out} == {"near", "edge"}   # Nov 13 is today: the 15th is 2 days out, the 16th is 3
