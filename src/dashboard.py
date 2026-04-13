"""Web dashboard for monitoring the trading bot."""
import asyncio
import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from fastapi import FastAPI, Query, HTTPException
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import httpx
import uvicorn

from src.positions import position_manager, Position
from src.scanner import scanner
from src.risk import risk_manager
from src.executor import executor
from src.client import polymarket_client
from src.config import config
from src.utils import logger, utc_now

app = FastAPI(title="Polybot Dashboard")

# Mount React static assets if available
_react_out = Path(__file__).parent.parent / "frontend" / "out"
if _react_out.exists():
    app.mount("/_next", StaticFiles(directory=str(_react_out / "_next")), name="next-static")

# Stock bot references (set via configure_stocks)
_stock_executor = None
_stock_tracker = None


def configure_stocks(exec_instance, tracker_instance):
    """Register stock bot instances for dashboard access."""
    global _stock_executor, _stock_tracker
    _stock_executor = exec_instance
    _stock_tracker = tracker_instance

_start_time = utc_now()
_http_client = httpx.AsyncClient(timeout=10)


# ── Pydantic models ──

class ManualBet(BaseModel):
    condition_id: str
    question: str
    token_id: str
    side: str  # YES or NO
    price: float
    size_usd: float


# ── Pages ──

@app.get("/", response_class=HTMLResponse)
async def serve_dashboard():
    # Try React build first, fall back to static HTML
    react_path = Path(__file__).parent.parent / "frontend" / "out" / "index.html"
    if react_path.exists():
        return FileResponse(react_path, media_type="text/html")
    html_path = Path(__file__).parent / "static" / "index.html"
    return FileResponse(html_path, media_type="text/html")


# ── Data APIs ──

