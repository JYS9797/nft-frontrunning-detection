"""failed_tx_filter.py

Stage 4: Identify **Tv** (the victim's reverted purchase) between a candidate attacker
purchase (**Ta**) and a subsequent resale (**Trs**), to strengthen evidence of NFT
frontrunning behavior.

Scope (conservative by design):
- **OpenSea Seaport list-and-buy only**: we only consider transactions whose `tx.to`
  matches a Seaport contract address listed in `configs/seaport_addresses.json`.
- We search a bounded block window between `Ta.blockNumber` and `Trs.blockNumber`.

Heuristic checks for a candidate Tv:
1) `tx.to` is a Seaport address (OpenSea target)
2) `tx.from != Ta.from` (attacker and victim have different senders)
3) tx calldata contains `(tokenAddress, tokenId)` for the same NFT as Ta/Trs
   (lightweight substring pre-filter; ABI decoding can be added for higher precision)
4) `receipt.status == 0` (reverted)

Output CSV:
- `ta1` (row index), `ta2` (row index), `tv` (failed tx hash)

Ethics:
- This module supports **detection/measurement** and does not provide attack tooling.
"""


import argparse
import json
import logging
import time
from typing import List, Dict, Any

import pandas as pd
from web3 import Web3

from _utils import make_web3, with_retries

log = logging.getLogger(__name__)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument("--in-nft", required=True, help="ERC-721 transfers CSV (e.g., nft_721.csv)")
    p.add_argument("--in-pairs", required=True, help="Candidate pairs CSV (ta1, ta2)")
    p.add_argument("--seaport-config", required=True, help="JSON file with seaport_addresses list")
    p.add_argument("--out", default="filter2_output.csv")
    p.add_argument("--max-block-range", type=int, default=3, help="Max blocks to scan between ta1 and ta2")
    p.add_argument("--flush-every", type=int, default=10000, help="Flush output every N matches")
    p.add_argument("--progress-every", type=int, default=1000)
    p.add_argument("--node-url", type=str, default=None, help="Overrides ETH_NODE_URL")
    return p.parse_args()


def load_seaport_addresses(path: str) -> List[str]:
    with open(path, "r", encoding="utf-8") as f:
        j = json.load(f)
    addrs = [a.lower() for a in j.get("seaport_addresses", [])]
    if not addrs:
        raise ValueError("seaport_addresses is empty in config")
    return addrs


def hex_substr_for_token(contract_address: str, token_id: int) -> (str, str):
    # contract without 0x
    ca = contract_address.lower().replace("0x", "")
    # token id as hex without 0x
    tid = hex(int(token_id))[2:].lower()
    return ca, tid


def tx_input_contains(tx_input_hex: str, ca_sub: str, tid_sub: str) -> bool:
    # tx_input_hex is "0x..."
    s = tx_input_hex.lower()
    return ca_sub in s and tid_sub in s


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = parse_args()

    w3 = make_web3(args.node_url)
    seaports = load_seaport_addresses(args.seaport_config)

    nfts = pd.read_csv(args.in_nft)
    pairs = pd.read_csv(args.in_pairs)

    out_rows: List[Dict[str, Any]] = []
    start = time.time()

    def flush(append: bool = True) -> None:
        if not out_rows:
            return
        df = pd.DataFrame(out_rows)
        mode = "a" if append else "w"
        header = not append
        df.to_csv(args.out, mode=mode, header=header, index=False)
        out_rows.clear()

    # write header first
    pd.DataFrame([], columns=["ta1", "ta2", "tv"]).to_csv(args.out, index=False)

    for i in range(len(pairs)):
        if i % args.progress_every == 0 and i > 0:
            elapsed_h = (time.time() - start) / 3600
            eta_h = (len(pairs) - i) * elapsed_h / i if i else 0
            log.info("progress %d/%d | elapsed %.2fh | ETA %.2fh | matches buffered %d",
                     i, len(pairs), elapsed_h, eta_h, len(out_rows))

        ta1_idx = int(pairs.iloc[i, 0])
        ta2_idx = int(pairs.iloc[i, 1])

        ta1 = nfts.iloc[ta1_idx]
        ta2 = nfts.iloc[ta2_idx]

        b1 = int(ta1["blockNumber"])
        b2 = int(ta2["blockNumber"])
        if b2 < b1:
            continue

        blockrange = min(args.max_block_range, b2 - b1 + 1)

        ca_sub, tid_sub = hex_substr_for_token(str(ta1["contractAddress"]), int(ta1["tokenId"]))
        ta1_txhash = str(ta1["txHash"]).lower()

        for j in range(blockrange):
            bn = b1 + j
            block = with_retries(lambda: w3.eth.get_block(bn, full_transactions=True))
            txs = block["transactions"]

            meet_ta1 = False
            for tx in txs:
                tx_hash_hex = tx["hash"].hex().lower()
                if tx_hash_hex == ta1_txhash:
                    meet_ta1 = True
                    continue

                if j == 0 and not meet_ta1:
                    # only consider transactions after ta1 within the same block
                    continue

                to_addr = tx.get("to")
                if to_addr is None:
                    continue
                if to_addr.lower() not in seaports:
                    continue
                if tx["from"].lower() == str(ta1["from"]).lower():
                    continue

                inp = tx["input"].hex() if hasattr(tx["input"], "hex") else tx["input"]
                if not isinstance(inp, str):
                    continue
                if not tx_input_contains(inp, ca_sub, tid_sub):
                    continue

                receipt = with_retries(lambda: w3.eth.get_transaction_receipt(tx["hash"]))
                if receipt.get("status") == 0:
                    out_rows.append({"ta1": ta1_idx, "ta2": ta2_idx, "tv": "0x" + tx["hash"].hex()})
                    if len(out_rows) >= args.flush_every:
                        flush(append=True)

    flush(append=True)
    log.info("Done. Output: %s", args.out)


if __name__ == "__main__":
    main()
