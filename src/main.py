"""Main entry point and orchestration."""
import asyncio
import signal
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from src.client import polymarket_client
from src.positions import position_manager
from src.scanner import scanner
from src.executor import executor
from src.risk import risk_manager
from src.notifier import notifier
from src.strategy import strategy
from src.config import config
from src.dashboard import start_dashboard
from src.utils import logger, utc_now


class TradingBot:
    """Main trading bot orchestrator."""

    def __init__(self):
        self.scheduler = AsyncIOScheduler()
        self._running = False
        self._stock_enabled = False
        self._alpaca = None
        self._stock_tracker = None
        self._stock_executor = None

    async def start(self):
        """Initialize and start all components."""
        logger.info("Starting Polymarket Trading Bot")

        # Connect to services
        polymarket_client.connect()
        await position_manager.connect()
        await notifier.start()

        # Start web dashboard
        start_dashboard(port=8050)

        if not polymarket_client.connected:
            logger.warning(
                "Running in DRY RUN mode - no Polymarket connection. "
                "Update .env with real credentials to trade."
            )

        # Start stock copy-trading if configured
        if config.stock_strategy and config.alpaca and config.finnhub:
            try:
                from src.stocks.client import AlpacaClient
                from src.stocks.tracker import PoliticianTracker
                from src.stocks.executor import StockExecutor
                from src.dashboard import configure_stocks

                self._alpaca = AlpacaClient(config.alpaca)
                self._alpaca.connect()

                if self._alpaca.connected:
                    self._stock_tracker = PoliticianTracker(
                        config.finnhub.api_key,
                        list(config.stock_strategy.politicians),
                    )
                    await self._stock_tracker.start()

                    self._stock_executor = StockExecutor(self._alpaca, config.stock_strategy)
                    configure_stocks(self._stock_executor, self._stock_tracker)

                    self.scheduler.add_job(
                        self._scan_politician_trades,
                        "interval",
                        seconds=config.stock_strategy.scan_interval_seconds,
                        id="stock_scanner",
                    )
                    self.scheduler.add_job(
                        self._check_stock_positions,
                        "interval",
                        seconds=config.stock_strategy.position_check_seconds,
                        id="stock_position_checker",
                    )

                    self._stock_enabled = True
                    logger.info(
                        "Stock copy-trading enabled",
                        politicians=config.stock_strategy.politicians,
                        paper=config.operational.paper_trading,
                    )
            except Exception as e:
                logger.warning("Stock bot failed to start", error=str(e))

        # Live trading only — paper mode removed

        # Schedule jobs
        self.scheduler.add_job(
            self._scan_markets,
            "interval",
            seconds=config.operational.scan_interval_seconds,
            id="market_scanner",
        )

        self.scheduler.add_job(
            self._check_positions,
            "interval",
            seconds=config.operational.position_check_interval_seconds,
            id="position_checker",
        )

        self.scheduler.add_job(
            self._print_summary,
            "interval",
            seconds=120,  # Every 2 minutes
            id="summary_printer",
        )

        self.scheduler.add_job(
            self._sync_positions,
            "interval",
            minutes=10,
            id="position_sync",
        )

        self.scheduler.start()
        self._running = True

        logger.info("Bot started successfully")
        await notifier.send_message(
            f"Bot initialized!\n"
            f"Scan interval: {config.operational.scan_interval_seconds}s\n"
            f"Position check: {config.operational.position_check_interval_seconds}s"
        )

        # Run initial scan
        await self._scan_markets()

    async def _scan_markets(self):
        """Scheduled market scanning job."""
        if not self._running:
            return

        try:
            opportunities = await scanner.scan()

            # Execute top opportunities if trading is active
            logger.info("Scan returned", count=len(opportunities), paused=risk_manager.is_paused)

            if opportunities and not risk_manager.is_paused:
                positions = await position_manager.get_open_positions()
                recent_trades = await position_manager.get_recent_trades(50)
                skip_markets = {p.market_id for p in positions}
                # Add 4-hour cooldown for recently traded markets
                # Also skip trades with null exit_time (old PHANTOM entries)
                from datetime import timedelta
                cooldown = utc_now() - timedelta(hours=4)
                for t in recent_trades:
                    if t.exit_time is None or t.exit_time > cooldown:
                        skip_markets.add(t.market_id)

                logger.info("Skip markets", count=len(skip_markets))

                placed = 0
                for opp in opportunities[:20]:  # Try top 20, skip cooldown markets
                    if opp.market_id in skip_markets:
                        logger.debug("Skipping cooldown market", market=opp.market_question[:40])
                        continue
                    if placed >= 3:  # Max 3 new bets per scan
                        break
                    logger.info("Attempting trade", market=opp.market_question[:50], side=opp.side, size=opp.suggested_size_usd)

                    position_id = await executor.execute_opportunity(opp)
                    if position_id:
                        skip_markets.add(opp.market_id)
                        placed += 1
                        await notifier.send_trade_alert(
                            action="OPEN",
                            market=opp.market_question,
                            side=opp.side,
                            size_usd=opp.suggested_size_usd,
                            price=opp.current_probability,
                        )

                if placed:
                    logger.info("Placed new bets", count=placed)

        except Exception as e:
            logger.error("Market scan job failed", error=str(e))
            await notifier.send_error_alert(f"Scan failed: {str(e)}")

    async def _scan_politician_trades(self):
        """Scan for new politician trades and insider buys."""
        if not self._running or not self._stock_tracker:
            return
        try:
            # Politician trades
            new_trades = await self._stock_tracker.scan()
            for trade in new_trades:
                pos_id = await self._stock_executor.execute_trade(trade)
                if pos_id:
                    await notifier.send_message(
                        f"Copied {trade.representative}: BUY {trade.symbol} "
                        f"(${trade.amount_low}-${trade.amount_high})"
                    )

            # Insider purchases — auto-copy the biggest ones
            new_insider = await self._stock_tracker.scan_insider_buys()
            if new_insider:
                logger.info("Insider purchases detected", count=len(new_insider))
                # Sort by value, copy top 3 biggest insider buys
                big_buys = sorted(new_insider, key=lambda x: x.value_usd, reverse=True)[:3]
                for buy in big_buys:
                    from src.stocks.tracker import CongressionalTrade
                    # Convert insider buy to a trade the executor can handle
                    trade = CongressionalTrade(
                        symbol=buy.symbol,
                        representative=f"Insider: {buy.name}",
                        transaction_type="purchase",
                        amount_low=min(buy.value_usd, 500),
                        amount_high=buy.value_usd,
                        transaction_date=buy.transaction_date,
                        disclosure_date=buy.filing_date,
                    )
                    pos_id = await self._stock_executor.execute_trade(trade)
                    if pos_id:
                        await notifier.send_message(
                            f"Copied insider: {buy.name} bought {buy.shares:,} shares of {buy.symbol} "
                            f"(${buy.value_usd:,.0f})"
                        )
        except Exception as e:
            logger.error("Smart money scan failed", error=str(e))

    async def _check_stock_positions(self):
        """Check stock positions for exits."""
        if not self._running or not self._stock_executor:
            return
        try:
            await self._stock_executor.check_positions()
        except Exception as e:
            logger.error("Stock position check failed", error=str(e))

    async def _sync_positions(self):
        """Cross-check DB open positions against actual token balances."""
        if not self._running or not polymarket_client.connected:
            return
        try:
            positions = await position_manager.get_open_positions()
            for position in positions:
                try:
                    balance = await polymarket_client.get_token_balance(position.token_id)
                    if balance is not None and balance < 0.001:
                        logger.warning(
                            "Position has 0 token balance — marking as PHANTOM",
                            position_id=position.id,
                            market=position.market_question[:50],
                        )
                        await position_manager.close_position(
                            position_id=position.id,
                            exit_price=position.entry_price,
                            status="PHANTOM",
                        )
                    elif balance is not None:
                        logger.info(
                            "Position verified",
                            position_id=position.id,
                            token_balance=round(balance, 4),
                        )
                except Exception as e:
                    logger.error(
                        "Could not verify position",
                        position_id=position.id,
                        error=str(e),
                    )
        except Exception as e:
            logger.error("Position sync failed", error=str(e))

    async def _print_summary(self):
        """Print trading summary."""
        if not self._running:
            return
        try:
            await executor.print_summary()
        except Exception:
            pass

    async def _check_positions(self):
        """Scheduled position monitoring job."""
        if not self._running:
            return

        try:
            await executor.check_positions()
        except Exception as e:
            logger.error("Position check job failed", error=str(e))

    async def shutdown(self):
        """Graceful shutdown."""
        if not self._running:
            return
        logger.info("Shutting down...")
        self._running = False

        # Cancel all pending orders
        try:
            await executor.cancel_all_pending()
        except Exception:
            pass

        # Stop scheduler
        try:
            if self.scheduler.running:
                self.scheduler.shutdown(wait=False)
        except Exception:
            pass

        # Stop services
        await notifier.stop()
        await position_manager.close()

        logger.info("Shutdown complete")


async def main():
    """Main entry point."""
    bot = TradingBot()

    # Handle shutdown signals
    loop = asyncio.get_event_loop()

    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(
            sig,
            lambda: asyncio.create_task(bot.shutdown()),
        )

    try:
        await bot.start()

        # Keep running
        while bot._running:
            await asyncio.sleep(1)

    except KeyboardInterrupt:
        pass
    finally:
        await bot.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
