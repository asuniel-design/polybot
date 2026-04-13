"""Utility helpers."""
from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN


def utc_now() -> datetime:
    """Get current UTC time."""
    return datetime.now(timezone.utc)


def format_usd(amount: float) -> str:
    """Format amount as USD string."""
    return f"${amount:,.2f}"


def truncate_decimal(value: float, decimals: int = 6) -> Decimal:
    """Truncate to specified decimal places."""
    d = Decimal(str(value))
    return d.quantize(Decimal(10) ** -decimals, rounding=ROUND_DOWN)


def calculate_pnl_percent(entry_price: float, current_price: float, side: str) -> float:
    """Calculate P&L percentage."""
    if entry_price == 0:
        return 0.0
    if side.upper() == "YES":
        return ((current_price - entry_price) / entry_price) * 100
    else:
        return ((entry_price - current_price) / entry_price) * 100
