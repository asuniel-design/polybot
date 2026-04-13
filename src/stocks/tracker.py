"""Smart money tracker: Politicians + Corporate Insiders via Finnhub."""
import json
import asyncio
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Set, Dict, Any
import finnhub
from src.config import config
from src.utils import logger, utc_now

# Top traded tickers to monitor
WATCHLIST = [
    "AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "META", "TSLA", "JPM",
    "V", "MA", "JNJ", "UNH", "PG", "HD", "DIS", "NFLX", "PYPL",
    "CRM", "AMD", "INTC", "BA", "GS", "MS", "C", "WFC", "BAC",
    "XOM", "CVX", "PFE", "MRNA", "LLY", "ABBV", "MRK", "TMO",
    "COST", "WMT", "TGT", "LOW", "SBUX", "MCD", "NKE", "ABNB",
    "UBER", "SQ", "COIN", "PLTR", "SNOW", "NET", "CRWD", "ZS",
]


@dataclass
class CongressionalTrade:
    symbol: str
    representative: str
    transaction_type: str
    amount_low: float
    amount_high: float
    transaction_date: str
    disclosure_date: str


@dataclass
class InsiderTrade:
    symbol: str
    name: str
    shares: int
    price: float
    value_usd: float
    transaction_date: str
    filing_date: str
    transaction_code: str  # P=Purchase, S=Sale

    @property
    def is_purchase(self) -> bool:
        return self.transaction_code == "P"


class SmartMoneyTracker:
    """Tracks politician trades + corporate insider purchases via Finnhub."""

    def __init__(self, api_key: str, politicians: List[str]):
        self._api_key = api_key
        self._politicians = [p.lower() for p in politicians]
        self._client = None
        self._seen_file = Path(config.operational.data_dir) / "seen_stock_trades.json"
        self._seen: Set[str] = set()
        self._recent_politician_trades: List[CongressionalTrade] = []
        self._recent_insider_buys: List[InsiderTrade] = []
        self._last_scan_time: str = "Never"

    @property
    def recent_trades(self) -> List[CongressionalTrade]:
        return self._recent_politician_trades

    @property
    def recent_insider_buys(self) -> List[InsiderTrade]:
        return self._recent_insider_buys

    @property
    def last_scan_time(self) -> str:
        return self._last_scan_time

    async def start(self):
        self._client = finnhub.Client(api_key=self._api_key)
        self._load_seen()
        logger.info("Smart money tracker started", politicians=self._politicians, watchlist=len(WATCHLIST))

    async def stop(self):
        self._save_seen()

    async def scan(self) -> List[CongressionalTrade]:
        """Scan for new politician trades. Returns only new purchases."""
        if not self._client:
            return []

        new_trades = []
        logger.info("Scanning politician trades", symbols=len(WATCHLIST))

        for symbol in WATCHLIST:
            try:
                data = await asyncio.to_thread(
                    self._client.stock_congressional_trading, symbol=symbol
                )

                if not data:
                    continue

                for trade in data:
                    rep_name = trade.get("name", "").lower()

                    if not any(p in rep_name for p in self._politicians):
                        continue

                    tx_type = trade.get("transactionType", "").lower()
                    if "purchase" not in tx_type:
                        continue

                    tx_date = trade.get("transactionDate", "")
                    key = f"pol|{rep_name}|{symbol}|{tx_date}"

                    if key in self._seen:
                        continue

                    amount = trade.get("amountFrom", 0) or 0
                    amount_high = trade.get("amountTo", 0) or amount

                    ct = CongressionalTrade(
                        symbol=symbol,
                        representative=trade.get("name", "Unknown"),
                        transaction_type=tx_type,
                        amount_low=float(amount),
                        amount_high=float(amount_high),
                        transaction_date=tx_date,
                        disclosure_date=trade.get("disclosureDate", ""),
                    )

                    new_trades.append(ct)
                    self._seen.add(key)
                    self._recent_politician_trades.append(ct)

                await asyncio.sleep(0.1)

            except Exception as e:
                logger.debug("Finnhub politician scan error", symbol=symbol, error=str(e))
                continue

        self._recent_politician_trades = self._recent_politician_trades[-50:]
        self._save_seen()
        self._last_scan_time = utc_now().strftime("%H:%M:%S UTC")

        if new_trades:
            logger.info("New politician trades found", count=len(new_trades))

        return new_trades

    async def scan_insider_buys(self) -> List[InsiderTrade]:
        """Scan for corporate insider purchases across watchlist."""
        if not self._client:
            return []

        new_buys = []
        cutoff = (utc_now() - timedelta(days=90)).strftime("%Y-%m-%d")
        logger.info("Scanning insider purchases", symbols=len(WATCHLIST))

        for symbol in WATCHLIST:
            try:
                data = await asyncio.to_thread(
                    self._client.stock_insider_transactions, symbol
                )

                if not data or "data" not in data:
                    continue

                for tx in data["data"]:
                    # Only purchases (code P)
                    if tx.get("transactionCode") != "P":
                        continue

                    # Only recent
                    tx_date = tx.get("transactionDate", "")
                    if tx_date < cutoff:
                        continue

                    # Skip derivative transactions
                    if tx.get("isDerivative", False):
                        continue

                    key = f"insider|{tx.get('name','').lower()}|{symbol}|{tx_date}"
                    if key in self._seen:
                        continue

                    shares = abs(int(tx.get("change", 0) or tx.get("share", 0)))
                    price = float(tx.get("transactionPrice", 0) or 0)
                    value = shares * price

                    if shares == 0 or price == 0:
                        continue

                    it = InsiderTrade(
                        symbol=symbol,
                        name=tx.get("name", "Unknown"),
                        shares=shares,
                        price=price,
                        value_usd=value,
                        transaction_date=tx_date,
                        filing_date=tx.get("filingDate", ""),
                        transaction_code="P",
                    )

                    new_buys.append(it)
                    self._seen.add(key)
                    self._recent_insider_buys.append(it)

                await asyncio.sleep(0.1)

            except Exception as e:
                logger.debug("Finnhub insider scan error", symbol=symbol, error=str(e))
                continue

        # Sort by value (biggest purchases first)
        self._recent_insider_buys.sort(key=lambda x: x.value_usd, reverse=True)
        self._recent_insider_buys = self._recent_insider_buys[-100:]
        self._save_seen()

        if new_buys:
            logger.info("New insider purchases found", count=len(new_buys))
            for b in new_buys[:5]:
                logger.info(
                    "Insider purchase",
                    name=b.name,
                    symbol=b.symbol,
                    shares=b.shares,
                    value=f"${b.value_usd:,.0f}",
                    date=b.transaction_date,
                )

        return new_buys

    def _load_seen(self):
        try:
            if self._seen_file.exists():
                data = json.loads(self._seen_file.read_text())
                self._seen = set(data)
                logger.info("Loaded seen trades", count=len(self._seen))
        except Exception:
            self._seen = set()

    def _save_seen(self):
        try:
            self._seen_file.parent.mkdir(parents=True, exist_ok=True)
            self._seen_file.write_text(json.dumps(list(self._seen)))
        except Exception as e:
            logger.warning("Failed to save seen trades", error=str(e))


# Keep backward compatibility
PoliticianTracker = SmartMoneyTracker
