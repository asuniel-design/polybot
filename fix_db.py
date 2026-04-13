"""One-time DB fixes: add Carti position, set exit_time on PHANTOM entries."""
import sqlite3
from datetime import datetime, timezone

DB_PATH = "data/positions.db"

def main():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row

    # 1. Fix PHANTOM entries with null exit_time
    cursor = db.execute(
        "SELECT id, entry_time FROM positions WHERE status = 'PHANTOM' AND exit_time IS NULL"
    )
    phantoms = cursor.fetchall()
    print(f"Found {len(phantoms)} PHANTOM entries with null exit_time")
    for p in phantoms:
        # Set exit_time = entry_time for old phantom entries
        db.execute(
            "UPDATE positions SET exit_time = ? WHERE id = ?",
            (p["entry_time"], p["id"]),
        )
    db.commit()
    print(f"Fixed {len(phantoms)} PHANTOM entries")

    # 2. Check if Carti position already exists
    cursor = db.execute(
        "SELECT id FROM positions WHERE market_question LIKE '%Carti%' AND status = 'OPEN'"
    )
    existing = cursor.fetchone()
    if existing:
        print(f"Carti position already exists (id={existing['id']}), skipping")
    else:
        # Add Carti position: 23.9 shares @ 55c YES
        now = datetime.now(timezone.utc).isoformat()
        db.execute(
            """
            INSERT INTO positions (
                market_id, market_question, token_id, side, entry_price, size,
                entry_value_usd, current_price, current_value_usd, status,
                entry_time, bot_type
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "0x50ddb9cd80d5c271664a2ebb7fcaed1d0a148d82c8e8d314d830f75a944c3dcc",
                "Will Playboi Carti drop I Am Music before May?",
                "88275040060084773376557187972215267513049848642895776801789297917961077894224",
                "YES",
                0.55,
                23.9,
                13.145,   # 23.9 * 0.55
                0.55,
                13.145,
                "OPEN",
                now,
                "polymarket",
            ),
        )
        db.commit()
        print("Added Carti position: 23.9 shares @ 55c YES")

    # 3. Summary
    cursor = db.execute("SELECT COUNT(*) as c FROM positions WHERE status = 'OPEN'")
    print(f"Total OPEN positions: {cursor.fetchone()['c']}")
    cursor = db.execute("SELECT COUNT(*) as c FROM positions WHERE status = 'PHANTOM'")
    print(f"Total PHANTOM positions: {cursor.fetchone()['c']}")
    cursor = db.execute("SELECT COUNT(*) as c FROM positions WHERE status = 'PHANTOM' AND exit_time IS NULL")
    print(f"PHANTOM with null exit_time: {cursor.fetchone()['c']}")

    db.close()
    print("Done!")

if __name__ == "__main__":
    main()
