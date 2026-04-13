"""Stock order execution engine."""
import uuid
from typing import Optional
from src.stocks.client import AlpacaClient
from src.stocks.tracker import CongressionalTrade
from src.positions import position_manager, Position
from src.config import StockStrategyConfig, config
from src.utils import logger, utc_now


class StockExecutor:
    """Executes stock trades (paper or live)."""

    def __init__(self, client: AlpacaClient, strategy: StockStrategyConfig):
        self._client = client
        self._strategy = strategy
        self._paper = config.operational.paper_trading

    @property
    def is_paper(self) -> bool:
        return self._paper

    async def execute_trade(self, trade: CongressionalTrade) -> Optional[int]:
        """Copy a politician's stock trade."""
        mode = "PAPER" if self._paper else "LIVE"
        logger.info(
            f"[{mode}] Copying politician trade",
            rep=trade.representative,
            symbol=trade.symbol,
            amount=f"${trade.amount_low}",
        )

        # Risk checks
        exposure = await position_manager.get_total_exposure_by_type("stocks")
        remaining = self._strategy.max_total_exposure_usd - exposure
        if remaining <= 0:
            logger.warning("Stock exposure limit reached", exposure=exposure)
            return None

        count = await position_manager.get_position_count_by_type("stocks")
        if count >= self._strategy.max_positions:
            logger.warning("Stock position limit reached", count=count)
            return None

        # Size: use lower bound of politician's range, capped
        size_usd = min(trade.amount_low, self._strategy.max_position_usd, remaining)
        if size_usd < 10:
            size_usd = min(50, remaining)  # Default $50 if range is tiny

        # Get current price
        price = await self._client.get_price(trade.symbol)
        if not price:
            logger.warning("Cannot get price", symbol=trade.symbol)
            return None

        qty = int(size_usd / price)
        if qty < 1:
            logger.warning("Quantity too small", symbol=trade.symbol, price=price, size=size_usd)
            return None

        actual_cost = qty * price

        if self._paper:
            order_id = f"stock_paper_{uuid.uuid4().hex[:12]}"
        else:
            order_id = await self._client.buy_market(trade.symbol, qty)
            if not order_id:
                return None

        position = Position(
            id=None,
            market_id=trade.symbol,
            market_question=f"{trade.symbol} - Copy {trade.representative}",
            token_id=order_id,
            side="YES",  # Always long
            entry_price=price,
            size=qty,
            entry_value_usd=actual_cost,
            current_price=price,
            current_value_usd=actual_cost,
            pnl_usd=0,
            pnl_percent=0,
            peak_pnl_percent=0,
            status="OPEN",
            entry_time=utc_now(),
            exit_time=None,
            exit_price=None,
            order_id=order_id,
            bot_type="stocks",
        )

        position_id = await position_manager.add_position(position)
        logger.info(
            f"[{mode}] Stock position opened",
            position_id=position_id,
            symbol=trade.symbol,
            qty=qty,
            price=price,
            cost=round(actual_cost, 2),
            rep=trade.representative,
        )
        return position_id

    async def execute_manual_buy(self, symbol: str, size_usd: float) -> Optional[int]:
        """Manual stock purchase."""
        mode = "PAPER" if self._paper else "LIVE"

        # Risk checks
        exposure = await position_manager.get_total_exposure_by_type("stocks")
        remaining = self._strategy.max_total_exposure_usd - exposure
        if size_usd > remaining:
            return None

        price = await self._client.get_price(symbol)
        if not price:
            return None

        qty = int(size_usd / price)
        if qty < 1:
            return None

        actual_cost = qty * price

        if self._paper:
            order_id = f"stock_manual_{uuid.uuid4().hex[:12]}"
        else:
            order_id = await self._client.buy_market(symbol, qty)
            if not order_id:
                return None

        position = Position(
            id=None,
            market_id=symbol,
            market_question=f"{symbol} - Manual buy",
            token_id=order_id,
            side="YES",
            entry_price=price,
            size=qty,
            entry_value_usd=actual_cost,
            current_price=price,
            current_value_usd=actual_cost,
            pnl_usd=0,
            pnl_percent=0,
            peak_pnl_percent=0,
            status="OPEN",
            entry_time=utc_now(),
            exit_time=None,
            exit_price=None,
            order_id=order_id,
            bot_type="stocks",
        )

        position_id = await position_manager.add_position(position)
        logger.info(f"[{mode}] Manual stock buy", position_id=position_id, symbol=symbol, qty=qty, price=price)
        return position_id

    async def check_positions(self):
        """Check all stock positions for exit conditions."""
        positions = await position_manager.get_open_positions_by_type("stocks")
        if not positions:
            return

        for pos in positions:
            try:
                symbol = pos.market_id
                price = await self._client.get_price(symbol)
                if not price:
                    continue

                await position_manager.update_position_price(pos.id, price)

                # Refresh position after update
                pos = await position_manager.get_position(pos.id)
                if not pos:
                    continue

                # Take profit
                if pos.pnl_percent >= self._strategy.take_profit_percent:
                    await self.close_position(pos.id, "take_profit")
                    continue

                # Stop loss
                if pos.pnl_usd < 0 and abs(pos.pnl_percent) >= self._strategy.stop_loss_percent:
                    await self.close_position(pos.id, "stop_loss")
                    continue

            except Exception as e:
                logger.error("Stock position check error", position_id=pos.id, error=str(e))

    async def close_position(self, position_id: int, reason: str = "manual") -> bool:
        """Close a stock position."""
        position = await position_manager.get_position(position_id)
        if not position or position.status != "OPEN":
            return False

        symbol = position.market_id
        price = await self._client.get_price(symbol)
        if not price:
            price = position.current_price

        if not self._paper:
            result = await self._client.sell_market(symbol, position.size)
            if not result:
                return False

        status = "STOPPED" if reason == "stop_loss" else "CLOSED"
        await position_manager.close_position(position_id, exit_price=price, status=status)

        mode = "PAPER" if self._paper else "LIVE"
        pnl = (price - position.entry_price) * position.size
        logger.info(
            f"[{mode}] Stock position closed",
            position_id=position_id,
            symbol=symbol,
            reason=reason,
            pnl=round(pnl, 2),
        )
        return True
