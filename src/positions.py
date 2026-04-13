"""Position tracking with SQLite persistence."""
import aiosqlite
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import List, Optional
from src.config import config
from src.utils import logger, utc_now


@dataclass
class Position:
    id: Optional[int]
    market_id: str
    market_question: str
    token_id: str
    side: str  # YES or NO
    entry_price: float
    size: float
    entry_value_usd: float
    current_price: float
    current_value_usd: float
    pnl_usd: float
    pnl_percent: float
    peak_pnl_percent: float
    status: str  # OPEN, CLOSED, STOPPED
    entry_time: datetime
    exit_time: Optional[datetime]
    exit_price: Optional[float]
    order_id: Optional[str]
    bot_type: str = "polymarket"


@dataclass
class DailyStats:
    date: str
    total_trades: int
    winning_trades: int
    losing_trades: int
    total_pnl_usd: float
    max_drawdown_usd: float


class PositionManager:
    """SQLite-backed position and trade tracking."""

    def __init__(self, db_path: Path = None):
        self.db_path = db_path or config.operational.data_dir / "positions.db"
        self._db: Optional[aiosqlite.Connection] = None

    async def connect(self):
        """Initialize database connection and schema."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(self.db_path)
        await self._create_tables()
        logger.info("Position database connected", path=str(self.db_path))

    async def _create_tables(self):
        """Create required tables if they don't exist."""
        await self._db.executescript("""
            CREATE TABLE IF NOT EXISTS positions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                market_id TEXT NOT NULL,
                market_question TEXT NOT NULL,
                token_id TEXT NOT NULL,
                side TEXT NOT NULL,
                entry_price REAL NOT NULL,
                size REAL NOT NULL,
                entry_value_usd REAL NOT NULL,
                current_price REAL DEFAULT 0,
                current_value_usd REAL DEFAULT 0,
                pnl_usd REAL DEFAULT 0,
                pnl_percent REAL DEFAULT 0,
                peak_pnl_percent REAL DEFAULT 0,
                status TEXT DEFAULT 'OPEN',
                entry_time TEXT NOT NULL,
                exit_time TEXT,
                exit_price REAL,
                order_id TEXT,
                bot_type TEXT DEFAULT 'polymarket',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS daily_stats (
                date TEXT PRIMARY KEY,
                total_trades INTEGER DEFAULT 0,
                winning_trades INTEGER DEFAULT 0,
                losing_trades INTEGER DEFAULT 0,
                total_pnl_usd REAL DEFAULT 0,
                max_drawdown_usd REAL DEFAULT 0
            );

            CREATE INDEX IF NOT EXISTS idx_positions_status ON positions(status);
            CREATE INDEX IF NOT EXISTS idx_positions_market ON positions(market_id);
            CREATE INDEX IF NOT EXISTS idx_positions_bot_type ON positions(bot_type);
        """)
        await self._db.commit()

        # Migrate: add bot_type column if missing
        try:
            await self._db.execute(
                "ALTER TABLE positions ADD COLUMN bot_type TEXT DEFAULT 'polymarket'"
            )
            await self._db.commit()
        except Exception:
            pass  # Column already exists

    async def add_position(self, position: Position) -> int:
        """Add a new position and return its ID."""
        cursor = await self._db.execute(
            """
            INSERT INTO positions (
                market_id, market_question, token_id, side, entry_price, size,
                entry_value_usd, current_price, current_value_usd, status,
                entry_time, order_id, bot_type
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                position.market_id,
                position.market_question,
                position.token_id,
                position.side,
                position.entry_price,
                position.size,
                position.entry_value_usd,
                position.entry_price,
                position.entry_value_usd,
                "OPEN",
                position.entry_time.isoformat(),
                position.order_id,
                position.bot_type,
            ),
        )
        await self._db.commit()
        position_id = cursor.lastrowid
        logger.info("Position added", position_id=position_id, market=position.market_question[:50])
        return position_id

    async def update_position_price(self, position_id: int, current_price: float):
        """Update current price and P&L for a position."""
        cursor = await self._db.execute(
            "SELECT entry_price, size, side FROM positions WHERE id = ?",
            (position_id,),
        )
        row = await cursor.fetchone()
        if not row:
            return

        entry_price, size, side = row
        current_value = current_price * size
        entry_value = entry_price * size

        if side == "YES":
            pnl_usd = current_value - entry_value
        else:
            pnl_usd = entry_value - current_value

        pnl_percent = (pnl_usd / entry_value * 100) if entry_value > 0 else 0

        await self._db.execute(
            """
            UPDATE positions SET
                current_price = ?,
                current_value_usd = ?,
                pnl_usd = ?,
                pnl_percent = ?,
                peak_pnl_percent = MAX(COALESCE(peak_pnl_percent, 0), ?)
            WHERE id = ?
            """,
            (current_price, current_value, pnl_usd, pnl_percent, pnl_percent, position_id),
        )
        await self._db.commit()

    async def close_position(
        self,
        position_id: int,
        exit_price: float,
        status: str = "CLOSED",
    ):
        """Close a position with final P&L."""
        cursor = await self._db.execute(
            "SELECT entry_price, size, side, entry_value_usd FROM positions WHERE id = ?",
            (position_id,),
        )
        row = await cursor.fetchone()
        if not row:
            return

        entry_price, size, side, entry_value = row
        exit_value = exit_price * size

        if side == "YES":
            pnl_usd = exit_value - entry_value
        else:
            pnl_usd = entry_value - exit_value

        pnl_percent = (pnl_usd / entry_value * 100) if entry_value > 0 else 0

        await self._db.execute(
            """
            UPDATE positions SET
                current_price = ?,
                current_value_usd = ?,
                pnl_usd = ?,
                pnl_percent = ?,
                status = ?,
                exit_time = ?,
                exit_price = ?
            WHERE id = ?
            """,
            (
                exit_price,
                exit_value,
                pnl_usd,
                pnl_percent,
                status,
                utc_now().isoformat(),
                exit_price,
                position_id,
            ),
        )
        await self._db.commit()

        # Update daily stats
        await self._update_daily_stats(pnl_usd)

        logger.info(
            "Position closed",
            position_id=position_id,
            status=status,
            pnl_usd=pnl_usd,
        )

    async def _update_daily_stats(self, pnl_usd: float):
        """Update daily statistics."""
        today = utc_now().date().isoformat()

        await self._db.execute(
            """
            INSERT INTO daily_stats (date, total_trades, winning_trades, losing_trades, total_pnl_usd)
            VALUES (?, 1, ?, ?, ?)
            ON CONFLICT(date) DO UPDATE SET
                total_trades = total_trades + 1,
                winning_trades = winning_trades + ?,
                losing_trades = losing_trades + ?,
                total_pnl_usd = total_pnl_usd + ?
            """,
            (
                today,
                1 if pnl_usd > 0 else 0,
                1 if pnl_usd <= 0 else 0,
                pnl_usd,
                1 if pnl_usd > 0 else 0,
                1 if pnl_usd <= 0 else 0,
                pnl_usd,
            ),
        )
        await self._db.commit()

    async def _ensure_db(self):
        """Ensure database connection is open."""
        if self._db is None:
            await self.connect()

    async def get_total_realized_pnl(self) -> float:
        """Sum of pnl_usd for all CLOSED/STOPPED positions (excludes PHANTOM)."""
        await self._ensure_db()
        cursor = await self._db.execute(
            "SELECT COALESCE(SUM(pnl_usd), 0) FROM positions WHERE status IN ('CLOSED', 'STOPPED')"
        )
        row = await cursor.fetchone()
        return row[0] if row else 0.0

    async def get_open_positions(self) -> List[Position]:
        """Get all open positions."""
        cursor = await self._db.execute(
            "SELECT * FROM positions WHERE status = 'OPEN' ORDER BY entry_time DESC"
        )
        rows = await cursor.fetchall()
        columns = [desc[0] for desc in cursor.description]
        return [self._row_to_position(dict(zip(columns, row))) for row in rows]

    async def get_position(self, position_id: int) -> Optional[Position]:
        """Get a specific position."""
        cursor = await self._db.execute(
            "SELECT * FROM positions WHERE id = ?", (position_id,)
        )
        row = await cursor.fetchone()
        if not row:
            return None
        columns = [desc[0] for desc in cursor.description]
        return self._row_to_position(dict(zip(columns, row)))

    async def get_recent_trades(self, limit: int = 10) -> List[Position]:
        """Get recent closed trades (includes PHANTOM to prevent re-entry)."""
        cursor = await self._db.execute(
            """
            SELECT * FROM positions
            WHERE status IN ('CLOSED', 'STOPPED', 'PHANTOM')
            ORDER BY COALESCE(exit_time, entry_time) DESC
            LIMIT ?
            """,
            (limit,),
        )
        rows = await cursor.fetchall()
        columns = [desc[0] for desc in cursor.description]
        return [self._row_to_position(dict(zip(columns, row))) for row in rows]

    async def get_daily_stats(self, date: str = None) -> Optional[DailyStats]:
        """Get stats for a specific day."""
        date = date or utc_now().date().isoformat()
        cursor = await self._db.execute(
            "SELECT * FROM daily_stats WHERE date = ?", (date,)
        )
        row = await cursor.fetchone()
        if not row:
            return DailyStats(date=date, total_trades=0, winning_trades=0, losing_trades=0, total_pnl_usd=0, max_drawdown_usd=0)
        columns = [desc[0] for desc in cursor.description]
        data = dict(zip(columns, row))
        return DailyStats(**data)

    async def get_total_exposure(self) -> float:
        """Calculate total exposure from open positions."""
        cursor = await self._db.execute(
            "SELECT COALESCE(SUM(current_value_usd), 0) FROM positions WHERE status = 'OPEN'"
        )
        row = await cursor.fetchone()
        return row[0] if row else 0.0

    async def get_position_count(self) -> int:
        """Count open positions."""
        cursor = await self._db.execute(
            "SELECT COUNT(*) FROM positions WHERE status = 'OPEN'"
        )
        row = await cursor.fetchone()
        return row[0] if row else 0

    async def get_open_positions_by_type(self, bot_type: str) -> List[Position]:
        cursor = await self._db.execute(
            "SELECT * FROM positions WHERE status = 'OPEN' AND bot_type = ? ORDER BY entry_time DESC",
            (bot_type,),
        )
        rows = await cursor.fetchall()
        columns = [desc[0] for desc in cursor.description]
        return [self._row_to_position(dict(zip(columns, row))) for row in rows]

    async def get_recent_trades_by_type(self, bot_type: str, limit: int = 10) -> List[Position]:
        cursor = await self._db.execute(
            "SELECT * FROM positions WHERE status IN ('CLOSED', 'STOPPED') AND bot_type = ? ORDER BY exit_time DESC LIMIT ?",
            (bot_type, limit),
        )
        rows = await cursor.fetchall()
        columns = [desc[0] for desc in cursor.description]
        return [self._row_to_position(dict(zip(columns, row))) for row in rows]

    async def get_total_exposure_by_type(self, bot_type: str) -> float:
        cursor = await self._db.execute(
            "SELECT COALESCE(SUM(current_value_usd), 0) FROM positions WHERE status = 'OPEN' AND bot_type = ?",
            (bot_type,),
        )
        row = await cursor.fetchone()
        return row[0] if row else 0.0

    async def get_position_count_by_type(self, bot_type: str) -> int:
        cursor = await self._db.execute(
            "SELECT COUNT(*) FROM positions WHERE status = 'OPEN' AND bot_type = ?",
            (bot_type,),
        )
        row = await cursor.fetchone()
        return row[0] if row else 0

    def _row_to_position(self, row: dict) -> Position:
        """Convert database row to Position object."""
        return Position(
            id=row["id"],
            market_id=row["market_id"],
            market_question=row["market_question"],
            token_id=row["token_id"],
            side=row["side"],
            entry_price=row["entry_price"],
            size=row["size"],
            entry_value_usd=row["entry_value_usd"],
            current_price=row["current_price"],
            current_value_usd=row["current_value_usd"],
            pnl_usd=row["pnl_usd"],
            pnl_percent=row["pnl_percent"],
            peak_pnl_percent=row.get("peak_pnl_percent", 0),
            status=row["status"],
            entry_time=datetime.fromisoformat(row["entry_time"]),
            exit_time=datetime.fromisoformat(row["exit_time"]) if row.get("exit_time") else None,
            exit_price=row.get("exit_price"),
            order_id=row.get("order_id"),
            bot_type=row.get("bot_type", "polymarket"),
        )

    async def close(self):
        """Close database connection."""
        if self._db:
            await self._db.close()
            logger.info("Position database closed")


# Global instance
position_manager = PositionManager()
