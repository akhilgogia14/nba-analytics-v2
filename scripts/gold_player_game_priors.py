"""Gold player_game_priors, written in PySpark: what each player's previous 10 regular-season appearances say, for every appearance.

One row per PLAYED regular-season appearance (minutes > 0), key (person_id, game_id). It serves the Players page's "similar players against
this defense" section (docs/similar-players-prototype.md; owner decisions 2026-12-17): the app finds a defense's recent opposing
appearances, compares each one's actual result with its own prior-10 average, and matches players by role and profile.

How the windows are built: games are filtered to regular-season, played appearances FIRST, then each window is the 10 appearances
before this one (WINDOW_END = -1, never the row itself; a planted leak in the tests proves a change is noticed). Playoffs, play-in and cup
games never enter a window, and a window may reach back into the previous season (prior_games_earlier_season says how many).
A row with fewer than 10 earlier appearances keeps its actual result but every prior_* value is NULL (prior_games says how many it had).

Columns: the ids and date, the actual result (minutes, pts, fg3m, fga, fg3a, reb, ast, started), prior_games, prior_games_earlier_season,
prior_starts (starts in the prior 10), prior_minutes_avg, prior_fga36 (36 x FGA / minutes over the prior 10, from sums), prior_three_share
(3PA / FGA over the prior 10 from sums, NULL when there were no attempts), and prior_avg_<stat> for pts, fg3m, fga, fg3a, reb, ast.
No position is used (owner decision). Runs only inside Databricks; transform() is pure DataFrame code and is unit-tested locally.
"""
from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from gold_team_form import season_label_col

SOURCE_TABLE = "workspace.nba_v2_silver.player_game"
WINDOW_END = -1      # the row BEFORE this one. Never change this: the leakage test plants a leak by patching it to 0.
PRIOR = 10
AVG_STATS = ["pts", "fg3m", "fga", "fg3a", "reb", "ast"]
ACTUALS = ["started", "minutes", "pts", "fg3m", "fga", "fg3a", "reb", "ast"]
PRIORS = ["prior_starts", "prior_minutes_avg", "prior_fga36", "prior_three_share"] + [f"prior_avg_{s}" for s in AVG_STATS]
OUTPUT_COLUMNS = (["person_id", "game_id", "game_date", "season", "season_label", "team_id", "opponent_team_id", "is_home"] + ACTUALS
                  + ["prior_games", "prior_games_earlier_season"] + PRIORS)


def transform(player_game: DataFrame) -> DataFrame:
    g = (player_game
         .filter((F.col("season_type") == "regular-season") & F.col("played") & (F.col("minutes") > 0)
                 & F.col("person_id").isNotNull() & F.col("game_id").isNotNull() & F.col("opponent_team_id").isNotNull())
         .withColumn("minutes", F.col("minutes").cast("double"))
         .withColumn("started", F.coalesce(F.col("started"), F.lit(False))))
    order = ["game_date", "game_id"]
    w10 = Window.partitionBy("person_id").orderBy(*order).rowsBetween(WINDOW_END - PRIOR + 1, WINDOW_END)  # always 10 rows long
    w_season = Window.partitionBy("person_id", "season").orderBy(*order).rowsBetween(Window.unboundedPreceding, WINDOW_END)
    n = F.count(F.lit(1)).over(w10)
    full = n == PRIOR
    total = lambda c: F.sum(F.col(c)).over(w10)  # noqa: E731
    g = (g.withColumn("prior_games", n.cast("int"))
          .withColumn("_season_n", F.count(F.lit(1)).over(w_season))
          .withColumn("prior_games_earlier_season", (n - F.least(F.col("_season_n"), n)).cast("int"))
          .withColumn("prior_starts", F.when(full, F.sum(F.col("started").cast("int")).over(w10).cast("int")))
          .withColumn("prior_minutes_avg", F.when(full, total("minutes") / PRIOR))
          .withColumn("prior_fga36", F.when(full, F.try_divide(36 * total("fga"), total("minutes"))))
          .withColumn("prior_three_share", F.when(full, F.try_divide(total("fg3a"), total("fga")))))
    for s in AVG_STATS:
        g = g.withColumn(f"prior_avg_{s}", F.when(full, total(s) / PRIOR))
    return (g.withColumn("season_label", season_label_col(F.col("season")))
             .select(*OUTPUT_COLUMNS))


def build(spark):
    return transform(spark.table(SOURCE_TABLE))
