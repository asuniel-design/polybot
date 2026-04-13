"""Order execution engine — live trading only."""
import asyncio
from typing import Optional, Dict, Any
from src.client import polymarket_client
from src.positions import position_manager, Position
from src.risk import risk_manager
from src.strategy import Opportunity
from src.config import config
from src.utils import logger, utc_now, format_usd


class Executor:
    """Handles live order placement and execution."""

    def __init__(self):
        self._pending_orders: Dict[str, Dict[str, Any]] = {}

    async def execute_opportunity(self, opportunity: Opportunity) -> Optional[int]:
        """
        Execute a trading opportunity via live order.
        Returns position ID if successful, None otherwise.
        """
        logger.info(
            "[LIVE] Executing opportunity",
            market=opportunity.market_question[:50],
            side=opportunity.side,
            size=opportunity.suggested_size_usd,
        )

        # Run risk checks
        risk_check = await risk_manager.check_trade(
            size_usd=opportunity.suggested_size_usd,
            market_liquidity_usd=opportunity.liquidity_usd,
        )

        if not risk_check.allowed:
            logger.warning("Trade rejected by risk manager", reason=risk_check.reason)
            return None

        size_usd = risk_check.adjusted_size or opportunity.suggested_size_usd

        try:
            price = opportunity.current_probability
            size_shares = size_usd / price if price > 0 else 0

            if size_shares < 1:
                logger.warning("Order size too small", size_shares=size_shares)
                return None

            # Place FOK order — fills immediately or cancels (no phantom positions)
            try:
                order_result = await polymarket_client.place_order(
                    token_id=opportunity.token_id,
                    side="BUY",
                    price=price,
                    size=size_shares,
                    order_type="FOK",
                )
            except Exception as fok_err:
                logger.info(
                    "FOK buy not filled — skipping",
                    market=opportunity.market_question[:50],
                    price=price,
                    size=size_shares,
                    error=str(fok_err)[:80],
                )
                return None
            order_id = order_result.get("orderID")
            if not order_id:
                logger.error("Order placement failed", result=order_result)
                return None

            # Track pending order
            self._pending_orders[order_id] = {
                "opportunity": opportunity,
                "size_shares": size_shares,
                "size_usd": size_usd,
                "placed_at": utc_now(),
            }

            # Create position record
            position = Position(
                id=None,
                market_id=opportunity.market_id,
                market_question=opportunity.market_question,
                token_id=opportunity.token_id,
                side=opportunity.side,
                entry_price=price,
                size=size_shares,
                entry_value_usd=size_usd,
                current_price=price,
                current_value_usd=size_usd,
                pnl_usd=0,
                pnl_percent=0,
                peak_pnl_percent=0,
                status="OPEN",
                entry_time=utc_now(),
                exit_time=None,
                exit_price=None,
                order_id=order_id,
            )

            position_id = await position_manager.add_position(position)

            logger.info(
                "[LIVE] Position opened",
                position_id=position_id,
                market=opportunity.market_question[:50],
                side=opportunity.side,
                entry_price=price,
                size_usd=round(size_usd, 2),
            )

            return position_id

        except Exception as e:
            logger.error("Order execution failed", error=str(e))
            return None

    async def close_position(
        self,
        position_id: int,
        reason: str = "manual",
    ) -> bool:
        """Close an open position via GTC limit sell order."""
        position = await position_manager.get_position(position_id)

        if not position:
            logger.warning("Position not found", position_id=position_id)
            return False

        if position.status != "OPEN":
            logger.warning("Position already closed", position_id=position_id)
            return False

        try:
            # Get current price
            current_price = await polymarket_client.get_price(
                position.token_id,
                "sell",
            )

            if current_price is None:
                current_price = position.current_price

            # Check actual token balance before selling
            actual_size = await polymarket_client.get_token_balance(position.token_id)
            if actual_size is None or actual_size <= 0:
                logger.warning(
                    "No token balance to sell — marking as PHANTOM",
                    position_id=position_id,
                )
                await position_manager.close_position(
                    position_id=position_id,
                    exit_price=position.entry_price,
                    status="PHANTOM",
                )
                return False

            sell_size = min(position.size, actual_size)
            logger.info(
                "Placing GTC sell order",
                position_id=position_id,
                requested=position.size,
                actual_balance=actual_size,
                selling=sell_size,
                price=current_price,
            )

            # GTC limit sell — sits on order book until filled
            try:
                order_result = await polymarket_client.place_order(
                    token_id=position.token_id,
                    side="SELL",
                    price=current_price,
                    size=sell_size,
                    order_type="GTC",
                )
            except Exception as sell_err:
                logger.warning(
                    "Sell order failed",
                    position_id=position_id,
                    price=current_price,
                    size=sell_size,
                    error=str(sell_err)[:100],
                )
                return False

            order_id = order_result.get("orderID") or order_result.get("id")
            if not order_id:
                logger.warning(
                    "Sell order returned no ID",
                    position_id=position_id,
                    result=order_result,
                )
                return False

            # GTC order placed — update DB (order may still be pending on book)
            status = "STOPPED" if reason == "stop_loss" else "CLOSED"
            await position_manager.close_position(
                position_id=position_id,
                exit_price=current_price,
                status=status,
            )

            pnl = (current_price - position.entry_price) * position.size
            if position.side == "NO":
                pnl = -pnl

            logger.info(
                "[LIVE] Position closed (GTC sell placed)",
                position_id=position_id,
                reason=reason,
                entry_price=position.entry_price,
                exit_price=current_price,
                pnl_usd=round(pnl, 2),
                order_id=order_id,
            )

            return True

        except Exception as e:
            logger.error("Failed to close position", position_id=position_id, error=str(e))
            return False

    async def check_positions(self):
        """Check all open positions for stop-loss/take-profit."""
        positions = await position_manager.get_open_positions()

        for position in positions:
            try:
                # Get current price (real prices even in paper mode)
                current_price = await polymarket_client.get_price(
                    position.token_id,
                    "sell",
                )

                if current_price is None:
                    continue

                # Update position price
                await position_manager.update_position_price(
                    position.id,
                    current_price,
                )

                # Check stop-loss
                if await risk_manager.check_stop_loss(position.id, current_price):
                    await self.close_position(position.id, reason="stop_loss")
                    continue

                # Check take-profit
                if await risk_manager.check_take_profit(position.id, current_price):
                    await self.close_position(position.id, reason="take_profit")
                    continue

                # Check trailing stop
                if await risk_manager.check_trailing_stop(position.id, current_price):
                    await self.close_position(position.id, reason="trailing_stop")
                    continue

                # Check stale position
                if await risk_manager.check_stale_position(position.id):
                    await self.close_position(position.id, reason="stale")
                    continue

            except Exception as e:
                logger.error(
                    "Error checking position",
                    position_id=position.id,
                    error=str(e),
                )

    async def cancel_all_pending(self):
        """Cancel all pending orders."""
        if not polymarket_client.connected:
            self._pending_orders.clear()
            return
        try:
            await polymarket_client.cancel_all_orders()
            self._pending_orders.clear()
            logger.info("All pending orders cancelled")
        except Exception as e:
            logger.error("Failed to cancel orders", error=str(e))

    async def print_summary(self):
        """Print a summary of all positions."""
        positions = await position_manager.get_open_positions()
        recent = await position_manager.get_recent_trades(5)
        daily = await position_manager.get_daily_stats()
        exposure = await position_manager.get_total_exposure()

        print("\n" + "=" * 60)
        print(f"  POLYBOT LIVE TRADING SUMMARY")
        print("=" * 60)

        if positions:
            print(f"\n  OPEN POSITIONS ({len(positions)}):")
            for p in positions:
                status = "+" if p.pnl_usd >= 0 else ""
                print(f"    #{p.id} {p.side} | {p.market_question[:45]}...")
                print(f"         Entry: {p.entry_price:.4f} -> {p.current_price:.4f} | P&L: {status}{format_usd(p.pnl_usd)} ({p.pnl_percent:+.1f}%)")
        else:
            print("\n  No open positions.")

        if recent:
            print(f"\n  RECENT TRADES:")
            for t in recent:
                result = "W" if t.pnl_usd >= 0 else "L"
                print(f"    [{result}] {t.side} | {format_usd(t.pnl_usd)} | {t.market_question[:40]}...")

        print(f"\n  DAILY: {daily.total_trades} trades | W:{daily.winning_trades} L:{daily.losing_trades} | P&L: {format_usd(daily.total_pnl_usd)}")
        print(f"  EXPOSURE: {format_usd(exposure)} / {format_usd(config.risk.max_total_exposure_usd)}")
        print("=" * 60 + "\n")


# Global instance
executor = Executor()
