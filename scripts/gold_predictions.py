"""Gold predictions, written in PySpark: the append-only log of baseline predictions (step 2 of docs/ml-roadmap.md).

One row per player, upcoming game, stat and VERSION. Key (person_id, game_id, stat, model_version, made_at).
A version is a prediction made at one moment (made_at); it is only added when its numbers differ from the latest
version already logged for that player, game and stat, so a quiet day adds nothing. Old rows are never changed
(the table is created append-only, see silver_build.py).

What is predicted (docs/ml-contract.md): one player's points, rebounds, assists and minutes in one upcoming regular-season
game, given that he plays, made before tip-off. The range is the 10th to 90th percentile of his last 10 games.
  * pts, reb, ast: half his last-10 average plus half his season average (his last-10 alone before he has a season game).
  * minutes: from his 5th game of the season, a weighted average of his last 10 games (or all of this season's, if more),
    each game further back counting 0.75 of the one after it; before that, the half-and-half blend. The same rule as the page.
Players: last-10 minutes average 20 or more (the rotation), at least 10 games, and he played in one of his team's last 10 games.

Horizon: games today and on the next 2 Eastern days only.
Tip-off: from the newest injury_report row of the game (game_time like '07:00 (ET)', no AM or PM; read as PM, noon as 12).
FAIL CLOSED: a version is written only if now is before a known tip-off, or, when no tip-off is known, if the game is on a
later Eastern-time day than today. made_at is a fixed literal for the whole run (never current_timestamp()), so the
build's two reads of this table agree.
Runs only inside Databricks (it needs Spark and the real tables); transform() is pure DataFrame code and is unit-tested locally.
"""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

FORM_TABLE = "workspace.nba_v2_gold.player_form"
GAMES_TABLE = "workspace.nba_v2_gold.player_season_games"
SLATE_TABLE = "workspace.nba_v2_gold.game_slate"
INJURY_TABLE = "workspace.nba_v2_bronze.injury_report"
PRED_TABLE = "workspace.nba_v2_gold.predictions"

MODEL_VERSION = "baseline-v1"
STATS = ["pts", "reb", "ast", "minutes"]
ROTATION_MINUTES = 20.0
MIN_GAMES = 10
BLEND_WEIGHT = 0.5          # share of the last-10 average
MINUTES_DECAY = 0.25        # weight (1 - 0.25) per game further back
MINUTES_MIN_SEASON_GAMES = 5
TEAM_RECENT_GAMES = 10
HORIZON_DAYS = 2            # only games today and on the next 2 Eastern days; a prediction months ahead is noise
NY = "America/New_York"
OUTPUT_COLUMNS = ["person_id", "game_id", "stat", "model_version", "made_at", "game_date", "game_type", "team_id",
                  "opponent_team_id", "is_home", "player_name", "pred", "p10", "p90", "tipoff_utc", "l10_minutes", "data_through"]


def tipoff_times(injury: DataFrame) -> DataFrame:
    """game_id, tip24 ('HH:mm', Eastern, 24-hour) from the newest injury_report row that has a readable game_time."""
    t = (injury.filter(F.col("game_id").isNotNull() & F.col("game_time").isNotNull())
         .withColumn("_h", F.regexp_extract("game_time", r"^\s*(\d{1,2}):(\d{2})", 1))
         .withColumn("_m", F.regexp_extract("game_time", r"^\s*(\d{1,2}):(\d{2})", 2))
         .filter(F.col("_h") != "")
         .withColumn("_hi", F.col("_h").cast("int"))
         .filter(F.col("_hi").between(1, 12))
         .withColumn("_h24", F.when(F.col("_hi") == 12, 12).otherwise(F.col("_hi") + 12)))
    newest = Window.partitionBy("game_id").orderBy(F.col("report_datetime").desc())
    return (t.withColumn("_rn", F.row_number().over(newest)).filter("_rn = 1")
            .select("game_id", F.format_string("%02d:%s", F.col("_h24"), F.col("_m")).alias("tip24")))


