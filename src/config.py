"""Configuration loader with validation."""
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple
from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class PolymarketConfig:
    api_key: str
    api_secret: str
    api_passphrase: str
    wallet_private_key: str
    wallet_address: str
    chain_id: int = 137


@dataclass(frozen=True)
class DiscordConfig:
    webhook_url: str


@dataclass(frozen=True)
class RiskConfig:
    max_position_size_usd: float = 50.0
    max_daily_loss_usd: float = 100.0
    max_total_exposure_usd: float = 500.0
    max_positions: int = 10
    min_liquidity_usd: float = 1000.0


@dataclass(frozen=True)
class StrategyConfig:
    buy_yes_threshold: float = 0.30
    buy_no_threshold: float = 0.70
    min_conviction: float = 0.6
    kelly_fraction_cap: float = 0.05
    take_profit_percent: float = 10.0
    stop_loss_percent: float = 25.0
    trailing_stop_percent: float = 5.0  # Trail behind peak by this %
    stale_position_hours: int = 24  # Close positions older than this
    stale_pnl_threshold: float = 5.0  # Only close stale if |P&L| < this %
    min_volume_24h_usd: float = 5000.0  # Minimum 24h volume to trade


@dataclass(frozen=True)
class OperationalConfig:
    scan_interval_seconds: int = 60
    position_check_interval_seconds: int = 30
    paper_trading: bool = True
    log_level: str = "INFO"
    data_dir: Path = Path("data")
    logs_dir: Path = Path("logs")


@dataclass(frozen=True)
class AlpacaConfig:
    api_key: str
    api_secret: str
    paper: bool = True

    @property
    def base_url(self) -> str:
        return "https://paper-api.alpaca.markets" if self.paper else "https://api.alpaca.markets"


@dataclass(frozen=True)
class FinnhubConfig:
    api_key: str


@dataclass(frozen=True)
class StockStrategyConfig:
    politicians: Tuple[str, ...] = ("McCaul", "Pelosi")
    max_position_usd: float = 500.0
    max_total_exposure_usd: float = 5000.0
    max_positions: int = 10
    take_profit_percent: float = 15.0
    stop_loss_percent: float = 10.0
    scan_interval_seconds: int = 3600
    position_check_seconds: int = 60


@dataclass(frozen=True)
class WalletConfig:
    deposited_usd: float = 96.40
    moonpay_fees: float = 6.70
    crypto_received: float = 78.43
    total_paid: float = 96.40
    swap_gas_fees: float = 8.00


@dataclass(frozen=True)
class Config:
    polymarket: PolymarketConfig
    discord: DiscordConfig
    risk: RiskConfig
    strategy: StrategyConfig
    operational: OperationalConfig
    wallet: WalletConfig = WalletConfig()
    alpaca: Optional[AlpacaConfig] = None
    finnhub: Optional[FinnhubConfig] = None
    stock_strategy: Optional[StockStrategyConfig] = None


