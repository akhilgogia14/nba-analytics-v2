"""Gold ml_features, written in PySpark: the table a model learns from (step 3 of docs/ml-roadmap.md).

One row per PLAYED regular-season player-game from the 2022-23 season on, key (person_id, game_id): the real result (the
label_* columns) next to ONLY what was known before tip-off. A player's first 10 games are skipped (no history yet).

What a feature may use (docs/ml-contract.md section 5): the player's own earlier regular-season games, the team's schedule
(rest, home or away, which are known in advance), and the opponent's earlier games. Never the target game or anything after it.
Every history window therefore ends at WINDOW_END = -1, the row before this one. tests/test_ml_features_leakage.py scrambles
the target game and everything after it and checks that no feature moves, and plants a leak (WINDOW_END = 0) to show it notices.

Features (the owner approved this list 2026-12-12), for each stat in pts, reb, ast, minutes:
  <stat>_l5_mean, <stat>_l10_mean, <stat>_l10_std (sample), <stat>_l10_p10, <stat>_l10_p90 (exact percentiles, linear
  interpolation, as in player_form), <stat>_ew10 (last 10 games, each game further back counts 0.75 of the one after it),
  <stat>_season_mean (this season's earlier games; NULL at his first game of a season), baseline_<stat> (the baseline
  prediction exactly as docs/ml-contract.md defines it: half last-10 plus half season, and for minutes the weighted smoother
  from his 5th game of the season).
  Plus: minutes_trend (l5 minus l10 minutes), start_share_l10, season_games (his earlier games this season), is_rotation
  (last-10 minutes average >= 20), is_home, days_rest, is_b2b, games_in_4, games_in_6, is_3_in_4, is_4_in_6,
  stint_game_number, opp_days_rest, rest_edge (from game_context), opp_allowed_l10 / opp_margin_l10 / opp_allowed_season /
  opp_margin_season (the opponent's points allowed and margin in its earlier games), position (the roster's listed position).
Known imperfection: position is the roster label as written, taken from the newest roster snapshot of the season, so it can
in principle include a mid-season change. Positions rarely change; the model card says so.
Runs only inside Databricks (it needs Spark and the real tables); transform() is pure DataFrame code and is unit-tested locally.
"""
from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

LOG_TABLE = "workspace.nba_v2_gold.player_game_log"
CONTEXT_TABLE = "workspace.nba_v2_gold.game_context"
TEAM_LOG_TABLE = "workspace.nba_v2_gold.team_game_log"
POSITION_TABLE = "workspace.nba_v2_gold.player_season_position"

WINDOW_END = -1          # the row BEFORE this one. Never change this: the leakage test plants a leak by patching it to 0.
HISTORY = 100            # games of history kept per player for the minutes smoother. A traded player can pass 82 in one season (Hield played 84 in 2023-24)
MIN_PRIOR_GAMES = 10
FIRST_SEASON = 2023      # 2022-23; the 2021-22 games are history only
STATS = ["pts", "reb", "ast", "minutes"]
ROTATION_MINUTES = 20.0
BLEND_WEIGHT = 0.5
EW_KEEP = 0.75           # weight of a game relative to the next newer one (decay 0.25)
MINUTES_MIN_SEASON_GAMES = 5

STAT_FEATURES = [f"{s}_{suffix}" for s in STATS for suffix in ("l5_mean", "l10_mean", "l10_std", "l10_p10", "l10_p90", "ew10", "season_mean")]
BASELINES = [f"baseline_{s}" for s in STATS]
CONTEXT_COLS = ["days_rest", "is_b2b", "games_in_4", "games_in_6", "is_3_in_4", "is_4_in_6", "stint_game_number", "opp_days_rest", "rest_edge"]
OPPONENT_COLS = ["opp_allowed_l10", "opp_margin_l10", "opp_allowed_season", "opp_margin_season"]
OTHER_FEATURES = ["minutes_trend", "start_share_l10", "season_games", "is_rotation", "is_home", "position"]
FEATURES = STAT_FEATURES + BASELINES + OTHER_FEATURES + CONTEXT_COLS + OPPONENT_COLS
LABELS = [f"label_{s}" for s in STATS]
IDS = ["person_id", "game_id", "player_name", "team_id", "opponent_team_id", "game_date", "season", "season_label"]
OUTPUT_COLUMNS = IDS + LABELS + FEATURES


