"""filter_erc721.py

Stage 2 (optional): Validate/filter ERC-721 transfers.

Input: CSV produced by `collect_nft_transfers.py` (may include ERC-1155)
Output: ERC-721-only CSV

Why this exists:
- When collecting mixed events, we may want a strict ERC-721 dataset
  by re-checking the receipt log at the recorded event index.
"""

import argparse
import csv
import logging
import time
from typing import Dict, Any, List, Optional

import pandas as pd
from web3 import Web3
from tqdm import tqdm

from _utils import make_web3, with_retries

log = logging.getLogger(__name__)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--in-nft", required=True, help="Input nft_transfers.csv")
    p.add_argument("--out-nft", default="nft_721.csv", help="Output ERC-721 CSV")
    p.add_argument("--batch-size", type=int, default=10000)
    p.add_argument("--node-url", type=str, default=None, help="Overrides ETH_NODE_URL")
    return p.parse_args()


def is_erc721_transfer_at_index(receipt: Dict[str, Any], event_index: int, transfer_sig: str) -> bool:
    logs = receipt.get("logs", [])
    if event_index < 0 or event_index >= len(logs):
        return False
    log_entry = logs[event_index]
    topics = log_entry.get("topics") or []
    if not topics:
        return False
    topic0 = topics[0].hex() if not isinstance(topics[0], str) else topics[0]
    return topic0.lower() == transfer_sig.lower() and len(topics) >= 4


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = parse_args()

    w3 = make_web3(args.node_url)
    transfer_sig = w3.keccak(text="Transfer(address,address,uint256)").hex()

    df = pd.read_csv(args.in_nft)
    fields = ["blockNumber","txHash","eventIndex","contractAddress","from","to","tokenId"]

    buffer: List[Dict[str, Any]] = []

    with open(args.out_nft, "w", newline="", encoding="utf-8") as out_f:
        writer = csv.DictWriter(out_f, fieldnames=fields)
        writer.writeheader()

        start = time.time()
        for i in tqdm(range(len(df)), desc="erc721-filter"):
            row = df.iloc[i]
            txh = row["txHash"]
            receipt = with_retries(lambda: w3.eth.get_transaction_receipt(txh))
            if is_erc721_transfer_at_index(receipt, int(row["eventIndex"]), transfer_sig):
                buffer.append({
                    "blockNumber": int(row["blockNumber"]),
                    "txHash": txh,
                    "eventIndex": int(row["eventIndex"]),
                    "contractAddress": row["contractAddress"],
                    "from": row["from"],
                    "to": row["to"],
                    "tokenId": row["tokenId"],
                })

            if len(buffer) >= args.batch_size:
                writer.writerows(buffer)
                buffer.clear()

        if buffer:
            writer.writerows(buffer)

    log.info("Done. Kept %s rows (elapsed %.2f min)", sum(1 for _ in open(args.out_nft, encoding="utf-8")) - 1, (time.time() - start) / 60)


if __name__ == "__main__":
    main()
