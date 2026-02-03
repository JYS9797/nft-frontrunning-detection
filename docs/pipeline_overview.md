# Pipeline overview

## Definitions (informal)
- **Transfer event**: on-chain token movement extracted from transaction receipts.
- **Candidate pair (ta1, ta2)**: two consecutive transfers of the same `(contractAddress, tokenId)` in time order.
- **Failed marketplace tx (tv)**: a reverted transaction to a known marketplace contract whose calldata contains the target token address + tokenId.

## Assumptions
- Candidate pairing uses consecutive transfers of the same token as a simple heuristic.
- Failed-tx matching is a conservative substring check against calldata, intended as a lightweight filter.
  - For higher precision, you can decode calldata using the marketplace ABI.

## Practical tips
- Prefer a reliable RPC endpoint and tune request timeouts as needed.
- If you already have block ranges, pass `--start-block/--end-block` to avoid Etherscan calls.


## Detection heuristic (summary)

See `README.md` for the formal heuristic. Stage 4 is restricted to OpenSea Seaport list-and-buy transactions (`tx.to` in `configs/seaport_addresses.json`) and requires the victim tx to be reverted (`receipt.status == 0`) and originate from a different `from` address than the attacker.
