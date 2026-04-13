"""Alpaca brokerage client wrapper."""
import asyncio
from typing import Optional, Dict
from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest
from alpaca.trading.enums import OrderSide, TimeInForce
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockLatestTradeRequest
from src.config import AlpacaConfig
from src.utils import logger


class AlpacaClient:
    """Wrapper around alpaca-py with async support."""

    def __init__(self, config: AlpacaConfig):
        self._config = config
        self._trading: Optional[TradingClient] = None
        self._data: Optional[StockHistoricalDataClient] = None
        self._connected = False

    @property
    def connected(self) -> bool:
        return self._connected

    def connect(self) -> "AlpacaClient":
        """Initialize Alpaca clients."""
        try:
            self._trading = TradingClient(
                api_key=self._config.api_key,
                secret_key=self._config.api_secret,
                paper=self._config.paper,
            )
            self._data = StockHistoricalDataClient(
                api_key=self._config.api_key,
                secret_key=self._config.api_secret,
            )
            # Test connection
            account = self._trading.get_account()
            self._connected = True
            logger.info(
                "Alpaca connected",
                paper=self._config.paper,
                equity=str(account.equity),
                buying_power=str(account.buying_power),
            )
        except Exception as e:
            logger.error("Alpaca connection failed", error=str(e))
            self._connected = False
        return self

    async def get_account(self) -> Dict:
        """Get account info."""
        account = await asyncio.to_thread(self._trading.get_account)
        return {
            "equity": float(account.equity),
            "buying_power": float(account.buying_power),
            "cash": float(account.cash),
        }

    async def get_price(self, symbol: str) -> Optional[float]:
        """Get latest trade price for a symbol."""
        try:
            request = StockLatestTradeRequest(symbol_or_symbols=symbol)
            trades = await asyncio.to_thread(self._data.get_stock_latest_trade, request)
            if symbol in trades:
                return float(trades[symbol].price)
            return None
        except Exception as e:
            logger.warning("Failed to get stock price", symbol=symbol, error=str(e))
            return None

    async def get_prices(self, symbols: list) -> Dict[str, float]:
        """Get latest prices for multiple symbols."""
        prices = {}
        for symbol in symbols:
            price = await self.get_price(symbol)
            if price is not None:
                prices[symbol] = price
        return prices

    async def buy_market(self, symbol: str, qty: float) -> Optional[str]:
        """Submit a market buy order. Returns order ID."""
        try:
            order_req = MarketOrderRequest(
                symbol=symbol,
                qty=qty,
                side=OrderSide.BUY,
                time_in_force=TimeInForce.DAY,
            )
            order = await asyncio.to_thread(self._trading.submit_order, order_req)
            logger.info("Stock order placed", symbol=symbol, qty=qty, order_id=str(order.id))
            return str(order.id)
        except Exception as e:
            logger.error("Stock order failed", symbol=symbol, error=str(e))
            return None

    async def sell_market(self, symbol: str, qty: float) -> Optional[str]:
        """Submit a market sell order."""
        try:
            order_req = MarketOrderRequest(
                symbol=symbol,
                qty=qty,
                side=OrderSide.SELL,
                time_in_force=TimeInForce.DAY,
            )
            order = await asyncio.to_thread(self._trading.submit_order, order_req)
            logger.info("Stock sell order placed", symbol=symbol, qty=qty, order_id=str(order.id))
            return str(order.id)
        except Exception as e:
            logger.error("Stock sell failed", symbol=symbol, error=str(e))
            return None
