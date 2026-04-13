"""Discord webhook notifier."""
import httpx
from typing import Optional
from src.config import config
from src.utils import logger, format_usd, utc_now


class DiscordNotifier:
    """Sends alerts to a Discord channel via webhook."""

    def __init__(self):
        self.webhook_url = config.discord.webhook_url
        self._enabled = False
        self._client: Optional[httpx.AsyncClient] = None
        self._start_time = utc_now()

    @property
    def enabled(self) -> bool:
        return self._enabled

    async def start(self):
        """Initialize the notifier."""
        if not self.webhook_url or self.webhook_url == "placeholder":
            logger.warning("Discord notifier disabled - no webhook URL configured")
            return

        self._client = httpx.AsyncClient(timeout=10)
        self._enabled = True
        logger.info("Discord notifier started")
        await self.send_message("Polymarket Bot started!")

    async def stop(self):
        """Shut down the notifier."""
        if self._enabled:
            await self.send_message("Polymarket Bot shutting down...")
        if self._client:
            await self._client.aclose()
            self._client = None
        self._enabled = False

    async def send_message(self, text: str):
        """Send a message to Discord."""
        if not self._enabled or not self._client:
            logger.info("Discord (disabled)", message=text[:80])
            return

        try:
            payload = {"content": text}
            resp = await self._client.post(self.webhook_url, json=payload)
            if resp.status_code not in (200, 204):
                logger.warning("Discord send failed", status=resp.status_code)
        except Exception as e:
            logger.warning("Discord send error", error=str(e))

    async def send_trade_alert(
        self,
        action: str,
        market: str,
        side: str,
        size_usd: float,
        price: float,
        pnl_usd: float = 0,
    ):
        """Send a trade alert embed."""
        if not self._enabled or not self._client:
            logger.info("Discord (disabled)", action=action, market=market[:40])
            return

        color = 0x00FF00 if action == "OPEN" else (0xFF0000 if pnl_usd < 0 else 0xFFD700)

        embed = {
            "title": f"{action} POSITION",
            "color": color,
            "fields": [
                {"name": "Market", "value": market[:60], "inline": False},
                {"name": "Side", "value": side, "inline": True},
                {"name": "Size", "value": format_usd(size_usd), "inline": True},
                {"name": "Price", "value": f"{price:.4f}", "inline": True},
            ],
        }

        if pnl_usd != 0:
            embed["fields"].append({"name": "P&L", "value": format_usd(pnl_usd), "inline": True})

        try:
            payload = {"embeds": [embed]}
            resp = await self._client.post(self.webhook_url, json=payload)
            if resp.status_code not in (200, 204):
                logger.warning("Discord trade alert failed", status=resp.status_code)
        except Exception as e:
            logger.warning("Discord trade alert error", error=str(e))

    async def send_error_alert(self, error: str):
        """Send an error alert."""
        await self.send_message(f"**ERROR:** {error}")

    async def send_status(
        self,
        is_paused: bool,
        open_positions: int,
        exposure_usd: float,
        daily_pnl: float,
        daily_trades: int,
        win_count: int,
        loss_count: int,
    ):
        """Send a status summary embed."""
        if not self._enabled or not self._client:
            return

        uptime = utc_now() - self._start_time
        hours = int(uptime.total_seconds() // 3600)
        minutes = int((uptime.total_seconds() % 3600) // 60)

        status_text = "ACTIVE" if not is_paused else "PAUSED"
        color = 0x00FF00 if not is_paused else 0xFF0000

        embed = {
            "title": "BOT STATUS",
            "color": color,
            "fields": [
                {"name": "Status", "value": status_text, "inline": True},
                {"name": "Uptime", "value": f"{hours}h {minutes}m", "inline": True},
                {"name": "Open Positions", "value": str(open_positions), "inline": True},
                {"name": "Exposure", "value": format_usd(exposure_usd), "inline": True},
                {"name": "Daily P&L", "value": format_usd(daily_pnl), "inline": True},
                {"name": "Win/Loss", "value": f"{win_count}/{loss_count} ({daily_trades} total)", "inline": True},
            ],
        }

        try:
            payload = {"embeds": [embed]}
            await self._client.post(self.webhook_url, json=payload)
        except Exception as e:
            logger.warning("Discord status send error", error=str(e))


# Global instance
notifier = DiscordNotifier()
