"""candidate_pairing.py

Stage 3: Construct candidate victim→resale pairs for the same NFT.

Heuristic:
- Group by (contractAddress, tokenId)
- Sort transfers by (blockNumber, eventIndex)
- Pair consecutive transfers (ta1 index, ta2 index)

Output:
- CSV with columns: ta1, ta2 (row indices into the input CSV)

This replaces an O(n^2) scan with an O(n log n) group-based approach.
"""

import argparse
import logging
import pandas as pd

log = logging.getLogger(__name__)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--in-nft", required=True, help="Input ERC-721 transfers CSV (e.g., nft_721.csv)")
    p.add_argument("--out-pairs", default="filter1_output.csv")
    return p.parse_args()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = parse_args()

    df = pd.read_csv(args.in_nft)

    # Ensure stable ordering within token
    df["_row"] = range(len(df))
    df_sorted = df.sort_values(by=["contractAddress", "tokenId", "blockNumber", "eventIndex", "_row"], kind="mergesort")

    pairs = []
    # groupby preserves sort order
    for _, g in df_sorted.groupby(["contractAddress", "tokenId"], sort=False):
        rows = g["_row"].to_list()
        # consecutive transfers
        for i in range(len(rows) - 1):
            pairs.append((rows[i], rows[i + 1]))

    out = pd.DataFrame(pairs, columns=["ta1", "ta2"])
    out.to_csv(args.out_pairs, index=False)
    log.info("Wrote %d candidate pairs to %s", len(out), args.out_pairs)


if __name__ == "__main__":
    main()
