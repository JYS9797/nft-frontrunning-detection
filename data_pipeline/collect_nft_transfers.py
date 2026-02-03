"""collect_nft_transfers.py

Stage 1: Scan Ethereum blocks and extract NFT transfer events into CSVs.

Outputs:
- nft_transfers.csv: transfer events (ERC-721 + ERC-1155)
- nft_transfer_transactions.csv: transactions that produced NFT transfers
"""

import argparse
import csv
import os
import time
import logging
from datetime import datetime
from typing import Dict, List, Any, Optional

import requests
from tqdm import tqdm
from web3 import Web3

from _utils import make_web3, with_retries

log = logging.getLogger(__name__)

TRANSFER_EVENT_SIGNATURE = None
TRANSFER_SINGLE_TOPIC = None
TRANSFER_BATCH_TOPIC = None


def init_topics(w3: Web3) -> None:
    global TRANSFER_EVENT_SIGNATURE, TRANSFER_SINGLE_TOPIC, TRANSFER_BATCH_TOPIC
    TRANSFER_EVENT_SIGNATURE = w3.keccak(text="Transfer(address,address,uint256)").hex()
    TRANSFER_SINGLE_TOPIC = Web3.keccak(text="TransferSingle(address,address,address,uint256,uint256)").hex()
    TRANSFER_BATCH_TOPIC = Web3.keccak(text="TransferBatch(address,address,address,uint256[],uint256[])").hex()


def is_erc1155_transfer(log_entry: Dict[str, Any]) -> bool:
    topics = log_entry.get("topics") or []
    if not topics:
        return False
    first_topic = topics[0].lower() if isinstance(topics[0], str) else topics[0].hex().lower()
    return first_topic in {TRANSFER_SINGLE_TOPIC.lower(), TRANSFER_BATCH_TOPIC.lower()}


def decode_erc1155_transfer(log_entry: Dict[str, Any], w3: Web3, event_index: int) -> Optional[Dict[str, Any]]:
    """Best-effort decoding for ERC-1155 TransferSingle/TransferBatch.

    Note: TransferBatch contains arrays; here we extract the first token id as a conservative signal.
    """
    topics = log_entry.get("topics") or []
    if not topics:
        return None

    topic0 = topics[0].lower() if isinstance(topics[0], str) else topics[0].hex().lower()
    data = log_entry.get("data", "")
    contract_address = log_entry.get("address")

    if topic0 == TRANSFER_SINGLE_TOPIC.lower():
        from_addr = "0x" + (topics[2][-40:] if isinstance(topics[2], str) else topics[2].hex()[-40:])
        to_addr = "0x" + (topics[3][-40:] if isinstance(topics[3], str) else topics[3].hex()[-40:])
        token_id = int(data[2:66], 16) if isinstance(data, str) and data.startswith("0x") else int(data[:64], 16)

        return {
            "blockNumber": log_entry["blockNumber"],
            "txHash": log_entry["transactionHash"].hex(),
            "eventIndex": event_index,
            "contractAddress": contract_address,
            "from": w3.to_checksum_address(from_addr),
            "to": w3.to_checksum_address(to_addr),
            "tokenId": token_id,
        }

    if topic0 == TRANSFER_BATCH_TOPIC.lower():
        from_addr = "0x" + (topics[2][-40:] if isinstance(topics[2], str) else topics[2].hex()[-40:])
        to_addr = "0x" + (topics[3][-40:] if isinstance(topics[3], str) else topics[3].hex()[-40:])

        # Conservative parsing: extract first id if possible
        token_id = None
        if isinstance(data, str) and data.startswith("0x") and len(data) >= 2 + 64 * 3:
            # after 2 offsets (64*2), the next 32 bytes often correspond to length; then ids follow
            # this is not a full ABI decoder—kept intentionally conservative
            try:
                token_id = int(data[2 + 64 * 3 : 2 + 64 * 4], 16)
            except Exception:
                token_id = None

        return {
            "blockNumber": log_entry["blockNumber"],
            "txHash": log_entry["transactionHash"].hex(),
            "eventIndex": event_index,
            "contractAddress": contract_address,
            "from": w3.to_checksum_address(from_addr),
            "to": w3.to_checksum_address(to_addr),
            "tokenId": token_id,
        }

    return None