def _mean(arr):
    return f"try_divide(aggregate({arr}, CAST(0 AS DOUBLE), (a, x) -> a + x), size({arr}))"


def _pct(sorted_arr, p):
    pos = f"({p} * (size({sorted_arr}) - 1))"
    lo, hi = f"(CAST(floor({pos}) AS INT) + 1)", f"(CAST(ceil({pos}) AS INT) + 1)"
    return f"(element_at({sorted_arr}, {lo}) + ({pos} - floor({pos})) * (element_at({sorted_arr}, {hi}) - element_at({sorted_arr}, {lo})))"


def _ew(arr):
    """Weighted mean of an oldest-to-newest array, the newest game weighing 1 and each older one 0.75 of the next."""
    n = f"size({arr})"
    w = f"pow({EW_KEEP}, {n} - 1 - i)"
    num = f"aggregate(transform({arr}, (x, i) -> x * {w}), CAST(0 AS DOUBLE), (a, v) -> a + v)"
    den = f"aggregate(transform({arr}, (x, i) -> {w}), CAST(0 AS DOUBLE), (a, v) -> a + v)"
    return f"try_divide({num}, {den})"


def player_features(log: DataFrame) -> DataFrame:
    order = ["game_date", "game_id"]
    w_hist = Window.partitionBy("person_id").orderBy(*order).rowsBetween(-HISTORY, WINDOW_END)
    w_career = Window.partitionBy("person_id").orderBy(*order).rowsBetween(Window.unboundedPreceding, WINDOW_END)
    w_season = Window.partitionBy("person_id", "season").orderBy(*order).rowsBetween(Window.unboundedPreceding, WINDOW_END)

    df = log
    for s in STATS:
        df = df.withColumn(f"_h_{s}", F.collect_list(F.col(s).cast("double")).over(w_hist))
        df = df.withColumn(f"{s}_season_mean", F.round(F.avg(F.col(s).cast("double")).over(w_season), 3))
    df = (df.withColumn("_h_started", F.collect_list(F.col("started").cast("double")).over(w_hist))
          .withColumn("_prior_games", F.count(F.lit(1)).over(w_career))
          .withColumn("season_games", F.count(F.lit(1)).over(w_season)))
    df = df.filter(F.col("_prior_games") >= MIN_PRIOR_GAMES)

    for s in STATS:
        h = f"_h_{s}"
        df = (df.withColumn(f"_l10_{s}", F.expr(f"slice({h}, -10, 10)"))
              .withColumn(f"_l5_{s}", F.expr(f"slice({h}, -5, 5)"))
              .withColumn(f"_sorted_{s}", F.expr(f"sort_array(slice({h}, -10, 10))")))
        l10, l5, srt = f"_l10_{s}", f"_l5_{s}", f"_sorted_{s}"
        df = (df.withColumn(f"{s}_l10_mean", F.round(F.expr(_mean(l10)), 3))
              .withColumn(f"{s}_l5_mean", F.round(F.expr(_mean(l5)), 3))
              .withColumn(f"{s}_l10_std", F.round(F.expr(
                  f"sqrt(aggregate({l10}, CAST(0 AS DOUBLE), (a, x) -> a + pow(x - {_mean(l10)}, 2)) / (size({l10}) - 1))"), 3))
              .withColumn(f"{s}_l10_p10", F.round(F.expr(_pct(srt, 0.1)), 3))
              .withColumn(f"{s}_l10_p90", F.round(F.expr(_pct(srt, 0.9)), 3))
              .withColumn(f"{s}_ew10", F.round(F.expr(_ew(l10)), 3)))
        blend = F.when(F.col("season_games") == 0, F.col(f"{s}_l10_mean")).otherwise(
            BLEND_WEIGHT * F.col(f"{s}_l10_mean") + (1 - BLEND_WEIGHT) * F.col(f"{s}_season_mean"))
        if s == "minutes":  # the page's smoother: his last 10 games, or all of this season's if more, newest counting most
            pool = F.expr(f"slice(_h_minutes, -greatest(10, season_games), greatest(10, season_games))")
            df = df.withColumn("_pool_minutes", pool)
            df = df.withColumn("_ew_pool", F.expr(_ew("_pool_minutes")))
            blend = F.when(F.col("season_games") >= MINUTES_MIN_SEASON_GAMES, F.col("_ew_pool")).otherwise(blend)
        df = df.withColumn(f"baseline_{s}", F.round(blend, 3))
    df = (df.withColumn("minutes_trend", F.round(F.col("minutes_l5_mean") - F.col("minutes_l10_mean"), 3))
          .withColumn("start_share_l10", F.round(F.expr("aggregate(slice(_h_started, -10, 10), CAST(0 AS DOUBLE), (a, x) -> a + x) / 10"), 3))
          .withColumn("is_rotation", F.col("minutes_l10_mean") >= ROTATION_MINUTES))
    for s in STATS:
        df = df.withColumn(f"label_{s}", F.col(s).cast("double"))
    return df