def load_config() -> Config:
    """Load and validate configuration from environment."""

    def _get_required(key: str) -> str:
        value = os.getenv(key)
        if not value:
            raise ValueError(f"Missing required environment variable: {key}")
        return value

    def _get_float(key: str, default: float) -> float:
        return float(os.getenv(key, default))

    def _get_int(key: str, default: int) -> int:
        return int(os.getenv(key, default))

    # Stock trading config (optional)
    alpaca_cfg = None
    finnhub_cfg = None
    stock_cfg = None

    stock_enabled = os.getenv("STOCK_ENABLED", "false").lower() in ("true", "1", "yes")
    alpaca_key = os.getenv("ALPACA_API_KEY", "")
    finnhub_key = os.getenv("FINNHUB_API_KEY", "")

    if stock_enabled and alpaca_key and finnhub_key:
        alpaca_cfg = AlpacaConfig(
            api_key=alpaca_key,
            api_secret=os.getenv("ALPACA_API_SECRET", ""),
            paper=os.getenv("ALPACA_PAPER", "true").lower() in ("true", "1", "yes"),
        )
        finnhub_cfg = FinnhubConfig(api_key=finnhub_key)
        politicians = tuple(
            p.strip() for p in os.getenv("STOCK_POLITICIANS", "McCaul,Pelosi").split(",")
        )
        stock_cfg = StockStrategyConfig(
            politicians=politicians,
            max_position_usd=_get_float("STOCK_MAX_POSITION_USD", 500.0),
            max_total_exposure_usd=_get_float("STOCK_MAX_TOTAL_EXPOSURE_USD", 5000.0),
            max_positions=_get_int("STOCK_MAX_POSITIONS", 10),
            take_profit_percent=_get_float("STOCK_TAKE_PROFIT_PERCENT", 15.0),
            stop_loss_percent=_get_float("STOCK_STOP_LOSS_PERCENT", 10.0),
            scan_interval_seconds=_get_int("STOCK_SCAN_INTERVAL_SECONDS", 3600),
            position_check_seconds=_get_int("STOCK_POSITION_CHECK_SECONDS", 60),
        )

    wallet_cfg = WalletConfig(
        deposited_usd=_get_float("DEPOSITED_USD", 96.40),
        moonpay_fees=_get_float("MOONPAY_FEES", 6.70),
        crypto_received=_get_float("CRYPTO_RECEIVED", 78.43),
        total_paid=_get_float("TOTAL_PAID", 96.40),
        swap_gas_fees=_get_float("SWAP_GAS_FEES", 8.00),
    )

    return Config(
        polymarket=PolymarketConfig(
            api_key=_get_required("POLYMARKET_API_KEY"),
            api_secret=_get_required("POLYMARKET_API_SECRET"),
            api_passphrase=os.getenv("POLYMARKET_API_PASSPHRASE", ""),
            wallet_private_key=_get_required("POLYMARKET_WALLET_PRIVATE_KEY"),
            wallet_address=_get_required("POLYMARKET_WALLET_ADDRESS"),
            chain_id=_get_int("CHAIN_ID", 137),
        ),
        discord=DiscordConfig(
            webhook_url=os.getenv("DISCORD_WEBHOOK_URL", ""),
        ),
        risk=RiskConfig(
            max_position_size_usd=_get_float("MAX_POSITION_SIZE_USD", 50.0),
            max_daily_loss_usd=_get_float("MAX_DAILY_LOSS_USD", 100.0),
            max_total_exposure_usd=_get_float("MAX_TOTAL_EXPOSURE_USD", 500.0),
            max_positions=_get_int("MAX_POSITIONS", 10),
            min_liquidity_usd=_get_float("MIN_LIQUIDITY_USD", 1000.0),
        ),
        strategy=StrategyConfig(
            buy_yes_threshold=_get_float("BUY_YES_THRESHOLD", 0.30),
            buy_no_threshold=_get_float("BUY_NO_THRESHOLD", 0.70),
            min_conviction=_get_float("MIN_CONVICTION", 0.6),
            kelly_fraction_cap=_get_float("KELLY_FRACTION_CAP", 0.05),
            take_profit_percent=_get_float("TAKE_PROFIT_PERCENT", 10.0),
            stop_loss_percent=_get_float("STOP_LOSS_PERCENT", 25.0),
            trailing_stop_percent=_get_float("TRAILING_STOP_PERCENT", 5.0),
            stale_position_hours=_get_int("STALE_POSITION_HOURS", 24),
            stale_pnl_threshold=_get_float("STALE_PNL_THRESHOLD", 5.0),
            min_volume_24h_usd=_get_float("MIN_VOLUME_24H_USD", 5000.0),
        ),
        operational=OperationalConfig(
            scan_interval_seconds=_get_int("SCAN_INTERVAL_SECONDS", 60),
            position_check_interval_seconds=_get_int("POSITION_CHECK_INTERVAL_SECONDS", 30),
            paper_trading=os.getenv("PAPER_TRADING", "true").lower() in ("true", "1", "yes"),
            log_level=os.getenv("LOG_LEVEL", "INFO"),
        ),
        wallet=wallet_cfg,
        alpaca=alpaca_cfg,
        finnhub=finnhub_cfg,
        stock_strategy=stock_cfg,
    )


# Global config instance
config = load_config()