def transform(form: DataFrame, games: DataFrame, slate: DataFrame, tips: DataFrame, existing: DataFrame, now: datetime) -> DataFrame:
    now_lit = F.lit(now)
    today_et = F.lit(now.astimezone(ZoneInfo(NY)).date())   # the Eastern-time calendar day, whatever the session time zone

    # ---- upcoming regular-season games with both teams known, one row per team (the player's side)
    up = slate.filter((F.col("game_type") == "regular-season") & (~F.col("is_final")) & (F.col("home_team_id") > 0)
                      & (F.col("away_team_id") > 0) & (F.col("game_date") >= today_et)
                      & (F.col("game_date") <= F.date_add(today_et, HORIZON_DAYS)))
    sides = (up.select("game_id", "game_date", "game_type", F.col("home_team_id").alias("team_id"),
                       F.col("away_team_id").alias("opponent_team_id"), F.lit(True).alias("is_home"))
             .unionByName(up.select("game_id", "game_date", "game_type", F.col("away_team_id").alias("team_id"),
                                    F.col("home_team_id").alias("opponent_team_id"), F.lit(False).alias("is_home"))))
    sides = sides.join(tips, "game_id", "left").withColumn(
        "tipoff_utc", F.when(F.col("tip24").isNotNull(), F.to_utc_timestamp(  # read the Eastern wall clock as if it were UTC (the "+0000" makes it session-time-zone proof), then shift to real UTC
            F.to_timestamp(F.concat_ws(" ", F.col("game_date").cast("string"), F.col("tip24"), F.lit("+0000")), "yyyy-MM-dd HH:mm Z"), NY)))
    # fail closed: a known tip-off must still be ahead; an unknown one needs the game on a later Eastern day
    sides = sides.filter(F.when(F.col("tipoff_utc").isNotNull(), now_lit < F.col("tipoff_utc")).otherwise(F.col("game_date") > today_et))

    # ---- players: rotation, enough games, and in one of his team's last 10 games
    final = slate.filter((F.col("game_type") == "regular-season") & F.col("is_final"))
    team_games = (final.select("game_id", "game_date", F.col("home_team_id").alias("team_id"))
                  .unionByName(final.select("game_id", "game_date", F.col("away_team_id").alias("team_id"))))
    newest = Window.partitionBy("team_id").orderBy(F.col("game_date").desc(), F.col("game_id").desc())
    team_cut = (team_games.withColumn("_rn", F.row_number().over(newest)).filter(F.col("_rn") <= TEAM_RECENT_GAMES)
                .groupBy("team_id").agg(F.min("game_date").alias("team_cut_date")))
    data_through = final.agg(F.max("game_date")).collect()[0][0]

    f = form.filter(F.col("game_type") == "regular-season")
    mins = (f.filter(F.col("stat") == "minutes")
            .select("person_id", "player_name", "team_id", "last_game_date", "l10_games", "total_games", "season_games",
                    F.col("l10_mean").alias("l10_minutes")))
    players = (mins.join(team_cut, "team_id")
               .filter((F.col("l10_games") >= MIN_GAMES) & (F.col("total_games") >= MIN_GAMES)
                       & (F.col("l10_minutes") >= ROTATION_MINUTES) & (F.col("last_game_date") >= F.col("team_cut_date"))))

    # ---- the minutes smoother: newest-first weights over his last 10 games, or this season's games if more
    played = games.filter((F.col("game_type") == "regular-season") & F.col("played") & F.col("minutes").isNotNull())
    order = Window.partitionBy("person_id").orderBy(F.col("game_date").desc(), F.col("game_id").desc())
    pool = (played.withColumn("_rn", F.row_number().over(order))
            .join(players.select("person_id", "season_games"), "person_id")
            .filter(F.col("_rn") <= F.greatest(F.lit(MIN_GAMES), F.col("season_games")))
            .withColumn("_w", F.pow(F.lit(1 - MINUTES_DECAY), F.col("_rn") - 1))
            .groupBy("person_id").agg((F.sum(F.col("minutes").cast("double") * F.col("_w")) / F.sum("_w")).alias("minutes_ew")))

    # ---- one row per player, game and stat
    per_stat = (f.filter(F.col("stat").isin(STATS))
                .select("person_id", "stat", "l10_mean", "season_mean", "l10_p10", "l10_p90"))
    rows = (players.select("person_id", "player_name", "team_id", "season_games", "l10_minutes")
            .join(sides, "team_id").join(per_stat, "person_id").join(pool, "person_id", "left"))
    blend = F.when(F.col("season_mean").isNull(), F.col("l10_mean")).otherwise(
        BLEND_WEIGHT * F.col("l10_mean") + (1 - BLEND_WEIGHT) * F.col("season_mean"))
    use_smoother = (F.col("stat") == "minutes") & (F.col("season_games") >= MINUTES_MIN_SEASON_GAMES) & F.col("minutes_ew").isNotNull()
    out = (rows.withColumn("pred", F.round(F.when(use_smoother, F.col("minutes_ew")).otherwise(blend), 3))
           .withColumn("p10", F.col("l10_p10")).withColumn("p90", F.col("l10_p90"))
           .withColumn("model_version", F.lit(MODEL_VERSION)).withColumn("made_at", now_lit)
           .withColumn("data_through", F.lit(data_through))
           .select(*OUTPUT_COLUMNS))

    # ---- only a new version if the numbers differ from the latest logged version
    key = ["person_id", "game_id", "stat", "model_version"]
    last = existing.withColumn("_rn", F.row_number().over(Window.partitionBy(*key).orderBy(F.col("made_at").desc()))).filter("_rn = 1")
    last = last.select(*key, F.col("pred").alias("_pred"), F.col("p10").alias("_p10"), F.col("p90").alias("_p90"), F.lit(True).alias("_had"))
    j = out.join(last, key, "left")
    changed = (F.col("_had").isNull() | ~F.col("pred").eqNullSafe(F.col("_pred")) | ~F.col("p10").eqNullSafe(F.col("_p10")) | ~F.col("p90").eqNullSafe(F.col("_p90")))
    return j.filter(changed).select(*OUTPUT_COLUMNS)


def build(spark, now=None):
    now = now or datetime.now(timezone.utc)
    empty = spark.createDataFrame([], "person_id bigint, game_id string, stat string, model_version string, made_at timestamp, pred double, p10 double, p90 double")
    existing = spark.table(PRED_TABLE) if spark.catalog.tableExists(PRED_TABLE) else empty
    return transform(spark.table(FORM_TABLE), spark.table(GAMES_TABLE), spark.table(SLATE_TABLE),
                     tipoff_times(spark.table(INJURY_TABLE)), existing, now)
