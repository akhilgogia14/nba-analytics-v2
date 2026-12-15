"""The time-based folds for model tuning and the final test (step 4 of docs/ml-roadmap.md; the rules are docs/ml-contract.md section 3).

Each season is cut into two BLOCKS: H1 = October to December, H2 = January onward. A block has a number: 2022-23 H1 is 0, 2022-23 H2 is 1,
2023-24 H1 is 2, and so on (season 2023 means 2022-23). Every fold trains on all the blocks before its test block (an "expanding window"), so
time only moves forward and no game is ever used to predict something earlier. Nothing here shuffles anything.

  Tuning (choose models and settings): seasons up to and including 2024-25 (season <= TUNING_LAST_SEASON, blocks 0 to 5).
      Fold 1 trains on block 0 and tests on block 1; fold 2 trains on 0-1 and tests on 2; ... fold 5 trains on 0-4 and tests on 5.
  Final test (scored only at the validation gate): 2025-26 on (blocks 6 and up). A model is trained ONCE on blocks 0-5 and scored on every
      block from 6 on; it is not retrained inside the final test window.

BLOCK_SQL is the one definition of the block number, used by the freeze (SQL) and by block_index() here (Python); a test checks that
the two agree on every day of five years. The module is plain Python plus SQL text: it needs no Spark to import.
"""
import json
from dataclasses import dataclass
from datetime import date

FIRST_SEASON = 2023          # 2022-23, the first season in ml_features
TUNING_LAST_SEASON = 2025    # 2024-25: the last season the tuning folds may use
FIRST_FINAL_BLOCK = (TUNING_LAST_SEASON + 1 - FIRST_SEASON) * 2   # 6: 2025-26 H1

# The block number from a row's season (the year the season ends) and game_date. October to December is H1, everything else H2.
BLOCK_SQL = f"(season - {FIRST_SEASON}) * 2 + CASE WHEN month(game_date) >= 10 THEN 0 ELSE 1 END"


# The readable name, like "2023-24 H2", from the same columns (the season label is season-1 "-" the last two digits of season).
LABEL_SQL = ("concat(CAST(season - 1 AS STRING), '-', lpad(CAST(season % 100 AS STRING), 2, '0'), ' ', "
             "CASE WHEN month(game_date) >= 10 THEN 'H1' ELSE 'H2' END)")


def block_index(season: int, game_date: date) -> int:
    return (season - FIRST_SEASON) * 2 + (0 if game_date.month >= 10 else 1)


def block_label(index: int) -> str:
    season = FIRST_SEASON + index // 2
    return f"{season - 1}-{str(season)[2:]} {'H1' if index % 2 == 0 else 'H2'}"


def split_of(index: int) -> str:
    return "tune" if index < FIRST_FINAL_BLOCK else "final_test"


@dataclass(frozen=True)
class Fold:
    name: str
    train_to: int            # trains on every block from 0 to this one
    test_from: int
    test_to: int | None      # None = every block from test_from on (the final test grows as games are played)

    def trains_on(self, block: int) -> bool:
        return 0 <= block <= self.train_to

    def tests_on(self, block: int) -> bool:
        return block >= self.test_from and (self.test_to is None or block <= self.test_to)


TUNING_FOLDS = [Fold(f"fold{k}", train_to=k - 1, test_from=k, test_to=k) for k in range(1, FIRST_FINAL_BLOCK)]
FINAL_TEST = Fold("final_test", train_to=FIRST_FINAL_BLOCK - 1, test_from=FIRST_FINAL_BLOCK, test_to=None)
ALL_FOLDS = TUNING_FOLDS + [FINAL_TEST]


def folds_json() -> str:
    """The fold definitions as stored in the dataset manifest."""
    return json.dumps([{"name": f.name, "train_blocks": f"0-{f.train_to}", "test_blocks": f"{f.test_from}-{'' if f.test_to is None else f.test_to}"} for f in ALL_FOLDS])


def rows_for(fold: Fold, rows):
    """Splits an iterable of dicts that have a 'block' into (train, test) for one fold."""
    train, test = [], []
    for r in rows:
        if fold.trains_on(r["block"]):
            train.append(r)
        elif fold.tests_on(r["block"]):
            test.append(r)
    return train, test