@app.get("/api/status")
async def get_status():
    uptime = utc_now() - _start_time
    hours = int(uptime.total_seconds() // 3600)
    minutes = int((uptime.total_seconds() % 3600) // 60)
    seconds = int(uptime.total_seconds() % 60)
    return {
        "mode": "LIVE",
        "paused": risk_manager.is_paused,
        "uptime": f"{hours}h {minutes}m {seconds}s",
        "uptime_seconds": int(uptime.total_seconds()),
        "scan_interval": config.operational.scan_interval_seconds,
        "check_interval": config.operational.position_check_interval_seconds,
        "timestamp": utc_now().isoformat(),
    }


@app.get("/api/positions")
async def get_positions():
    positions = await position_manager.get_open_positions()
    now = utc_now()
    return {
        "count": len(positions),
        "positions": [
            {
                "id": p.id,
                "market": p.market_question,
                "side": p.side,
                "entry_price": round(p.entry_price, 4),
                "current_price": round(p.current_price, 4),
                "size": round(p.size, 2),
                "entry_value_usd": round(p.entry_value_usd, 2),
                "current_value_usd": round(p.current_value_usd, 2),
                "pnl_usd": round(p.pnl_usd, 2),
                "pnl_percent": round(p.pnl_percent, 1),
                "order_id": p.order_id,
                "held_seconds": int((now - p.entry_time).total_seconds()),
                "held": _format_duration(now - p.entry_time),
            }
            for p in positions
        ],
    }


@app.get("/api/history")
async def get_history():
    trades = await position_manager.get_recent_trades(20)
    return {
        "count": len(trades),
        "trades": [
            {
                "id": t.id,
                "market": t.market_question,
                "side": t.side,
                "entry_price": round(t.entry_price, 4),
                "exit_price": round(t.exit_price, 4) if t.exit_price else None,
                "entry_cents": round(t.entry_price * 100, 1),
                "exit_cents": round(t.exit_price * 100, 1) if t.exit_price else None,
                "size": round(t.size, 2),
                "entry_value_usd": round(t.entry_value_usd, 2),
                "bet_usd": round(t.entry_value_usd, 2),
                "return_usd": round(t.entry_value_usd + t.pnl_usd, 2),
                "profit_usd": round(t.pnl_usd, 2),
                "pnl_usd": round(t.pnl_usd, 2),
                "pnl_percent": round(t.pnl_percent, 1),
                "return_pct": round(t.pnl_percent, 1),
                "status": t.status,
                "entry_time": t.entry_time.isoformat(),
                "exit_time": t.exit_time.isoformat() if t.exit_time else None,
                "won": t.pnl_usd >= 0,
            }
            for t in trades
        ],
    }


@app.get("/api/opportunities")
async def get_opportunities():
    opps = scanner.opportunities[:15]
    return {
        "count": len(opps),
        "tracked_markets": scanner.tracked_count,
        "opportunities": [
            {
                "market": o.market_question,
                "side": o.side,
                "probability": round(o.current_probability, 4),
                "edge": round(o.expected_edge * 100, 1),
                "conviction": round(o.conviction_score, 2),
                "suggested_size_usd": round(o.suggested_size_usd, 2),
                "liquidity_usd": round(o.liquidity_usd, 2),
            }
            for o in opps
        ],
    }


@app.get("/api/stats")
async def get_stats():
    daily = await position_manager.get_daily_stats()
    exposure = await position_manager.get_total_exposure()
    position_count = await position_manager.get_position_count()
    return {
        "daily": {
            "date": daily.date,
            "total_trades": daily.total_trades,
            "winning_trades": daily.winning_trades,
            "losing_trades": daily.losing_trades,
            "total_pnl_usd": round(daily.total_pnl_usd, 2),
            "win_rate": round(daily.winning_trades / daily.total_trades * 100, 1) if daily.total_trades > 0 else 0,
        },
        "exposure": {
            "current_usd": round(exposure, 2),
            "max_usd": config.risk.max_total_exposure_usd,
            "utilization_percent": round(exposure / config.risk.max_total_exposure_usd * 100, 1) if config.risk.max_total_exposure_usd > 0 else 0,
        },
        "positions": {
            "open": position_count,
            "max": config.risk.max_positions,
        },
    }


@app.get("/api/config")
async def get_config_api():
    return {
        "risk": {
            "max_position_size_usd": config.risk.max_position_size_usd,
            "max_daily_loss_usd": config.risk.max_daily_loss_usd,
            "max_total_exposure_usd": config.risk.max_total_exposure_usd,
            "max_positions": config.risk.max_positions,
            "min_liquidity_usd": config.risk.min_liquidity_usd,
        },
        "strategy": {
            "buy_yes_threshold": config.strategy.buy_yes_threshold,
            "buy_no_threshold": config.strategy.buy_no_threshold,
            "min_conviction": config.strategy.min_conviction,
            "kelly_fraction_cap": config.strategy.kelly_fraction_cap,
            "take_profit_percent": config.strategy.take_profit_percent,
            "stop_loss_percent": config.strategy.stop_loss_percent,
            "trailing_stop_percent": config.strategy.trailing_stop_percent,
            "stale_position_hours": config.strategy.stale_position_hours,
            "min_volume_24h_usd": config.strategy.min_volume_24h_usd,
        },
    }


_balance_cache: dict = {"exchange": None, "onchain": None, "pol": None, "ts": 0}

USDCE_CONTRACT = "0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174"
POLYGON_RPCS = [
    "https://rpc-mainnet.matic.quiknode.pro",
    "https://polygon-rpc.com",
    "https://rpc-mainnet.maticvigil.com",
]
POLYGON_RPC = POLYGON_RPCS[0]


async def fetch_exchange_balance() -> float:
    """Fetch Polymarket exchange collateral balance."""
    try:
        from py_clob_client.clob_types import BalanceAllowanceParams
        result = polymarket_client.client.get_balance_allowance(
            BalanceAllowanceParams(asset_type="COLLATERAL", signature_type=0)
        )
        return int(result.get("balance", "0")) / 1_000_000
    except Exception as e:
        logger.warning("Failed to fetch exchange collateral", error=str(e))
        return _balance_cache.get("exchange") or 0


async def fetch_onchain_balance() -> float:
    """Fetch on-chain USDC.e balance with RPC fallback."""
    wallet = config.polymarket.wallet_address
    data = "0x70a08231" + wallet.lower().replace("0x", "").zfill(64)
    for rpc in POLYGON_RPCS:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(rpc, json={
                    "jsonrpc": "2.0", "method": "eth_call",
                    "params": [{"to": USDCE_CONTRACT, "data": data}, "latest"], "id": 1,
                })
                return int(resp.json().get("result", "0x0"), 16) / 1_000_000
        except Exception:
            continue
    return _balance_cache.get("onchain") or 0


async def _refresh_balances() -> None:
    """Refresh all wallet balances. Cached for 30s."""
    import time
    now = time.time()
    if _balance_cache["ts"] > 0 and now - _balance_cache["ts"] < 30:
        return

    wallet = config.polymarket.wallet_address

    _balance_cache["exchange"] = await fetch_exchange_balance()
    _balance_cache["onchain"] = await fetch_onchain_balance()

    # POL balance (for gas)
    for rpc in POLYGON_RPCS:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(rpc, json={
                    "jsonrpc": "2.0", "method": "eth_getBalance",
                    "params": [wallet, "latest"], "id": 2,
                })
                _balance_cache["pol"] = int(resp.json().get("result", "0x0"), 16) / 1e18
                break
        except Exception:
            continue

    _balance_cache["ts"] = now


async def _get_available_usdc() -> float:
    """Get available USDC.e (exchange collateral only; on-chain overlaps)."""
    await _refresh_balances()
    return _balance_cache.get("exchange") or 0


@app.get("/api/wallet")
async def get_wallet():
    """Two-scorecard wallet endpoint.

    Scorecard A (trading): base = crypto_received ($78.43)
    Scorecard B (true_cost): base = total_paid ($96.40), shows fees
    """
    import time
    await _refresh_balances()

    exchange_bal = _balance_cache.get("exchange") or 0
    onchain_bal = _balance_cache.get("onchain") or 0
    pol_bal = _balance_cache.get("pol") or 0
    price_ts = _balance_cache.get("ts") or 0

    # Open position exposure and unrealized P&L
    positions = await position_manager.get_open_positions()
    in_trades = sum(p.current_value_usd for p in positions)
    unrealized_pnl = sum(p.pnl_usd for p in positions)

    # Realized P&L from CLOSED/STOPPED only (excludes PHANTOM, DUPLICATE)
    realized_pnl = await position_manager.get_total_realized_pnl()

    # Current portfolio value = exchange balance + value in open trades
    portfolio_value = exchange_bal + in_trades

    wcfg = config.wallet

    # ── Scorecard A: Trading Account ──
    # Base = crypto that actually arrived ($78.43)
    trading_base = wcfg.crypto_received
    trading_return = portfolio_value - trading_base
    trading_return_pct = (trading_return / trading_base * 100) if trading_base > 0 else 0

    # ── Scorecard B: True Cost ──
    # Base = total Apple Pay amount ($96.40), includes all fees
    true_cost_base = wcfg.total_paid
    true_cost_return = portfolio_value - true_cost_base
    true_cost_return_pct = (true_cost_return / true_cost_base * 100) if true_cost_base > 0 else 0
    total_fees = wcfg.moonpay_fees + wcfg.swap_gas_fees

    now_ts = time.time()
    price_age = now_ts - price_ts if price_ts > 0 else 999

    return {
        "trading": {
            "base_usd": round(trading_base, 2),
            "current_value": round(portfolio_value, 2),
            "return_usd": round(trading_return, 2),
            "return_pct": round(trading_return_pct, 2),
            "realized_pnl": round(realized_pnl, 2),
            "unrealized_pnl": round(unrealized_pnl, 2),
        },
        "true_cost": {
            "total_paid": round(true_cost_base, 2),
            "moonpay_fees": round(wcfg.moonpay_fees, 2),
            "swap_gas_fees": round(wcfg.swap_gas_fees, 2),
            "total_fees": round(total_fees, 2),
            "crypto_received": round(wcfg.crypto_received, 2),
            "current_value": round(portfolio_value, 2),
            "return_usd": round(true_cost_return, 2),
            "return_pct": round(true_cost_return_pct, 2),
        },
        "balances": {
            "exchange_usdc": round(exchange_bal, 2),
            "onchain_usdc": round(onchain_bal, 2),
            "in_trades_usd": round(in_trades, 2),
            "pol": round(pol_bal, 4),
        },
        "open_positions": len(positions),
        "price_age_seconds": round(price_age, 0),
        "price_stale": price_age > 120,
        "last_updated": datetime.now(timezone.utc).isoformat(),
    }


# ── Polymarket Live Profile API ──

_profile_cache: dict = {"data": None, "ts": 0}
POLYMARKET_WALLET = "0x12B669dE302B29833EdE24C5a5C607Fa4c27f96c"


@app.get("/api/polymarket/profile")
async def get_polymarket_profile():
    """Fetch real-time data directly from Polymarket public APIs.
    This is ground truth — bypasses our local DB."""
    import time
    now = time.time()

    # Cache for 10 seconds to avoid hammering
    if _profile_cache["data"] and now - _profile_cache["ts"] < 10:
        return _profile_cache["data"]

    wallet = POLYMARKET_WALLET

    positions_data = []
    activity_data = []

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            pos_resp = await client.get(
                "https://data-api.polymarket.com/positions",
                params={"user": wallet, "sizeThreshold": "0.1"},
            )
            if pos_resp.status_code == 200:
                positions_data = pos_resp.json()

            act_resp = await client.get(
                "https://data-api.polymarket.com/activity",
                params={"user": wallet, "limit": 50},
            )
            if act_resp.status_code == 200:
                activity_data = act_resp.json()
    except Exception as e:
        logger.warning("Polymarket API fetch failed", error=str(e))

    # Parse positions
    parsed_positions = []
    total_value = 0.0
    total_cost = 0.0
    unrealized_pnl = 0.0

    for p in positions_data:
        size = float(p.get("size", 0))
        avg_price = float(p.get("avgPrice", 0))
        cur_price = float(p.get("curPrice", 0))
        value = float(p.get("currentValue", size * cur_price))
        cost = float(p.get("initialValue", size * avg_price))
        pnl = float(p.get("cashPnl", value - cost))
        pnl_pct = float(p.get("percentPnl", 0))
        total_value += value
        total_cost += cost
        unrealized_pnl += pnl

        parsed_positions.append({
            "market": p.get("title", ""),
            "outcome": p.get("outcome", ""),
            "side": "YES" if p.get("outcome", "").lower() == "yes" else "NO",
            "shares": round(size, 2),
            "avg_price": round(avg_price, 4),
            "avg_price_cents": round(avg_price * 100, 1),
            "current_price": round(cur_price, 4),
            "current_price_cents": round(cur_price * 100, 1),
            "value": round(value, 2),
            "cost": round(cost, 2),
            "pnl": round(pnl, 2),
            "pnl_pct": round(pnl_pct, 2),
            "condition_id": p.get("conditionId", ""),
            "slug": p.get("slug", ""),
            "icon": p.get("icon", ""),
            "end_date": p.get("endDate", ""),
            "asset": p.get("asset", ""),
        })

    # Parse activity
    parsed_activity = []
    for a in activity_data:
        ts = a.get("timestamp", 0)
        parsed_activity.append({
            "type": a.get("side", a.get("type", "")),
            "market": a.get("title", ""),
            "outcome": a.get("outcome", ""),
            "shares": round(float(a.get("size", 0)), 2),
            "price": round(float(a.get("price", 0)), 4),
            "price_cents": round(float(a.get("price", 0)) * 100, 1),
            "amount": round(float(a.get("usdcSize", 0)), 2),
            "timestamp": ts,
            "time_iso": datetime.fromtimestamp(ts, tz=timezone.utc).isoformat() if ts else "",
            "tx_hash": a.get("transactionHash", ""),
            "slug": a.get("slug", ""),
            "icon": a.get("icon", ""),
        })

    # Get USDC balance from CLOB
    usdc_balance = 0.0
    try:
        from py_clob_client.clob_types import BalanceAllowanceParams
        result = polymarket_client.client.get_balance_allowance(
            BalanceAllowanceParams(asset_type="COLLATERAL", signature_type=0)
        )
        usdc_balance = round(int(result.get("balance", "0")) / 1_000_000, 2)
    except Exception:
        pass

    result = {
        "wallet": wallet,
        "usdc_balance": usdc_balance,
        "positions_value": round(total_value, 2),
        "positions_cost": round(total_cost, 2),
        "unrealized_pnl": round(unrealized_pnl, 2),
        "total_value": round(usdc_balance + total_value, 2),
        "positions": parsed_positions,
        "activity": parsed_activity,
        "source": "polymarket_live",
        "last_updated": datetime.now(timezone.utc).isoformat(),
    }

    _profile_cache["data"] = result
    _profile_cache["ts"] = now
    return result


@app.get("/api/polymarket/activity")
async def get_polymarket_activity(limit: int = Query(50, ge=1, le=200)):
    """Dedicated activity endpoint with summary stats."""
    # Re-use the profile cache/endpoint for data
    profile = await get_polymarket_profile()
    activity = profile.get("activity", [])[:limit]

    total_spent = 0.0
    total_received = 0.0
    buys = 0
    sells = 0
    for a in activity:
        if a["type"] == "BUY":
            total_spent += a["amount"]
            buys += 1
        elif a["type"] == "SELL":
            total_received += a["amount"]
            sells += 1

    return {
        "total": len(activity),
        "buys": buys,
        "sells": sells,
        "total_spent": round(total_spent, 2),
        "total_received": round(total_received, 2),
        "net": round(total_received - total_spent, 2),
        "activity": activity,
    }


# ── Search & Manual Betting APIs ──

@app.get("/api/search")
async def search_markets(q: str = Query(..., min_length=2)):
    """Search Polymarket markets via Gamma API with client-side filtering."""
    try:
        query_lower = q.lower()
        results = []

        # Fetch top markets by volume and filter client-side
        # Gamma API search param is unreliable, so we fetch in bulk and filter
        for offset in [0, 100, 200]:
            resp = await _http_client.get(
                "https://gamma-api.polymarket.com/markets",
                params={
                    "closed": "false",
                    "limit": 100,
                    "offset": offset,
                    "order": "volume24hr",
                    "ascending": "false",
                },
            )
            resp.raise_for_status()
            markets = resp.json()

            if not markets:
                break

            for m in markets:
                question = m.get("question", "")
                slug = m.get("slug", "")
                desc = m.get("description", "")

                # Match against question, slug, or description
                if query_lower not in question.lower() and query_lower not in slug.lower() and query_lower not in desc[:200].lower():
                    continue

                outcomes = json.loads(m.get("outcomes", "[]"))
                prices = json.loads(m.get("outcomePrices", "[]"))
                token_ids = m.get("clobTokenIds", [])

                if len(outcomes) < 2 or len(token_ids) < 2:
                    continue

                yes_price = float(prices[0]) if prices else 0.5
                no_price = float(prices[1]) if len(prices) > 1 else 1 - yes_price

                results.append({
                    "condition_id": m.get("conditionId", ""),
                    "question": question,
                    "slug": slug,
                    "image": m.get("image", ""),
                    "end_date": m.get("endDateIso", ""),
                    "yes_token_id": token_ids[0] if token_ids else "",
                    "no_token_id": token_ids[1] if len(token_ids) > 1 else "",
                    "yes_price": round(yes_price, 4),
                    "no_price": round(no_price, 4),
                    "volume_24h": round(float(m.get("volume24hr", 0)), 0),
                    "liquidity": round(float(m.get("liquidityClob", 0) or m.get("liquidityNum", 0)), 0),
                    "accepting_orders": m.get("acceptingOrders", False),
                    "enable_order_book": m.get("enableOrderBook", False),
                })

            # Stop early if we have enough results
            if len(results) >= 20:
                break

        # Sort by volume
        results.sort(key=lambda x: x["volume_24h"], reverse=True)

        return {"count": len(results[:20]), "results": results[:20]}

    except Exception as e:
        logger.warning("Market search failed", error=str(e))
        return {"count": 0, "results": [], "error": str(e)}


@app.post("/api/bet")
async def place_manual_bet(bet: ManualBet):
    """Place a manual paper/live bet."""
    mode = "LIVE"

    # Validate size
    if bet.size_usd < 1:
        return {"success": False, "error": "Minimum bet is $1"}
    if bet.size_usd > config.risk.max_position_size_usd:
        return {"success": False, "error": f"Max position size is ${config.risk.max_position_size_usd}"}

    # Check exposure
    exposure = await position_manager.get_total_exposure()
    remaining = config.risk.max_total_exposure_usd - exposure
    if bet.size_usd > remaining:
        return {"success": False, "error": f"Only ${remaining:.2f} exposure remaining"}

    price = bet.price
    size_shares = bet.size_usd / price if price > 0 else 0

    if size_shares < 1:
        return {"success": False, "error": "Price too high for this bet size"}

    try:
        if executor.is_paper:
            order_id = f"manual_{uuid.uuid4().hex[:12]}"
        else:
            # Live order
            order_result = await polymarket_client.place_order(
                token_id=bet.token_id,
                side="BUY",
                price=price,
                size=size_shares,
                order_type="GTC",
            )
            order_id = order_result.get("orderID")
            if not order_id:
                return {"success": False, "error": "Order placement failed"}

        # Create position
        position = Position(
            id=None,
            market_id=bet.condition_id,
            market_question=bet.question,
            token_id=bet.token_id,
            side=bet.side,
            entry_price=price,
            size=size_shares,
            entry_value_usd=bet.size_usd,
            current_price=price,
            current_value_usd=bet.size_usd,
            pnl_usd=0,
            pnl_percent=0,
            peak_pnl_percent=0,
            status="OPEN",
            entry_time=utc_now(),
            exit_time=None,
            exit_price=None,
            order_id=order_id,
        )

        position_id = await position_manager.add_position(position)

        logger.info(
            f"[{mode}] Manual bet placed",
            position_id=position_id,
            market=bet.question[:50],
            side=bet.side,
            size_usd=bet.size_usd,
            price=price,
        )

        return {
            "success": True,
            "position_id": position_id,
            "order_id": order_id,
            "mode": mode,
            "message": f"{mode} bet placed: {bet.side} @ {price:.4f} for ${bet.size_usd:.2f}",
        }

    except Exception as e:
        logger.error("Manual bet failed", error=str(e))
        return {"success": False, "error": str(e)}


@app.post("/api/pause")
async def pause_trading():
    """Pause auto-trading."""
    risk_manager.pause()
    return {"success": True, "paused": True}


@app.post("/api/resume")
async def resume_trading():
    """Resume auto-trading."""
    risk_manager.resume()
    return {"success": True, "paused": False}


@app.post("/api/close/{position_id}")
async def close_position_api(position_id: int):
    """Close a position manually (legacy endpoint, redirects to new)."""
    return await close_position_manual(position_id)


@app.get("/api/positions/{position_id}/close-preview")
async def close_position_preview(position_id: int):
    """Preview what closing a position would look like. No action taken."""
    position = await position_manager.get_position(position_id)
    if not position:
        raise HTTPException(status_code=404, detail="Position not found")

    # Get current sell price
    sell_price = position.current_price
    try:
        price_result = await polymarket_client.get_price(position.token_id, "sell")
        if price_result is not None:
            sell_price = float(price_result) if not isinstance(price_result, dict) else float(price_result.get("price", sell_price))
    except Exception:
        pass

    # Get actual token balance
    actual_shares = position.size
    paper = config.operational.paper_trading
    if not paper:
        try:
            bal = await polymarket_client.get_token_balance(position.token_id)
            if bal is not None and bal > 0:
                actual_shares = round(bal, 6)
        except Exception:
            pass

    exit_value = round(sell_price * actual_shares, 4)
    entry_value = round(position.entry_price * actual_shares, 4)

    if position.side == "YES":
        pnl_usd = round(exit_value - entry_value, 4)
    else:
        pnl_usd = round(entry_value - exit_value, 4)

    pnl_pct = round(pnl_usd / entry_value * 100, 2) if entry_value > 0 else 0.0

    return {
        "position_id": position_id,
        "market": position.market_question,
        "side": position.side,
        "entry_price": position.entry_price,
        "current_price": sell_price,
        "entry_cents": round(position.entry_price * 100, 1),
        "current_cents": round(sell_price * 100, 1),
        "actual_shares": actual_shares,
        "db_shares": position.size,
        "shares_match": abs(actual_shares - position.size) < 0.01,
        "exit_value": exit_value,
        "entry_value": entry_value,
        "pnl_usd": pnl_usd,
        "pnl_percent": pnl_pct,
        "will_profit": pnl_usd > 0,
        "time_held": position.entry_time.isoformat(),
    }


@app.post("/api/positions/{position_id}/close")
async def close_position_manual(position_id: int):
    """Manually close an open position with token balance checks."""
    position = await position_manager.get_position(position_id)
    if not position:
        raise HTTPException(status_code=404, detail=f"Position #{position_id} not found")
    if position.status != "OPEN":
        raise HTTPException(status_code=400, detail=f"Position #{position_id} is {position.status}, not OPEN")

    paper = config.operational.paper_trading
    result = {
        "position_id": position_id,
        "market": position.market_question,
        "side": position.side,
        "entry_price": position.entry_price,
        "exit_price": None,
        "actual_shares": 0.0,
        "pnl_usd": 0.0,
        "pnl_percent": 0.0,
        "status": "failed",
        "message": "",
        "paper": paper,
    }

    try:
        # Step 1: check actual token balance
        actual_shares = position.size
        if not paper:
            try:
                bal = await polymarket_client.get_token_balance(position.token_id)
                if bal is not None and bal > 0:
                    actual_shares = round(bal, 6)
                elif bal == 0:
                    actual_shares = 0
            except Exception as e:
                logger.warning(f"Could not get token balance: {e}, using DB size")

        result["actual_shares"] = actual_shares

        # Step 2: get current sell price
        sell_price = position.current_price or position.entry_price
        try:
            price_result = await polymarket_client.get_price(position.token_id, "sell")
            if price_result is not None:
                sp = float(price_result) if not isinstance(price_result, dict) else float(price_result.get("price", 0))
                if sp > 0:
                    sell_price = sp
        except Exception as e:
            logger.warning(f"Could not get sell price: {e}")

        result["exit_price"] = round(sell_price, 6)

        # Step 3: place sell order (live) or skip (paper)
        if not paper:
            if actual_shares <= 0:
                await position_manager.close_position(
                    position_id=position_id, exit_price=sell_price, status="PHANTOM"
                )
                result["status"] = "phantom"
                result["message"] = "No token balance found — position marked as phantom"
                return result

            sell_size = min(position.size, actual_shares)
            order_result = await polymarket_client.place_order(
                token_id=position.token_id,
                side="SELL",
                price=sell_price,
                size=sell_size,
                order_type="FOK",
            )
            logger.info(f"Manual close FOK order: {order_result}")

            # Check if FOK order actually filled
            order_status = order_result.get("status", "")
            order_id = order_result.get("orderID") or order_result.get("id")
            if order_status in ("cancelled", "unmatched") or not order_id:
                result["status"] = "failed"
                result["message"] = f"Sell order not filled (status: {order_status}). Position stays open."
                return result

        # Step 4: calculate final P&L
        exit_value = round(sell_price * actual_shares, 4)
        entry_value = round(position.entry_price * actual_shares, 4)

        if position.side == "YES":
            pnl_usd = round(exit_value - entry_value, 4)
        else:
            pnl_usd = round(entry_value - exit_value, 4)

        pnl_pct = round(pnl_usd / entry_value * 100, 2) if entry_value > 0 else 0.0

        # Step 5: update DB
        await position_manager.close_position(
            position_id=position_id, exit_price=sell_price, status="CLOSED"
        )

        result.update({
            "status": "closed",
            "pnl_usd": pnl_usd,
            "pnl_percent": pnl_pct,
            "message": f"Closed at {sell_price*100:.1f}c | P&L: {'+'if pnl_usd>=0 else ''}{pnl_usd:.2f} ({'+'if pnl_pct>=0 else ''}{pnl_pct:.1f}%)",
            "paper": paper,
        })

        logger.info(f"Manual close success: position #{position_id} | {result['message']}")
        # Invalidate balance cache
        _balance_cache["ts"] = 0
        return result

    except Exception as e:
        logger.error(f"Manual close failed for position #{position_id}: {e}")
        result["message"] = f"Error: {str(e)}"
        return result


# ── Withdraw ──

class WithdrawRequest(BaseModel):
    to_address: str
    amount_usd: float


@app.post("/api/withdraw")
async def withdraw_usdc(req: WithdrawRequest):
    """Withdraw USDC.e from bot wallet to another address on Polygon."""
    from eth_account import Account
    import time

    wallet_address = config.polymarket.wallet_address
    private_key = config.polymarket.wallet_private_key

    # Validate address
    to_addr = req.to_address.strip()
    if not to_addr.startswith("0x") or len(to_addr) != 42:
        return {"success": False, "error": "Invalid address"}

    # Check available balance (exchange + on-chain)
    balance = await _get_available_usdc()
    if balance <= 0:
        return {"success": False, "error": "No available balance"}
    if req.amount_usd > balance:
        return {"success": False, "error": f"Insufficient balance. Available: ${balance:.2f}"}
    if req.amount_usd <= 0:
        return {"success": False, "error": "Amount must be positive"}

    # Build ERC20 transfer tx
    amount_raw = int(req.amount_usd * 1_000_000)  # 6 decimals
    # transfer(address,uint256) selector = 0xa9059cbb
    transfer_data = (
        "0xa9059cbb"
        + to_addr.lower().replace("0x", "").zfill(64)
        + hex(amount_raw)[2:].zfill(64)
    )

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            # Get nonce
            nonce_resp = await client.post(POLYGON_RPC, json={
                "jsonrpc": "2.0", "method": "eth_getTransactionCount",
                "params": [wallet_address, "latest"], "id": 1,
            })
            nonce = int(nonce_resp.json()["result"], 16)

            # Get gas price
            gas_resp = await client.post(POLYGON_RPC, json={
                "jsonrpc": "2.0", "method": "eth_gasPrice", "params": [], "id": 2,
            })
            gas_price = int(gas_resp.json()["result"], 16)

            # Build tx
            tx = {
                "to": USDCE_CONTRACT,
                "value": 0,
                "gas": 65000,
                "gasPrice": gas_price,
                "nonce": nonce,
                "data": bytes.fromhex(transfer_data[2:]),
                "chainId": 137,
            }

            # Sign and send
            signed = Account.sign_transaction(tx, private_key)
            raw_tx = "0x" + signed.raw_transaction.hex()

            send_resp = await client.post(POLYGON_RPC, json={
                "jsonrpc": "2.0", "method": "eth_sendRawTransaction",
                "params": [raw_tx], "id": 3,
            })
            result = send_resp.json()

            if "error" in result:
                return {"success": False, "error": result["error"].get("message", "TX failed")}

            tx_hash = result.get("result", "")
            # Invalidate balance cache
            _balance_cache["ts"] = 0

            logger.info("Withdrawal sent", to=to_addr, amount=req.amount_usd, tx=tx_hash)
            return {
                "success": True,
                "tx_hash": tx_hash,
                "amount": req.amount_usd,
                "to": to_addr,
                "explorer": f"https://polygonscan.com/tx/{tx_hash}",
            }
    except Exception as e:
        logger.error("Withdrawal failed", error=str(e))
        return {"success": False, "error": str(e)}


# ── Stock APIs ──

class ManualStockBuy(BaseModel):
    symbol: str
    amount_usd: float


@app.get("/api/stocks/status")
async def get_stock_status():
    enabled = _stock_executor is not None
    return {
        "enabled": enabled,
        "paper": _stock_executor.is_paper if enabled else True,
        "politicians": list(config.stock_strategy.politicians) if config.stock_strategy else [],
    }


@app.get("/api/stocks/positions")
async def get_stock_positions():
    positions = await position_manager.get_open_positions_by_type("stocks")
    now = utc_now()
    return {
        "count": len(positions),
        "positions": [
            {
                "id": p.id,
                "symbol": p.market_id,
                "label": p.market_question,
                "entry_price": round(p.entry_price, 2),
                "current_price": round(p.current_price, 2),
                "shares": round(p.size, 2),
                "entry_value_usd": round(p.entry_value_usd, 2),
                "current_value_usd": round(p.current_value_usd, 2),
                "pnl_usd": round(p.pnl_usd, 2),
                "pnl_percent": round(p.pnl_percent, 1),
                "held": _format_duration(now - p.entry_time),
            }
            for p in positions
        ],
    }


@app.get("/api/stocks/history")
async def get_stock_history():
    trades = await position_manager.get_recent_trades_by_type("stocks", 20)
    return {
        "count": len(trades),
        "trades": [
            {
                "id": t.id,
                "symbol": t.market_id,
                "label": t.market_question,
                "entry_price": round(t.entry_price, 2),
                "exit_price": round(t.exit_price, 2) if t.exit_price else None,
                "shares": round(t.size, 2),
                "pnl_usd": round(t.pnl_usd, 2),
                "pnl_percent": round(t.pnl_percent, 1),
                "status": t.status,
                "won": t.pnl_usd >= 0,
            }
            for t in trades
        ],
    }


@app.get("/api/stocks/stats")
async def get_stock_stats():
    exposure = await position_manager.get_total_exposure_by_type("stocks")
    count = await position_manager.get_position_count_by_type("stocks")
    max_exp = config.stock_strategy.max_total_exposure_usd if config.stock_strategy else 5000
    max_pos = config.stock_strategy.max_positions if config.stock_strategy else 10
    return {
        "exposure_usd": round(exposure, 2),
        "max_exposure_usd": max_exp,
        "positions": count,
        "max_positions": max_pos,
    }


@app.get("/api/stocks/politicians")
async def get_politician_trades():
    if not _stock_tracker:
        return {"count": 0, "trades": []}
    trades = _stock_tracker.recent_trades
    return {
        "count": len(trades),
        "trades": [
            {
                "symbol": t.symbol,
                "representative": t.representative,
                "type": t.transaction_type,
                "amount_low": t.amount_low,
                "amount_high": t.amount_high,
                "date": t.transaction_date,
            }
            for t in trades[-20:]
        ],
    }


@app.get("/api/stocks/insiders")
async def get_insider_buys():
    if not _stock_tracker:
        return {"count": 0, "trades": []}
    buys = _stock_tracker.recent_insider_buys
    return {
        "count": len(buys),
        "last_scan": _stock_tracker.last_scan_time,
        "trades": [
            {
                "symbol": b.symbol,
                "name": b.name,
                "shares": b.shares,
                "price": round(b.price, 2),
                "value_usd": round(b.value_usd, 2),
                "transaction_date": b.transaction_date,
                "filing_date": b.filing_date,
            }
            for b in buys[:30]
        ],
    }


@app.get("/api/stocks/price/{symbol}")
async def get_stock_price(symbol: str):
    if not _stock_executor:
        return {"error": "Stock trading not configured"}
    price = await _stock_executor._client.get_price(symbol.upper())
    if price:
        return {"symbol": symbol.upper(), "price": round(price, 2)}
    return {"symbol": symbol.upper(), "price": None, "error": "Symbol not found"}


@app.post("/api/stocks/buy")
async def buy_stock(buy: ManualStockBuy):
    if not _stock_executor:
        return {"success": False, "error": "Stock trading not configured"}
    if buy.amount_usd < 10:
        return {"success": False, "error": "Minimum $10"}

    pos_id = await _stock_executor.execute_manual_buy(buy.symbol.upper(), buy.amount_usd)
    if pos_id:
        return {"success": True, "position_id": pos_id, "mode": "PAPER" if _stock_executor.is_paper else "LIVE"}
    return {"success": False, "error": "Order failed - check symbol and amount"}


@app.post("/api/stocks/close/{position_id}")
async def close_stock_position(position_id: int):
    if not _stock_executor:
        return {"success": False, "error": "Stock trading not configured"}
    success = await _stock_executor.close_position(position_id, "manual")
    if success:
        return {"success": True, "message": f"Stock position #{position_id} closed"}
    return {"success": False, "error": f"Failed to close position #{position_id}"}


# ── Helpers ──

def _format_duration(td):
    total = int(td.total_seconds())
    if total < 60:
        return f"{total}s"
    if total < 3600:
        return f"{total // 60}m {total % 60}s"
    hours = total // 3600
    mins = (total % 3600) // 60
    return f"{hours}h {mins}m"


def start_dashboard(host: str = "0.0.0.0", port: int = 8050):
    """Start the dashboard server in a background thread."""
    def _run():
        uvicorn.run(app, host=host, port=port, log_level="warning")

    thread = threading.Thread(target=_run, daemon=True)
    thread.start()
    logger.info("Dashboard started", url=f"http://localhost:{port}")
    return thread
