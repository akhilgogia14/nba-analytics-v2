"""Metrics for the model harness (step 5 of docs/ml-roadmap.md): pure pandas/numpy, no Spark and no network, so they are unit-tested on small examples.

A prediction frame has one row per test row (same index as the feature rows) with pred_<stat>, and optionally lo_<stat> and hi_<stat> (the 10th to
90th range), for stat in pts, reb, ast, minutes. scored() puts it next to the actual result. Everything is reported per stat and per group:
all players, the rotation (the contract's primary group), each minutes band (by last-10 minutes average) and each season.

MAE = average miss = mean of |actual - prediction|. The paired comparison of a candidate with the baseline is on the same rows: the mean of the
per-row difference in miss, with a 95% interval (normal approximation of the mean difference). It treats rows as independent, which they are
not quite (players in one game share a script); docs/ml-contract.md section 4 asks for exactly this interval and the model card will say so.
"""
import numpy as np
import pandas as pd

STATS = ("pts", "reb", "ast", "minutes")
BANDS = [("under 10", 0.0, 10.0), ("10 to 20", 10.0, 20.0), ("20 to 30", 20.0, 30.0), ("30 and up", 30.0, np.inf)]
Z95 = 1.959963984540054
ID_COLS = ["person_id", "game_id", "game_date", "season_label", "block", "is_rotation", "minutes_l10_mean"]


def band_of(minutes_l10_mean: pd.Series) -> pd.Series:
    edges = [b[1] for b in BANDS] + [np.inf]
    return pd.cut(minutes_l10_mean, bins=edges, labels=[b[0] for b in BANDS], right=False).astype("object")


def scored(rows: pd.DataFrame, preds: pd.DataFrame) -> pd.DataFrame:
    """Test rows joined with predictions on the index. Columns: ids, band, and per stat actual_, pred_, err_ (absolute miss) and, if given, lo_, hi_."""
    if not rows.index.equals(preds.index):
        raise ValueError("predictions must have exactly the test rows' index, in the same order")
    out = rows[ID_COLS].copy()
    out["band"] = band_of(rows["minutes_l10_mean"])
    for s in STATS:
        out[f"actual_{s}"] = rows[f"label_{s}"].astype(float)
        out[f"pred_{s}"] = preds[f"pred_{s}"].astype(float)
        out[f"err_{s}"] = (out[f"actual_{s}"] - out[f"pred_{s}"]).abs()
        for k in ("lo", "hi"):
            if f"{k}_{s}" in preds:
                out[f"{k}_{s}"] = preds[f"{k}_{s}"].astype(float)
    if out[[f"pred_{s}" for s in STATS]].isna().any().any():
        raise ValueError("a prediction is missing (NaN): a model must predict every test row")
    return out


def group_masks(sc: pd.DataFrame) -> dict[str, pd.Series]:
    masks = {"all": pd.Series(True, index=sc.index), "rotation": sc["is_rotation"].astype(bool)}
    for name, _, _ in BANDS:
        masks[f"band: {name}"] = sc["band"] == name
    for label in sorted(sc["season_label"].unique()):
        masks[f"season: {label}"] = sc["season_label"] == label
    return masks


def pinball(actual: pd.Series, lo: pd.Series, hi: pd.Series) -> float:
    """Pinball loss of the 10th and 90th values added together (lower is better). The low end is penalized 0.1 per unit when the result is above it and
    0.9 when below; the high end the other way round. A range that is too narrow or too wide, or sits in the wrong place, scores worse."""
    def one(q, pred):
        d = actual - pred
        return np.maximum(q * d, (q - 1) * d)
    return float((one(0.1, lo) + one(0.9, hi)).mean())


def mae_table(sc: pd.DataFrame) -> pd.DataFrame:
    """One row per group and stat: n, mae, bias (mean prediction minus actual), and for stats with a range: coverage (share of results inside it) and mean width."""
    rows = []
    for group, mask in group_masks(sc).items():
        part = sc[mask]
        for s in STATS:
            row = {"group": group, "stat": s, "n": int(len(part)), "mae": float(part[f"err_{s}"].mean()) if len(part) else np.nan,
                   "bias": float((part[f"pred_{s}"] - part[f"actual_{s}"]).mean()) if len(part) else np.nan}
            if f"lo_{s}" in part and len(part):
                inside = (part[f"actual_{s}"] >= part[f"lo_{s}"]) & (part[f"actual_{s}"] <= part[f"hi_{s}"])
                row["coverage"] = float(inside.mean())
                row["width"] = float((part[f"hi_{s}"] - part[f"lo_{s}"]).mean())
                row["pinball"] = pinball(part[f"actual_{s}"], part[f"lo_{s}"], part[f"hi_{s}"])
            rows.append(row)
    return pd.DataFrame(rows)


def paired(base: pd.DataFrame, cand: pd.DataFrame, stat: str, mask: pd.Series | None = None) -> dict:
    """Candidate vs baseline on the same rows. diff = mean(cand miss - base miss), negative is better; improvement = how much lower the candidate's MAE is, as a share of the baseline's."""
    if not (base[["person_id", "game_id"]].equals(cand[["person_id", "game_id"]])):
        raise ValueError("candidate and baseline must be scored on the same rows in the same order")
    m = mask if mask is not None else pd.Series(True, index=base.index)
    d = (cand.loc[m, f"err_{stat}"] - base.loc[m, f"err_{stat}"]).to_numpy()
    n = len(d)
    if n < 2:
        return {"n": n, "mae_base": np.nan, "mae_cand": np.nan, "improvement": np.nan, "diff": np.nan, "ci_lo": np.nan, "ci_hi": np.nan}
    mean = float(d.mean())
    se = float(d.std(ddof=1) / np.sqrt(n))
    mb, mc = float(base.loc[m, f"err_{stat}"].mean()), float(cand.loc[m, f"err_{stat}"].mean())
    return {"n": n, "mae_base": mb, "mae_cand": mc, "improvement": (mb - mc) / mb if mb else np.nan,
            "diff": mean, "ci_lo": mean - Z95 * se, "ci_hi": mean + Z95 * se}
