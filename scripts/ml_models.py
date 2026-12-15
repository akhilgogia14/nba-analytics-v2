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
