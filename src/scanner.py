"""Market scanner to find trading opportunities."""
import asyncio
from typing import List, Dict, Any, Optional
from src.client import polymarket_client
from src.strategy import strategy, Opportunity
from src.config import config
from src.utils import logger

MAX_SCAN_PAGES = 5  # Balance between coverage and speed


class MarketScanner:
    """Scans Polymarket for trading opportunities."""

    def __init__(self):
        self._tracked_markets: Dict[str, Dict[str, Any]] = {}
        self._opportunities: List[Opportunity] = []

    @property
    def opportunities(self) -> List[Opportunity]:
        return self._opportunities

    @property
    def tracked_count(self) -> int:
        return len(self._tracked_markets)

    async def scan(self) -> List[Opportunity]:
        """Scan markets and find opportunities."""
        if not polymarket_client.connected:
            logger.debug("Skipping scan - client not connected")
            return []

        logger.info("Starting market scan")

        candidates = []
        next_cursor = ""
        total_scanned = 0
        pages = 0

        try:
            # Phase 1: Fast filter using embedded prices (no API calls per market)
            while pages < MAX_SCAN_PAGES:
                try:
                    markets_response = await polymarket_client.get_markets(next_cursor)
                except Exception as page_err:
                    if pages == 0:
                        # First page failed — retry once after short delay
                        await asyncio.sleep(2)
                        markets_response = await polymarket_client.get_markets(next_cursor)
                    else:
                        logger.warning("Page fetch failed, stopping scan", page=pages, error=str(page_err)[:80])
                        break
                markets = markets_response.get("data", [])

                if not markets:
                    break

                for market in markets:
                    total_scanned += 1
                    candidate = self._quick_filter(market)
                    if candidate:
                        candidates.append(candidate)

                next_cursor = markets_response.get("next_cursor", "")
                if not next_cursor:
                    break

                pages += 1
                await asyncio.sleep(0.3)

            logger.info(
                "Quick filter done",
                total_scanned=total_scanned,
                candidates=len(candidates),
            )

            # Phase 2: Fetch live prices + liquidity only for candidates
            logger.info("Phase 2: evaluating candidates", count=len(candidates))
            opportunities = []
            for market, yes_token, no_token in candidates[:10]:  # Cap at 10 to avoid blocking event loop
                try:
                    opp = await self._evaluate_candidate(market, yes_token, no_token)
                    if opp:
                        opportunities.append(opp)
                        self._tracked_markets[market["condition_id"]] = market
                except Exception as eval_err:
                    logger.debug("Candidate eval failed", market=market.get("question", "")[:40], error=str(eval_err)[:60])

            # Rank and store
            self._opportunities = strategy.rank_opportunities(opportunities)

            logger.info(
                "Market scan complete",
                total_scanned=total_scanned,
                opportunities_found=len(self._opportunities),
            )

            return self._opportunities

        except Exception as e:
            logger.error("Market scan failed", error=str(e))
            return []

    def _quick_filter(self, market: Dict[str, Any]):
        """Fast filter using embedded market data prices. No API calls."""
        if not market.get("accepting_orders", False):
            return None
        if not market.get("enable_order_book", False):
            return None

        tokens = market.get("tokens", [])
        if len(tokens) < 2:
            return None

        yes_token = next((t for t in tokens if t.get("outcome") == "Yes"), None)
        no_token = next((t for t in tokens if t.get("outcome") == "No"), None)

        if not yes_token or not no_token:
            return None

        # Use embedded price for quick check
        yes_price = yes_token.get("price", 0.5)
        if isinstance(yes_price, str):
            yes_price = float(yes_price)

        # Skip extreme prices — the strategy will also filter but this saves API calls
        if yes_price < 0.10 or yes_price > 0.90:
            return None

        # Only pass through if price is in our strategy's target range
        if yes_price < config.strategy.buy_yes_threshold or yes_price > config.strategy.buy_no_threshold:
            return (market, yes_token, no_token)

        return None

    async def _evaluate_candidate(
        self,
        market: Dict[str, Any],
        yes_token: Dict[str, Any],
        no_token: Dict[str, Any],
    ) -> Optional[Opportunity]:
        """Evaluate a candidate with live API prices."""
        try:
            condition_id = market.get("condition_id")
            question = market.get("question", "Unknown")
            yes_token_id = yes_token.get("token_id")
            no_token_id = no_token.get("token_id")

            # Get live prices
            yes_price = await polymarket_client.get_price(yes_token_id, "buy")
            if yes_price is None:
                # Fall back to embedded price
                yes_price = float(yes_token.get("price", 0))
            if yes_price == 0:
                return None

            no_price = await polymarket_client.get_price(no_token_id, "buy")

            # Estimate liquidity (proxy for volume)
            liquidity = await self._estimate_liquidity(yes_token_id)

            # Volume filter: skip thin markets
            if liquidity < config.strategy.min_volume_24h_usd:
                logger.debug("Skipping low-liquidity market", market=question[:40], liquidity=liquidity)
                return None

            return strategy.evaluate_market(
                market_id=condition_id,
                market_question=question,
                yes_token_id=yes_token_id,
                no_token_id=no_token_id,
                yes_price=yes_price,
                no_price=no_price or (1 - yes_price),
                liquidity_usd=liquidity,
            )

        except Exception as e:
            logger.debug("Failed to evaluate candidate", error=str(e))
            return None

    async def _estimate_liquidity(self, token_id: str) -> float:
        """Estimate market liquidity from orderbook."""
        try:
            orderbook = await polymarket_client.get_orderbook(token_id)

            bids = getattr(orderbook, "bids", []) or []
            asks = getattr(orderbook, "asks", []) or []

            bid_liquidity = sum(
                float(getattr(b, "size", 0)) * float(getattr(b, "price", 0))
                for b in bids[:5]
            )
            ask_liquidity = sum(
                float(getattr(a, "size", 0)) * float(getattr(a, "price", 0))
                for a in asks[:5]
            )

            return bid_liquidity + ask_liquidity

        except Exception:
            return 0.0

    async def refresh_opportunity(self, market_id: str) -> Optional[Opportunity]:
        """Refresh a specific opportunity with current prices."""
        market = self._tracked_markets.get(market_id)
        if not market:
            return None
        tokens = market.get("tokens", [])
        yes_token = next((t for t in tokens if t.get("outcome") == "Yes"), None)
        no_token = next((t for t in tokens if t.get("outcome") == "No"), None)
        if not yes_token or not no_token:
            return None
        return await self._evaluate_candidate(market, yes_token, no_token)


# Global instance
scanner = MarketScanner()
