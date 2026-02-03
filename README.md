# NFT Frontrunning Detection on Ethereum Mainnet

This repository contains a **data collection + analysis pipeline** to detect **potential NFT frontrunning** patterns on Ethereum mainnet using on-chain data.

> **Scope & Ethics**
> - This repo is for **security research, measurement, and detection**.
> - It does **not** provide tooling to execute attacks.
> - Please use responsibly and comply with applicable laws and platform policies.

---

## What this pipeline does

High-level idea:
1. Collect NFT transfer events (ERC-721 / ERC-1155) from Ethereum blocks.
2. Optionally filter down to ERC-721 transfers.
3. Build candidate transfer pairs for the **same NFT** (victim transfer → subsequent resale transfer).
4. Between those two transfers, search for **failed marketplace purchase transactions** (e.g., Seaport) that target the same NFT.
5. Deduplicate results.

## Detection heuristic

We detect **potential NFT frontrunning attacks** using a conservative on-chain pattern.

Notation:
- **Ta**: attacker’s successful *list-and-buy* purchase transaction
- **Tv**: victim’s reverted *list-and-buy* purchase transaction
- **Trs**: attacker’s resale transaction (subsequent transfer/sale)
- **N**: the targeted NFT, uniquely identified by (**tokenAddress**, **tokenId**)

A candidate attack is flagged when:

1. **Same NFT target (OpenSea list-and-buy only)**  
   Ta and Tv both attempt to purchase the same NFT N via **OpenSea Seaport** (contract `tx.to` in `configs/seaport_addresses.json`), and the calldata indicates the same `(tokenAddress, tokenId)`.

2. **Frontrunning ordering**  
   Ta executes before Tv: `blockNumber(Ta) < blockNumber(Tv)`, or `transactionIndex(Ta) < transactionIndex(Tv)` if included in the same block.

3. **Victim reverted**  
   Tv is reverted (`receipt.status == 0`).

4. **Different senders (attacker vs victim)**  
   `from(Ta) != from(Tv)` to exclude self-issued reverts by the attacker.

5. **Resale after purchase**  
   Trs subsequently transfers/sells the same NFT N.

**Stage 4 (`failed_tx_filter.py`) is responsible for identifying Tv** between the candidate purchase (Ta) and resale (Trs), restricted to OpenSea Seaport list-and-buy patterns.


---

## Repository layout

- `data_pipeline/`
  - `collect_nft_transfers.py`: scan blocks and extract NFT transfers
  - `filter_erc721.py`: validate/filter ERC-721 transfers (optional)
- `detection/`
  - `candidate_pairing.py`: build candidate transfer pairs for the same token
  - `failed_tx_filter.py`: search for failed marketplace txs between paired transfers
  - `deduplicate_results.py`: remove duplicates
- `configs/`
  - `seaport_addresses.json`: marketplace contract addresses to check
- `docs/`
  - `pipeline_overview.md`: notes and assumptions

---

## Prerequisites

- Python 3.9+
- Access to an Ethereum node via HTTP JSON-RPC (local full node, hosted node, etc.)
  - Set env var: `ETH_NODE_URL` (default: `http://localhost:8545`)
- For block-by-time convenience in collection:
  - (Optional) Etherscan API key in `ETHERSCAN_API_KEY`

Install deps:
```bash
pip install -r requirements.txt
```

---

## Example usage (stage-by-stage)

### Stage 1: Collect transfers
```bash
python data_pipeline/collect_nft_transfers.py   --start-date 2024-01-01   --end-date 2025-06-30   --out-nft nft_transfers.csv   --out-tx nft_transfer_transactions.csv
```

You can also provide `--start-block/--end-block` directly (recommended if you already know them).

### Stage 2 (optional): Keep ERC-721 only
```bash
python data_pipeline/filter_erc721.py   --in-nft nft_transfers.csv   --out-nft nft_721.csv
```

### Stage 3: Candidate pairing (same token, consecutive transfers)
```bash
python detection/candidate_pairing.py   --in-nft nft_721.csv   --out-pairs filter1_output.csv
```

### Stage 4: Find failed marketplace txs between the pair
```bash
python detection/failed_tx_filter.py   --in-nft nft_721.csv   --in-pairs filter1_output.csv   --seaport-config configs/seaport_addresses.json   --out filter2_output.csv
```

### Stage 5: Deduplicate
```bash
python detection/deduplicate_results.py   --in filter2_output.csv   --out filter4_output.csv
```

---

## Outputs

- `nft_transfers.csv`: raw transfer events (ERC-721 + ERC-1155)
- `nft_721.csv`: ERC-721 transfers only (optional)
- `filter1_output.csv`: candidate transfer pairs (`ta1`, `ta2` as row indices)
- `filter2_output.csv`: candidate pairs + failed tx hash (`tv`)
- `filter4_output.csv`: deduplicated results

---

## Notes

- Mainnet scanning is **resource-intensive**. Expect timeouts / rate limits depending on your node.
- ERC-1155 batch parsing is kept conservative in this repo (see code comments).

