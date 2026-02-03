"""deduplicate_results.py

Stage 5: Deduplicate detection results by (ta1, ta2, tv).
"""

import argparse
import logging
import pandas as pd

log = logging.getLogger(__name__)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--in", dest="inp", required=True)
    p.add_argument("--out", required=True)
    return p.parse_args()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = parse_args()

    df = pd.read_csv(args.inp)
    before = len(df)
    df2 = df.drop_duplicates(["ta1", "ta2", "tv"])
    df2.to_csv(args.out, index=False)
    log.info("Dedup: %d -> %d (saved %d)", before, len(df2), before - len(df2))


if __name__ == "__main__":
    main()
