"""Models for the harness (step 6 of docs/ml-roadmap.md). Each has name, needs_fit, seed, fit(train), predict(rows) as ml_harness expects.

RidgeMiss ("ridge-miss"): for each stat it predicts the baseline's miss (actual minus baseline) from the context features, then adds that to the baseline.
Ridge is ordinary linear regression with a penalty on large coefficients; inputs are put on one scale first. Gaps (a player's first game of a season has no
rest days) are filled with the training median, and a "was missing" flag is added. The range is the baseline's own 10th to 90th range moved by the same
predicted miss, so its width is unchanged; a proper range is the quantile model's job (the next model).
"""
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

STATS = ("pts", "reb", "ast", "minutes")
CONTEXT = ["is_home", "days_rest", "is_b2b", "games_in_4", "games_in_6", "is_3_in_4", "is_4_in_6", "opp_days_rest", "rest_edge",
           "opp_allowed_l10", "opp_margin_l10", "opp_allowed_season", "opp_margin_season", "minutes_trend", "start_share_l10", "season_games"]
BASELINES = [f"baseline_{s}" for s in STATS]    # the miss grows with the size of the forecast, so the model sees it
FEATURES = CONTEXT + BASELINES
ALPHAS = (1.0, 10.0, 100.0, 1000.0)             # penalty strengths tried; chosen on the tuning folds only


def design(rows: pd.DataFrame) -> pd.DataFrame:
    return rows[FEATURES].apply(pd.to_numeric, errors="coerce").astype(float)


class RidgeMiss:
    needs_fit = True

    def __init__(self, alpha: float = 10.0, seed: int = 0):
        self.alpha, self.seed = alpha, seed
        self.name = f"ridge-miss-a{alpha:g}"
        self.models: dict[str, object] = {}

    def fit(self, train: pd.DataFrame) -> None:
        X = design(train)
        for s in STATS:
            y = train[f"label_{s}"].astype(float) - train[f"baseline_{s}"].astype(float)
            m = make_pipeline(SimpleImputer(strategy="median", add_indicator=True), StandardScaler(), Ridge(alpha=self.alpha))
            self.models[s] = m.fit(X, y)

    def predict(self, rows: pd.DataFrame) -> pd.DataFrame:
        X = design(rows)
        out = pd.DataFrame(index=rows.index)
        for s in STATS:
            miss = self.models[s].predict(X)
            out[f"pred_{s}"] = rows[f"baseline_{s}"].astype(float).to_numpy() + miss
            out[f"lo_{s}"] = rows[f"{s}_l10_p10"].astype(float).to_numpy() + miss
            out[f"hi_{s}"] = rows[f"{s}_l10_p90"].astype(float).to_numpy() + miss
        return out


# ---- model 2: quantile range

from sklearn.ensemble import HistGradientBoostingRegressor  # noqa: E402

LEVELS = (0.1, 0.9)
# (max_depth, learning_rate, max_iter): small grid, chosen on the tuning folds only
QUANTILE_SETTINGS = ((3, 0.05, 150), (4, 0.05, 250), (6, 0.03, 250))


def quantile_design(rows: pd.DataFrame, stat: str) -> pd.DataFrame:
    own = [f"{stat}_{k}" for k in ("l5_mean", "l10_mean", "l10_std", "l10_p10", "l10_p90", "ew10", "season_mean")] + [f"baseline_{stat}"]
    cols = list(dict.fromkeys(own + ["minutes_l10_mean", "is_rotation"] + CONTEXT))     # minutes_l10_mean is already in the minutes stat's own list
    return rows[cols].apply(pd.to_numeric, errors="coerce").astype(float)


class QuantileRange:
    """quantile-range: the 10th and 90th values of the game's result, learned directly (gradient boosting with the quantile loss: it is penalized
    for being above the result 10% of the time, and 90% for the low end), one model per stat and end. The point forecast stays the baseline's, so this
    model is judged on the range (coverage near 80%, narrow) and not on the average miss."""
    needs_fit = True

    def __init__(self, depth: int = 3, lr: float = 0.05, iters: int = 150, seed: int = 0):
        self.depth, self.lr, self.iters, self.seed = depth, lr, iters, seed
        self.name = f"quantile-range-d{depth}-i{iters}"
        self.models: dict[tuple[str, float], object] = {}

    def fit(self, train: pd.DataFrame) -> None:
        for s in STATS:
            X, y = quantile_design(train, s), train[f"label_{s}"].astype(float)
            for q in LEVELS:
                self.models[(s, q)] = HistGradientBoostingRegressor(loss="quantile", quantile=q, max_depth=self.depth, learning_rate=self.lr, max_iter=self.iters,
                                                                    min_samples_leaf=100, random_state=self.seed).fit(X, y)

    def predict(self, rows: pd.DataFrame) -> pd.DataFrame:
        out = pd.DataFrame(index=rows.index)
        for s in STATS:
            X = quantile_design(rows, s)
            a, b = (self.models[(s, q)].predict(X) for q in LEVELS)
            out[f"pred_{s}"] = rows[f"baseline_{s}"].astype(float).to_numpy()
            out[f"lo_{s}"], out[f"hi_{s}"] = np.minimum(a, b), np.maximum(a, b)     # the two ends may cross on rare rows; keep low below high
        return out
