"""Polymarket CLOB client wrapper with retry logic."""
import asyncio
from typing import Optional, List, Dict, Any
from py_clob_client.client import ClobClient
from py_clob_client.clob_types import ApiCreds, OrderArgs, OrderType
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from src.config import config
from src.utils import logger


class PolymarketClient:
    """Wrapper around py_clob_client with retry and rate limiting."""

    def __init__(self):
        self.config = config.polymarket
        self._client: Optional[ClobClient] = None
        self._rate_limit_delay = 0.2  # 200ms between requests
        self._last_request_time = 0

    async def _ensure_rate_limit(self):
        """Ensure minimum delay between requests."""
        now = asyncio.get_event_loop().time()
        elapsed = now - self._last_request_time
        if elapsed < self._rate_limit_delay:
            await asyncio.sleep(self._rate_limit_delay - elapsed)
        self._last_request_time = asyncio.get_event_loop().time()

    @property
    def connected(self) -> bool:
        return self._client is not None

    def connect(self) -> "PolymarketClient":
        """Initialize the CLOB client connection."""
        if self.config.api_key == "placeholder":
            logger.warning("Polymarket client disabled - placeholder credentials detected")
            return self

        logger.info("Connecting to Polymarket CLOB API")

        try:
            self._client = ClobClient(
                host="https://clob.polymarket.com",
                chain_id=self.config.chain_id,
                key=self.config.wallet_private_key,
            )

            # Derive API creds (includes proper signature type for trading)
            derived = self._client.create_or_derive_api_creds()
            self._client.set_api_creds(derived)

            logger.info("Connected to Polymarket CLOB API", chain_id=self.config.chain_id)
        except Exception as e:
            logger.error("Failed to connect to Polymarket", error=str(e))
            self._client = None

        return self

    @property
    def client(self) -> ClobClient:
        if not self._client:
            raise RuntimeError("Client not connected. Call connect() first.")
        return self._client

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((ConnectionError, TimeoutError)),
    )
    async def get_markets(self, next_cursor: str = "") -> Dict[str, Any]:
        """Fetch active markets with orderbooks (sampling endpoint)."""
        await self._ensure_rate_limit()
        loop = asyncio.get_event_loop()
        if next_cursor:
            return await loop.run_in_executor(None, lambda: self.client.get_sampling_markets(next_cursor=next_cursor))
        return await loop.run_in_executor(None, self.client.get_sampling_markets)

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
    )
    async def get_market(self, condition_id: str) -> Dict[str, Any]:
        """Fetch specific market details."""
        await self._ensure_rate_limit()
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, lambda: self.client.get_market(condition_id=condition_id))

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
    )
    async def get_orderbook(self, token_id: str) -> Dict[str, Any]:
        """Fetch orderbook for a token."""
        await self._ensure_rate_limit()
        return self.client.get_order_book(token_id=token_id)

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
    )
    async def get_price(self, token_id: str, side: str) -> Optional[float]:
        """Get current best price for a side."""
        await self._ensure_rate_limit()
        try:
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(None, lambda: self.client.get_price(token_id=token_id, side=side))
            # API returns {'price': '0.07'} dict
            if isinstance(result, dict):
                return float(result.get("price", 0))
            return float(result) if result else None
        except Exception as e:
            logger.warning("Failed to get price", token_id=token_id, error=str(e))
            return None

    async def place_order(
        self,
        token_id: str,
        side: str,  # "BUY" or "SELL"
        price: float,
        size: float,
        order_type: str = "GTC",
    ) -> Dict[str, Any]:
        """Place an order. FOK for buys, GTC for sells."""
        await self._ensure_rate_limit()

        order_args = OrderArgs(
            token_id=token_id,
            price=price,
            size=size,
            side=side,
            fee_rate_bps=0,
        )

        # Map string order_type to py_clob_client OrderType
        if order_type == "FOK":
            clob_order_type = OrderType.FOK
        elif order_type == "GTD":
            clob_order_type = OrderType.GTD
        elif order_type == "FAK":
            clob_order_type = OrderType.FAK
        else:
            clob_order_type = OrderType.GTC

        try:
            loop = asyncio.get_event_loop()
            signed_order = await loop.run_in_executor(None, lambda: self.client.create_order(order_args))
            result = await loop.run_in_executor(None, lambda: self.client.post_order(signed_order, clob_order_type))
            logger.info(
                "Order placed",
                token_id=token_id[:20],
                side=side,
                price=price,
                size=size,
                order_type=order_type,
                order_id=result.get("orderID", "")[:20],
                order_status=result.get("status"),
            )
            return result
        except Exception as e:
            logger.error("Order failed", side=side, price=price, size=size, order_type=order_type, error=str(e)[:200])
            raise

    @retry(
        stop=stop_after_attempt(2),
        wait=wait_exponential(multiplier=1, min=1, max=5),
    )
    async def cancel_order(self, order_id: str) -> Dict[str, Any]:
        """Cancel an open order."""
        await self._ensure_rate_limit()
        result = self.client.cancel(order_id=order_id)
        logger.info("Order cancelled", order_id=order_id)
        return result

    async def cancel_all_orders(self) -> List[Dict[str, Any]]:
        """Cancel all open orders."""
        await self._ensure_rate_limit()
        result = self.client.cancel_all()
        logger.info("All orders cancelled", count=len(result) if result else 0)
        return result or []

    async def get_open_orders(self) -> List[Dict[str, Any]]:
        """Get all open orders."""
        await self._ensure_rate_limit()
        return self.client.get_orders() or []

    async def get_balance(self) -> Dict[str, float]:
        """Get wallet balances."""
        await self._ensure_rate_limit()
        return {"USDC": 0.0, "collateral": 0.0}

    async def get_token_balance(self, token_id: str) -> Optional[float]:
        """Get actual conditional token balance for a specific token."""
        await self._ensure_rate_limit()
        try:
            from py_clob_client.clob_types import BalanceAllowanceParams
            params = BalanceAllowanceParams(
                asset_type='CONDITIONAL',
                token_id=token_id,
                signature_type=0,
            )
            result = self.client.get_balance_allowance(params)
            balance_raw = int(result.get('balance', '0'))
            # Polymarket uses 6 decimal places (like USDC)
            return balance_raw / 1_000_000 if balance_raw > 0 else 0.0
        except Exception as e:
            logger.warning("Failed to get token balance", token_id=token_id[:20], error=str(e))
            return None


# Global client instance
polymarket_client = PolymarketClient()