def team_allowed(team_log: DataFrame) -> DataFrame:
    """For each team and game: what it had allowed (and its margin) in its EARLIER games, last 10 and this season."""
    order = ["game_date", "game_id"]
    w10 = Window.partitionBy("team_id").orderBy(*order).rowsBetween(-10, WINDOW_END)
    wsea = Window.partitionBy("team_id", "season").orderBy(*order).rowsBetween(Window.unboundedPreceding, WINDOW_END)
    return (team_log.select("team_id", "game_id", "game_date", "season", F.col("opp_pts").cast("double").alias("_allowed"), F.col("margin").cast("double").alias("_margin"))
            .withColumn("_n10", F.count(F.lit(1)).over(w10))
            .withColumn("opp_allowed_l10", F.when(F.col("_n10") >= 10, F.round(F.avg("_allowed").over(w10), 3)))
            .withColumn("opp_margin_l10", F.when(F.col("_n10") >= 10, F.round(F.avg("_margin").over(w10), 3)))
            .withColumn("opp_allowed_season", F.round(F.avg("_allowed").over(wsea), 3))
            .withColumn("opp_margin_season", F.round(F.avg("_margin").over(wsea), 3))
            .select(F.col("team_id").alias("opponent_team_id"), "game_id", *OPPONENT_COLS))


def transform(log: DataFrame, context: DataFrame, team_log: DataFrame, position: DataFrame) -> DataFrame:
    played = (log.filter((F.col("season_type") == "regular-season") & F.col("minutes").isNotNull() & F.col("pts").isNotNull()
                         & F.col("reb").isNotNull() & F.col("ast").isNotNull())
              .withColumn("minutes", F.col("minutes").cast("double")))
    feats = player_features(played).filter(F.col("season") >= FIRST_SEASON)
    ctx = context.select("team_id", "game_id", *CONTEXT_COLS)
    pos = position.select("person_id", "season", F.coalesce(F.col("position"), F.lit("Not listed")).alias("position"))
    out = (feats.join(ctx, ["team_id", "game_id"], "left")
           .join(team_allowed(team_log.filter(F.col("game_type") == "regular-season")), ["opponent_team_id", "game_id"], "left")
           .join(pos, ["person_id", "season"], "left")
           .withColumn("position", F.coalesce(F.col("position"), F.lit("Not listed"))))
    return out.select(*OUTPUT_COLUMNS)


def build(spark):
    return transform(spark.table(LOG_TABLE), spark.table(CONTEXT_TABLE), spark.table(TEAM_LOG_TABLE), spark.table(POSITION_TABLE))
