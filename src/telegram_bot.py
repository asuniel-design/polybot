"""Telegram bot for monitoring and commands."""
import asyncio
from typing import Optional
from telegram import Update, Bot
from telegram.ext import Application, CommandHandler, ContextTypes
from src.config import config
from src.positions import position_manager
from src.risk import risk_manager
from src.scanner import scanner
from src.executor import executor
from src.utils import logger, format_usd, utc_now


class TelegramBot:
    """Telegram bot for bot monitoring and control."""

    def __init__(self):
        self.config = config.telegram
        self._app: Optional[Application] = None
        self._bot: Optional[Bot] = None
        self._start_time = utc_now()

    @property
    def enabled(self) -> bool:
        return self._app is not None

    async def start(self):
        """Initialize and start the Telegram bot."""
        if self.config.bot_token.startswith("0000"):
            logger.warning("Telegram bot disabled - placeholder token detected")
            return

        try:
            self._app = Application.builder().token(self.config.bot_token).build()
            self._bot = self._app.bot

            # Register command handlers
            self._app.add_handler(CommandHandler("start", self._cmd_start))
            self._app.add_handler(CommandHandler("status", self._cmd_status))
            self._app.add_handler(CommandHandler("positions", self._cmd_positions))
            self._app.add_handler(CommandHandler("balance", self._cmd_balance))
            self._app.add_handler(CommandHandler("pause", self._cmd_pause))
            self._app.add_handler(CommandHandler("resume", self._cmd_resume))
            self._app.add_handler(CommandHandler("history", self._cmd_history))
            self._app.add_handler(CommandHandler("markets", self._cmd_markets))
            self._app.add_handler(CommandHandler("config", self._cmd_config))
            self._app.add_handler(CommandHandler("close", self._cmd_close))

            # Start polling
            await self._app.initialize()
            await self._app.start()
            await self._app.updater.start_polling()

            logger.info("Telegram bot started")
            await self.send_message("Bot started!")
        except Exception as e:
            logger.warning("Telegram bot failed to start", error=str(e))
            self._app = None
            self._bot = None

    async def stop(self):
        """Stop the Telegram bot."""
        if self._app:
            await self.send_message("Bot shutting down...")
            await self._app.updater.stop()
            await self._app.stop()
            await self._app.shutdown()
            logger.info("Telegram bot stopped")

    async def send_message(self, text: str, parse_mode: str = "HTML"):
        """Send a message to the configured chat."""
        if not self._bot:
            logger.info("Telegram (disabled)", message=text[:80])
            return
        try:
            await self._bot.send_message(
                chat_id=self.config.chat_id,
                text=text,
                parse_mode=parse_mode,
            )
        except Exception as e:
            logger.warning("Telegram send failed", error=str(e))

    async def send_trade_alert(
        self,
        action: str,
        market: str,
        side: str,
        size_usd: float,
        price: float,
        pnl_usd: float = 0,
    ):
        """Send trade alert."""
        msg = f"""<b>{action} POSITION</b>

{market[:60]}...
Side: <b>{side}</b>
Size: <b>{format_usd(size_usd)}</b>
Price: <b>{price:.4f}</b>
"""
        if pnl_usd != 0:
            msg += f"P&amp;L: <b>{format_usd(pnl_usd)}</b>"

        await self.send_message(msg)

    async def send_error_alert(self, error: str):
        """Send error alert."""
        await self.send_message(f"<b>ERROR:</b> {error}")

    # Command handlers
    async def _cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /start command."""
        await update.message.reply_text(
            "<b>Polymarket Trading Bot</b>\n\n"
            "Commands:\n"
            "/status - Bot status\n"
            "/positions - Open positions\n"
            "/balance - Wallet balance\n"
            "/pause - Pause trading\n"
            "/resume - Resume trading\n"
            "/history - Recent trades\n"
            "/markets - Tracked opportunities\n"
            "/config - Risk parameters\n"
            "/close &lt;id&gt; - Close position",
            parse_mode="HTML",
        )

    async def _cmd_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /status command."""
        uptime = utc_now() - self._start_time
        hours = int(uptime.total_seconds() // 3600)
        minutes = int((uptime.total_seconds() % 3600) // 60)

        daily_stats = await position_manager.get_daily_stats()
        positions = await position_manager.get_open_positions()
        exposure = await position_manager.get_total_exposure()

        status = "ACTIVE" if not risk_manager.is_paused else "PAUSED"

        msg = f"""<b>BOT STATUS</b>

Status: {status}
Uptime: {hours}h {minutes}m
Open Positions: {len(positions)}
Total Exposure: {format_usd(exposure)}

<b>Today's Stats:</b>
Trades: {daily_stats.total_trades if daily_stats else 0}
Win/Loss: {daily_stats.winning_trades if daily_stats else 0}/{daily_stats.losing_trades if daily_stats else 0}
P&amp;L: {format_usd(daily_stats.total_pnl_usd if daily_stats else 0)}
"""
        await update.message.reply_text(msg, parse_mode="HTML")

    async def _cmd_positions(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /positions command."""
        positions = await position_manager.get_open_positions()

        if not positions:
            await update.message.reply_text("No open positions.")
            return

        msg = "<b>OPEN POSITIONS</b>\n\n"

        for p in positions:
            status = "+" if p.pnl_usd >= 0 else "-"
            msg += f"""<b>#{p.id}</b> {p.side} [{status}]
{p.market_question[:40]}...
Entry: {p.entry_price:.4f} -> {p.current_price:.4f}
Value: {format_usd(p.current_value_usd)}
P&amp;L: {format_usd(p.pnl_usd)} ({p.pnl_percent:+.1f}%)
"""

        await update.message.reply_text(msg, parse_mode="HTML")

    async def _cmd_balance(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /balance command."""
        exposure = await position_manager.get_total_exposure()
        remaining = config.risk.max_total_exposure_usd - exposure

        msg = f"""<b>BALANCE</b>

Total Exposure: {format_usd(exposure)}
Remaining: {format_usd(remaining)}
Max Allowed: {format_usd(config.risk.max_total_exposure_usd)}
"""
        await update.message.reply_text(msg, parse_mode="HTML")

    async def _cmd_pause(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /pause command."""
        risk_manager.pause()
        await update.message.reply_text("Trading PAUSED")

    async def _cmd_resume(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /resume command."""
        risk_manager.resume()
        await update.message.reply_text("Trading RESUMED")

    async def _cmd_history(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /history command."""
        trades = await position_manager.get_recent_trades(10)

        if not trades:
            await update.message.reply_text("No trade history.")
            return

        msg = "<b>RECENT TRADES</b>\n\n"

        for t in trades:
            result = "W" if t.pnl_usd >= 0 else "L"
            msg += f"{result} {t.side} | {format_usd(t.pnl_usd)} | {t.market_question[:30]}...\n"

        await update.message.reply_text(msg, parse_mode="HTML")

    async def _cmd_markets(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /markets command."""
        opportunities = scanner.opportunities[:5]

        if not opportunities:
            await update.message.reply_text("No opportunities being tracked.")
            return

        msg = "<b>TOP OPPORTUNITIES</b>\n\n"

        for o in opportunities:
            msg += f"""{o.side} @ {o.current_probability:.2f}
{o.market_question[:40]}...
Edge: {o.expected_edge:.2%} | Conviction: {o.conviction_score:.2f}
"""

        await update.message.reply_text(msg, parse_mode="HTML")

    async def _cmd_config(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /config command."""
        risk = config.risk
        strat = config.strategy

        msg = f"""<b>CONFIGURATION</b>

<b>Risk Limits:</b>
Max Position: {format_usd(risk.max_position_size_usd)}
Max Daily Loss: {format_usd(risk.max_daily_loss_usd)}
Max Exposure: {format_usd(risk.max_total_exposure_usd)}
Max Positions: {risk.max_positions}

<b>Strategy:</b>
Buy YES &lt; {strat.buy_yes_threshold:.0%}
Buy NO &gt; {strat.buy_no_threshold:.0%}
Take Profit: {strat.take_profit_multiplier}x
Stop Loss: {strat.stop_loss_percent:.0%}
"""
        await update.message.reply_text(msg, parse_mode="HTML")

    async def _cmd_close(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /close <position_id> command."""
        args = context.args

        if not args:
            await update.message.reply_text("Usage: /close &lt;position_id&gt;")
            return

        try:
            position_id = int(args[0])
        except ValueError:
            await update.message.reply_text("Invalid position ID")
            return

        success = await executor.close_position(position_id, reason="manual")

        if success:
            await update.message.reply_text(f"Position #{position_id} closed")
        else:
            await update.message.reply_text(f"Failed to close position #{position_id}")


# Global instance
telegram_bot = TelegramBot()