def extract_nft_transfers(receipt: Dict[str, Any], w3: Web3) -> List[Dict[str, Any]]:
    transfers: List[Dict[str, Any]] = []
    for i, log_entry in enumerate(receipt.get("logs", [])):
        topics = log_entry.get("topics") or []
        if topics:
            topic0_hex = topics[0].hex() if not isinstance(topics[0], str) else topics[0]
            if topic0_hex.lower() == TRANSFER_EVENT_SIGNATURE.lower():
                if len(topics) < 4:
                    continue
                contract_address = log_entry["address"]
                from_address = "0x" + (topics[1].hex()[26:] if not isinstance(topics[1], str) else topics[1][26:])
                to_address = "0x" + (topics[2].hex()[26:] if not isinstance(topics[2], str) else topics[2][26:])
                token_id = int(topics[3].hex(), 16) if not isinstance(topics[3], str) else int(topics[3], 16)

                transfers.append({
                    "blockNumber": receipt["blockNumber"],
                    "txHash": receipt["transactionHash"].hex(),
                    "eventIndex": i,
                    "contractAddress": contract_address,
                    "from": from_address,
                    "to": to_address,
                    "tokenId": token_id,
                })
                continue

        if is_erc1155_transfer(log_entry):
            info = decode_erc1155_transfer(log_entry, w3, i)
            if info:
                transfers.append(info)

    return transfers


def getblock_by_time(timestamp: int, closest: str, api_key: str) -> int:
    url = (
        "https://api.etherscan.io/api"
        f"?module=block&action=getblocknobytime&timestamp={timestamp}&closest={closest}&apikey={api_key}"
    )
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    j = r.json()
    if j.get("status") == "0" and j.get("message") != "OK":
        raise RuntimeError(f"Etherscan error: {j}")
    return int(j["result"])


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--start-block", type=int, help="Start block number (inclusive)")
    g.add_argument("--start-date", type=str, help="Start date YYYY-MM-DD (uses Etherscan)")
    g2 = p.add_mutually_exclusive_group(required=True)
    g2.add_argument("--end-block", type=int, help="End block number (inclusive)")
    g2.add_argument("--end-date", type=str, help="End date YYYY-MM-DD (uses Etherscan)")

    p.add_argument("--out-tx", type=str, default="nft_transfer_transactions.csv")
    p.add_argument("--out-nft", type=str, default="nft_transfers.csv")
    p.add_argument("--batch-size", type=int, default=10000)
    p.add_argument("--log-every", type=int, default=1000)
    p.add_argument("--node-url", type=str, default=None, help="Overrides ETH_NODE_URL")
    p.add_argument("--timeout", type=int, default=60, help="RPC timeout seconds (best-effort)")
    return p.parse_args()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = parse_args()

    w3 = make_web3(args.node_url)
    init_topics(w3)

    # Determine block range
    if args.start_block is not None and args.end_block is not None:
        start_block = args.start_block
        end_block = args.end_block
    else:
        api_key = os.getenv("ETHERSCAN_API_KEY")
        if not api_key:
            raise RuntimeError("ETHERSCAN_API_KEY is required when using --start-date/--end-date.")
        start_ts = int(datetime.fromisoformat(args.start_date).timestamp())
        end_ts = int(datetime.fromisoformat(args.end_date).timestamp())
        start_block = getblock_by_time(start_ts, "before", api_key)
        end_block = getblock_by_time(end_ts, "before", api_key)

    tx_fields = ["blockNumber", "txHash", "from", "to", "gasPrice", "value"]
    nft_fields = ["blockNumber","txHash","eventIndex","contractAddress","from","to","tokenId"]

    tx_buffer: List[Dict[str, Any]] = []
    nft_buffer: List[Dict[str, Any]] = []

    with open(args.out_tx, "w", newline="", encoding="utf-8") as tx_file, open(
        args.out_nft, "w", newline="", encoding="utf-8"
    ) as nft_file:
        tx_writer = csv.DictWriter(tx_file, fieldnames=tx_fields)
        nft_writer = csv.DictWriter(nft_file, fieldnames=nft_fields)
        tx_writer.writeheader()
        nft_writer.writeheader()

        log.info("Processing blocks %s..%s", start_block, end_block)
        start_time = time.time()

        for bn in tqdm(range(start_block, end_block + 1), desc="blocks"):
            block = with_retries(lambda: w3.eth.get_block(bn, full_transactions=True))
            for tx in block["transactions"]:
                receipt = with_retries(lambda: w3.eth.get_transaction_receipt(tx["hash"]))
                transfers = extract_nft_transfers(receipt, w3)
                if transfers:
                    nft_buffer.extend(transfers)
                    tx_buffer.append({
                        "blockNumber": tx["blockNumber"],
                        "txHash": tx["hash"].hex(),
                        "from": tx["from"],
                        "to": tx["to"] if tx["to"] else "Contract Creation",
                        "gasPrice": int(tx["gasPrice"]),
                        "value": float(w3.from_wei(tx["value"], "ether")),
                    })

                if len(nft_buffer) >= args.batch_size:
                    nft_writer.writerows(nft_buffer)
                    nft_buffer.clear()
                if len(tx_buffer) >= args.batch_size:
                    tx_writer.writerows(tx_buffer)
                    tx_buffer.clear()

        if nft_buffer:
            nft_writer.writerows(nft_buffer)
        if tx_buffer:
            tx_writer.writerows(tx_buffer)

        elapsed = (time.time() - start_time) / 60
        log.info("Done. Elapsed %.2f minutes", elapsed)


if __name__ == "__main__":
    main()
