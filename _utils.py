import os
import time
import logging
from typing import Any, Callable, Optional

from web3 import Web3

log = logging.getLogger(__name__)

DEFAULT_NODE_URL = "http://localhost:8545"

def make_web3(node_url: Optional[str] = None) -> Web3:
    url = node_url or os.getenv("ETH_NODE_URL", DEFAULT_NODE_URL)
    w3 = Web3(Web3.HTTPProvider(url))
    if not w3.is_connected():
        raise RuntimeError(f"Web3 is not connected. ETH_NODE_URL={url}")
    return w3

def with_retries(fn: Callable[[], Any], *, retries: int = 5, base_sleep: float = 0.5) -> Any:
    """Retry helper for flaky RPC endpoints."""
    last_err: Optional[Exception] = None
    for i in range(retries):
        try:
            return fn()
        except Exception as e:
            last_err = e
            sleep = base_sleep * (2 ** i)
            log.warning("RPC call failed (%s/%s): %s; sleeping %.2fs", i + 1, retries, e, sleep)
            time.sleep(sleep)
    raise last_err  # type: ignore[misc]
