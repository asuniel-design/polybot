"""Risk management and pre-trade checks."""
from dataclasses import dataclass
from typing import Optional
from src.config import config
from src.positions import position_manager
from src.utils import logger, utc_now


@dataclass
class RiskCheckResult:
    allowed: bool
    reason: str
    adjusted_size: Optional[float] = None


class RiskManager:
    """Enforces risk limits before trades."""

    def __init__(self):
        self.config = config.risk
        self._paused = False

    @property
    def is_paused(self) -> bool:
        return self._paused

    def pause(self):
        self._paused = True
        logger.warning("Trading PAUSED by risk manager")

    def resume(self):
        self._paused = False
        logger.info("Trading RESUMED")

    async def check_trade(
        self,
        size_usd: float,
        market_liquidity_usd: float,
    ) -> RiskCheckResult:
        """Run all pre-trade risk checks."""

        if self._paused:
            return RiskCheckResult(False, "Trading is paused")

        # Daily loss limit
        daily_stats = await position_manager.get_daily_stats()
        if daily_stats and daily_stats.total_pnl_usd < -self.config.max_daily_loss_usd:
            self.pause()
            return RiskCheckResult(
                False,
                f"Daily loss limit reached: ${daily_stats.total_pnl_usd:.2f}",
            )

        # Position count
        position_count = await position_manager.get_position_count()
        if position_count >= self.config.max_positions:
            return RiskCheckResult(
                False,
                f"Max positions reached: {position_count}/{self.config.max_positions}",
            )

        # Total exposure
        current_exposure = await position_manager.get_total_exposure()
        remaining_exposure = self.config.max_total_exposure_usd - current_exposure
        if remaining_exposure <= 0:
            return RiskCheckResult(
                False,
                f"Max exposure reached: ${current_exposure:.2f}",
            )

        # Liquidity
        if market_liquidity_usd < self.config.min_liquidity_usd:
            return RiskCheckResult(
                False,
                f"Insufficient liquidity: ${market_liquidity_usd:.2f}",
            )

        # Adjust size
        adjusted_size = min(
            size_usd,
            self.config.max_position_size_usd,
            remaining_exposure,
            market_liquidity_usd * 0.1,
        )

        if adjusted_size < 1.0:
            return RiskCheckResult(False, "Adjusted size too small")

        if adjusted_size < size_usd:
            logger.info(
                "Position size adjusted by risk manager",
                original=size_usd,
                adjusted=adjusted_size,
            )

        return RiskCheckResult(True, "Trade approved", adjusted_size)

    async def check_stop_loss(self, position_id: int, current_price: float) -> bool:
        """Check hard stop loss."""
        position = await position_manager.get_position(position_id)
        if not position or position.pnl_usd >= 0:
            return False

        loss_percent = abs(position.pnl_percent)
        if loss_percent >= config.strategy.stop_loss_percent:
            logger.warning(
                "Stop loss triggered",
                position_id=position_id,
                loss=f"-{loss_percent:.1f}%",
            )
            return True
        return False

    async def check_take_profit(self, position_id: int, current_price: float) -> bool:
        """Check take profit target."""
        position = await position_manager.get_position(position_id)
        if not position or position.pnl_usd <= 0:
            return False

        if position.pnl_percent >= config.strategy.take_profit_percent:
            logger.info(
                "Take profit triggered",
                position_id=position_id,
                pnl=f"+{position.pnl_percent:.1f}%",
            )
            return True
        return False

    async def check_trailing_stop(self, position_id: int, current_price: float) -> bool:
        """
        Trailing stop: if price was up significantly then dropped back,
        close to lock in remaining gains.

        Example with trailing_stop_percent=5:
        - Peak P&L was +15%, current is +9% -> drop of 6% from peak -> TRIGGER
        - Peak P&L was +3%, current is +1% -> drop of 2% from peak -> no trigger (peak too low)
        """
        position = await position_manager.get_position(position_id)
        if not position:
            return False

        trailing = config.strategy.trailing_stop_percent
        peak = position.peak_pnl_percent

        # Only activate trailing stop if we've been up meaningfully (at least trailing_stop + 2%)
        if peak < trailing + 2:
            return False

        # Current P&L dropped more than trailing% from peak
        drop_from_peak = peak - position.pnl_percent
        if drop_from_peak >= trailing:
            logger.info(
                "Trailing stop triggered",
                position_id=position_id,
                peak=f"+{peak:.1f}%",
                current=f"{position.pnl_percent:+.1f}%",
                drop=f"{drop_from_peak:.1f}%",
            )
            return True

        return False

    async def check_stale_position(self, position_id: int) -> bool:
        """
        Close positions that have been open too long with minimal P&L.
        Frees up capital for better opportunities.
        """
        position = await position_manager.get_position(position_id)
        if not position:
            return False

        max_hours = config.strategy.stale_position_hours
        pnl_threshold = config.strategy.stale_pnl_threshold

        # How long has position been open?
        held = utc_now() - position.entry_time
        held_hours = held.total_seconds() / 3600

        if held_hours < max_hours:
            return False

        # Only close if P&L is flat (not a big winner or loser)
        if abs(position.pnl_percent) < pnl_threshold:
            logger.info(
                "Stale position closed",
                position_id=position_id,
                held_hours=f"{held_hours:.1f}h",
                pnl=f"{position.pnl_percent:+.1f}%",
            )
            return True

        return False


# Global instance
risk_manager = RiskManager()
