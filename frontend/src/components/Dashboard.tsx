'use client';

import { useState, useCallback, useEffect } from 'react';
import {
  Search, X, Moon, Sun, Pause, Play, ArrowUpRight, ChevronDown, ChevronRight,
  LayoutDashboard, TrendingUp, BarChart3, Settings, ExternalLink, RefreshCw,
} from 'lucide-react';
import { usePolling } from '@/lib/usePolling';
import { cn, formatUsd, formatPct, truncate, timeAgo } from '@/lib/utils';
import {
  fetchStatus, fetchStats, fetchPositions, fetchHistory, fetchOpportunities,
  fetchConfig, fetchSearch, fetchWallet, fetchStockPositions, fetchStockHistory, fetchStockStats,
  fetchPoliticianTrades, fetchInsiderTrades, fetchStocksStatus, fetchPolymarketProfile, fetchActivity,
  closePosition, closeStockPosition, pauseBot, resumeBot, withdrawUsdc,
  fetchClosePreview, closePositionManual,
  type StatusData, type StatsData, type PositionsData, type HistoryData,
  type OpportunitiesData, type ConfigData, type SearchResult, type SearchData,
  type WalletData, type StockPositionsData, type StockHistoryData, type StockStatsData,
  type PoliticianTradesData, type InsiderTradesData, type StocksStatusData,
  type PolymarketProfile, type ActivityData, type ClosePreview, type CloseResult,
} from '@/lib/api';
import BetModal from './BetModal';

function pnlCls(v: number) { return v > 0 ? 'c-green' : v < 0 ? 'c-red' : 'c-muted'; }
function sign(v: number) { return v >= 0 ? '+' : ''; }
function cents(p: number) { return `${Math.round(p * 100)}c`; }

type Tab = 'overview' | 'markets' | 'stocks' | 'config';

const NAV_ITEMS: { id: Tab; icon: typeof LayoutDashboard; label: string }[] = [
  { id: 'overview', icon: LayoutDashboard, label: 'Overview' },
  { id: 'markets', icon: TrendingUp, label: 'Markets' },
  { id: 'stocks', icon: BarChart3, label: 'Stocks' },
  { id: 'config', icon: Settings, label: 'Config' },
];

/* ── Source badge ── */
function Source({ live, label, age }: { live: boolean; label: string; age?: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-[11px]" style={{ color: 'var(--text-3)' }}>
      <span className={cn('w-1.5 h-1.5 rounded-full', live ? 'bg-[var(--green)] pulse' : 'bg-[var(--yellow)]')} />
      {label}{age && ` · ${age}`}
    </span>
  );
}

/* ── Stat Card ── */
function StatCard({ label, value, sub, color }: { label: string; value: string; sub?: React.ReactNode; color?: number }) {
  const valColor = color !== undefined ? (color > 0 ? 'var(--green)' : color < 0 ? 'var(--red)' : 'var(--text-1)') : 'var(--text-1)';
  return (
    <div className="card p-4">
      <p className="text-[12px] font-medium mb-1" style={{ color: 'var(--text-3)' }}>{label}</p>
      <p className="text-[18px] font-bold mono" style={{ color: valColor }}>{value}</p>
      {sub && <p className="text-[11px] mt-0.5" style={{ color: 'var(--text-3)' }}>{sub}</p>}
    </div>
  );
}

export default function Dashboard() {
  const [dark, setDark] = useState(false);
  const [tab, setTab] = useState<Tab>('overview');

  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark);
  }, [dark]);

  // ── Data (with appropriate refresh intervals) ──
  const { data: status, mutate: mutateStatus } = usePolling<StatusData>('status', fetchStatus, 5000);
  const { data: stats } = usePolling<StatsData>('stats', fetchStats, 15000);
  const { data: positions, mutate: mutatePositions } = usePolling<PositionsData>('positions', fetchPositions, 15000);
  const { data: history } = usePolling<HistoryData>('history', fetchHistory, 15000);
  const { data: opportunities } = usePolling<OpportunitiesData>('opportunities', fetchOpportunities, 60000);
  const { data: cfgData } = usePolling<ConfigData>('config', fetchConfig, 60000);
  const { data: wallet } = usePolling<WalletData>('wallet', fetchWallet, 15000);
  const { data: profile, mutate: mutateProfile } = usePolling<PolymarketProfile>('profile', fetchPolymarketProfile, 15000);
  const { data: stockPositions, mutate: mutateStockPositions } = usePolling<StockPositionsData>('stockPositions', fetchStockPositions, 15000);
  const { data: stockHistory } = usePolling<StockHistoryData>('stockHistory', fetchStockHistory, 15000);
  const { data: stockStats } = usePolling<StockStatsData>('stockStats', fetchStockStats, 15000);
  const { data: politicians } = usePolling<PoliticianTradesData>('politicians', fetchPoliticianTrades, 60000);
  const { data: insiders } = usePolling<InsiderTradesData>('insiders', fetchInsiderTrades, 60000);
  const { data: stocksStatus } = usePolling<StocksStatusData>('stocksStatus', fetchStocksStatus, 60000);
  const { data: activityData } = usePolling<ActivityData>('activity', fetchActivity, 30000);

  // ── Local state ──
  const [query, setQuery] = useState('');
  const [searching, setSearching] = useState(false);
  const [results, setResults] = useState<SearchResult[]>([]);
  const [selectedMarket, setSelectedMarket] = useState<SearchResult | null>(null);
  const [toggling, setToggling] = useState(false);
  const [showCosts, setShowCosts] = useState(false);
  const [showWithdraw, setShowWithdraw] = useState(false);
  const [withdrawAddr, setWithdrawAddr] = useState('');
  const [withdrawAmt, setWithdrawAmt] = useState('');
  const [withdrawing, setWithdrawing] = useState(false);
  const [withdrawResult, setWithdrawResult] = useState<{ success: boolean; message: string; explorer?: string } | null>(null);
  const [closingId, setClosingId] = useState<string | null>(null);
  const [closeState, setCloseState] = useState<Map<number, 'idle' | 'preview' | 'closing' | 'done'>>(new Map());
  const [previews, setPreviews] = useState<Map<number, ClosePreview>>(new Map());
  const [closeResults, setCloseResults] = useState<Map<number, CloseResult>>(new Map());
  const [activityFilter, setActivityFilter] = useState<'all' | 'BUY' | 'SELL'>('all');

  // ── Computed ──
  const w = wallet;
  const t = w?.trading;
  const tc = w?.true_cost;
  const bal = w?.balances;
  const pm = profile;
  const pmAge = pm?.last_updated ? timeAgo((Date.now() - new Date(pm.last_updated).getTime()) / 1000) : '';

  // ── Handlers ──
  const handleSearch = useCallback(async () => {
    if (!query.trim()) return;
    setSearching(true);
    try {
      const data: SearchData = await fetchSearch(query);
      setResults(data.results);
    } catch { setResults([]); }
    finally { setSearching(false); }
  }, [query]);

  const handleToggle = async () => {
    if (!status) return;
    setToggling(true);
    try {
      if (status.paused) await resumeBot(); else await pauseBot();
      await mutateStatus();
    } finally { setToggling(false); }
  };

  const handleCloseStock = async (id: string) => {
    setClosingId(id);
    try { await closeStockPosition(id); await mutateStockPositions(); } catch {}
    finally { setClosingId(null); }
  };

  const handleCloseClick = async (positionId: number) => {
    setCloseState(prev => new Map(prev).set(positionId, 'preview'));
    try {
      const data = await fetchClosePreview(positionId);
      setPreviews(prev => new Map(prev).set(positionId, data));
    } catch {
      setCloseState(prev => new Map(prev).set(positionId, 'idle'));
    }
  };

  const handleConfirmClose = async (positionId: number) => {
    setCloseState(prev => new Map(prev).set(positionId, 'closing'));
    try {
      const data = await closePositionManual(positionId);
      setCloseResults(prev => new Map(prev).set(positionId, data));
      setCloseState(prev => new Map(prev).set(positionId, 'done'));
      setTimeout(() => { mutatePositions(); mutateProfile(); }, 2000);
    } catch {
      setCloseState(prev => new Map(prev).set(positionId, 'idle'));
    }
  };

  const handleCancelClose = (positionId: number) => {
    setCloseState(prev => new Map(prev).set(positionId, 'idle'));
    setPreviews(prev => { const m = new Map(prev); m.delete(positionId); return m; });
  };

  const handleWithdraw = async () => {
    if (!withdrawAddr.trim() || !withdrawAmt.trim()) return;
    const amt = parseFloat(withdrawAmt);
    if (isNaN(amt) || amt <= 0) return;
    setWithdrawing(true);
    setWithdrawResult(null);
    try {
      const res = await withdrawUsdc(withdrawAddr.trim(), amt);
      if (res.success) {
        setWithdrawResult({ success: true, message: `Sent $${amt.toFixed(2)} USDC.e`, explorer: res.explorer });
        setWithdrawAmt('');
      } else {
        setWithdrawResult({ success: false, message: res.error || 'Failed' });
      }
    } catch {
      setWithdrawResult({ success: false, message: 'Network error' });
    } finally { setWithdrawing(false); }
  };

  const allActivity = activityData?.activity ?? pm?.activity ?? [];
  const actBuys = activityData?.buys ?? allActivity.filter(a => a.type === 'BUY').length;
  const actSells = activityData?.sells ?? allActivity.filter(a => a.type === 'SELL').length;
  const actTotalSpent = activityData?.total_spent ?? 0;
  const actTotalReceived = activityData?.total_received ?? 0;
  const filteredActivity = allActivity.filter(
    a => activityFilter === 'all' || a.type === activityFilter
  );

  // ════════════════════════════════ RENDER ════════════════════════════════

  return (
    <div className="h-full flex" style={{ background: 'var(--bg)' }}>

      {/* ════ SIDEBAR (desktop) ════ */}
      <aside className="hidden md:flex flex-col w-14 border-r flex-shrink-0 items-center py-4 gap-2" style={{ borderColor: 'var(--border)', background: 'var(--bg-2)' }}>
        <div className="w-9 h-9 rounded-xl flex items-center justify-center text-[16px] font-bold mb-4" style={{ background: 'var(--blue)', color: '#fff' }}>
          P
        </div>
        {NAV_ITEMS.map(item => {
          const Icon = item.icon;
          const active = tab === item.id;
          return (
            <button
              key={item.id}
              onClick={() => setTab(item.id)}
              className={cn('w-9 h-9 rounded-xl flex items-center justify-center transition-all', active ? '' : 'hover:bg-[var(--bg-3)]')}
              style={active ? { background: 'var(--blue-bg)', color: 'var(--blue)' } : { color: 'var(--text-3)' }}
              title={item.label}
            >
              <Icon className="w-[18px] h-[18px]" />
            </button>
          );
        })}
        <div className="flex-1" />
        {status && (
          <button
            onClick={handleToggle}
            disabled={toggling}
            className={cn('w-9 h-9 rounded-xl flex items-center justify-center transition-all', toggling && 'opacity-40')}
            style={status.paused ? { background: 'var(--yellow-bg)', color: 'var(--yellow)' } : { background: 'var(--green-bg)', color: 'var(--green)' }}
            title={status.paused ? 'Resume bot' : 'Pause bot'}
          >
            {status.paused ? <Play className="w-4 h-4" /> : <Pause className="w-4 h-4" />}
          </button>
        )}
        <button
          onClick={() => setDark(!dark)}
          className="w-9 h-9 rounded-xl flex items-center justify-center transition-all hover:bg-[var(--bg-3)]"
          style={{ color: 'var(--text-3)' }}
          title={dark ? 'Light mode' : 'Dark mode'}
        >
          {dark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
        </button>
      </aside>

      {/* ════ MAIN CONTENT ════ */}
      <main className="flex-1 flex flex-col min-w-0">

        {/* Top bar */}
        <header className="flex-shrink-0 h-12 px-4 md:px-6 flex items-center justify-between border-b" style={{ borderColor: 'var(--border)' }}>
          <div className="flex items-center gap-3">
            <span className="text-[15px] font-bold tracking-tight" style={{ color: 'var(--text-1)' }}>POLYBOT</span>
            {status && (
              <span className={cn('pill mono text-[11px]', status.mode === 'LIVE' ? 'pill-red' : 'pill-yellow')}>
                {status.mode}
              </span>
            )}
            {status && (
              <div className="hidden md:flex items-center gap-1.5 ml-2">
                <div className={cn('w-2 h-2 rounded-full', status.paused ? 'bg-[var(--yellow)]' : 'bg-[var(--green)] pulse')} />
                <span className="text-[12px] font-medium" style={{ color: 'var(--text-3)' }}>
                  {status.paused ? 'Paused' : 'Active'} &middot; {status.uptime}
                </span>
              </div>
            )}
          </div>
          <div className="flex items-center gap-2">
            <button onClick={() => setDark(!dark)} className="md:hidden w-8 h-8 rounded-lg flex items-center justify-center" style={{ color: 'var(--text-3)' }}>
              {dark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
            </button>
          </div>
        </header>

        {/* Scrollable area */}
        <div className="flex-1 overflow-y-auto">

          {/* ════════ OVERVIEW TAB ════════ */}
          {tab === 'overview' && (
            <div className="max-w-5xl mx-auto px-4 md:px-6 py-6 space-y-6 animate-in">

              {/* ── Portfolio Hero ── */}
              <div className="card p-5">
                <div className="flex items-center justify-between mb-1">
                  <p className="text-[13px] font-medium" style={{ color: 'var(--text-3)' }}>Total portfolio</p>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => setShowWithdraw(!showWithdraw)}
                      className="text-[11px] px-2.5 py-1 rounded-lg transition-colors hover:bg-[var(--bg-3)]"
                      style={{ border: '1px solid var(--border)', color: 'var(--text-3)' }}
                    >
                      Withdraw
                    </button>
                    <button
                      onClick={() => { mutateProfile(); }}
                      className="w-7 h-7 rounded-lg flex items-center justify-center hover:bg-[var(--bg-3)] transition-colors"
                      style={{ color: 'var(--text-3)' }}
                      title="Refresh"
                    >
                      <RefreshCw className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
                <p className="text-[32px] font-bold mono" style={{ color: 'var(--text-1)' }}>
                  {formatUsd(pm?.total_value ?? t?.current_value ?? 0)}
                </p>
                {pm && (
                  <p className={cn('text-[14px] mono font-medium mt-0.5', pnlCls(pm.unrealized_pnl))}>
                    {sign(pm.unrealized_pnl)}{formatUsd(pm.unrealized_pnl)} unrealized
                  </p>
                )}
                <div className="mt-2">
                  <Source live={!!pm} label={pm ? 'Live from Polymarket' : 'From bot database'} age={pmAge ? `Updated ${pmAge} ago` : undefined} />
                </div>
              </div>

              {/* ── Stat Cards ── */}
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                <StatCard label="Available USDC" value={formatUsd(pm?.usdc_balance ?? bal?.exchange_usdc ?? 0)} sub="Free to bet" />
                <StatCard label="In Positions" value={formatUsd(pm?.positions_value ?? bal?.in_trades_usd ?? 0)} sub={`${pm?.positions.length ?? positions?.count ?? 0} active`} />
                <StatCard label="Realized P&L" value={`${sign(t?.realized_pnl ?? 0)}${formatUsd(t?.realized_pnl ?? 0)}`} color={t?.realized_pnl ?? 0} sub="Confirmed exits only" />
                <StatCard label="Unrealized P&L" value={`${sign(pm?.unrealized_pnl ?? t?.unrealized_pnl ?? 0)}${formatUsd(pm?.unrealized_pnl ?? t?.unrealized_pnl ?? 0)}`} color={pm?.unrealized_pnl ?? t?.unrealized_pnl ?? 0} sub="Mark-to-market" />
              </div>

              {/* ── Cost Breakdown (collapsible) ── */}
              <div className="card overflow-hidden">
                <button
                  onClick={() => setShowCosts(!showCosts)}
                  className="w-full px-4 py-3 flex items-center justify-between transition-colors hover:bg-[var(--bg-hover)]"
                >
                  <span className="text-[13px] font-medium" style={{ color: 'var(--text-2)' }}>
                    {showCosts ? <ChevronDown className="w-3.5 h-3.5 inline mr-1.5" /> : <ChevronRight className="w-3.5 h-3.5 inline mr-1.5" />}
                    Show cost breakdown
                  </span>
                  <span className={cn('mono text-[12px] font-semibold', pnlCls(tc?.return_usd ?? 0))}>
                    Net: {sign(tc?.return_usd ?? 0)}{formatUsd(tc?.return_usd ?? 0)} ({formatPct(tc?.return_pct ?? 0)})
                  </span>
                </button>
                {showCosts && (
                  <div className="px-4 pb-4 pt-1 space-y-1.5 border-t" style={{ borderColor: 'var(--border)' }}>
                    {[
                      ['Apple Pay total', formatUsd(tc?.total_paid ?? 0)],
                      ['MoonPay fees', `-${formatUsd(tc?.moonpay_fees ?? 0)}`],
                      ['Swap + gas fees', `-${formatUsd(tc?.swap_gas_fees ?? 0)}`],
                      ['Crypto received', formatUsd(tc?.crypto_received ?? 0)],
                      ['Current value', formatUsd(pm?.total_value ?? t?.current_value ?? 0)],
                    ].map(([label, val]) => (
                      <div key={label} className="flex justify-between text-[13px]">
                        <span style={{ color: 'var(--text-3)' }}>{label}</span>
                        <span className="mono font-medium" style={{ color: 'var(--text-1)' }}>{val}</span>
                      </div>
                    ))}
                    <div className="pt-2 mt-2 border-t flex justify-between text-[13px]" style={{ borderColor: 'var(--border)' }}>
                      <span className="font-medium" style={{ color: 'var(--text-2)' }}>Net (incl fees)</span>
                      <span className={cn('mono font-bold', pnlCls(tc?.return_usd ?? 0))}>
                        {sign(tc?.return_usd ?? 0)}{formatUsd(tc?.return_usd ?? 0)} ({formatPct(tc?.return_pct ?? 0)})
                      </span>
                    </div>
                    <div className="flex justify-between text-[13px]">
                      <span className="font-medium" style={{ color: 'var(--text-2)' }}>Trading P&L only</span>
                      <span className={cn('mono font-bold', pnlCls(t?.return_usd ?? 0))}>
                        {sign(t?.return_usd ?? 0)}{formatUsd(t?.return_usd ?? 0)} ({formatPct(t?.return_pct ?? 0)})
                      </span>
                    </div>
                  </div>
                )}
              </div>

              {/* ── Open Positions (from Polymarket live) ── */}
              <div className="card overflow-hidden">
                <div className="px-4 py-3 flex items-center justify-between border-b" style={{ borderColor: 'var(--border)' }}>
                  <div className="flex items-center gap-2">
                    <span className="text-[14px] font-semibold" style={{ color: 'var(--text-1)' }}>Open Positions</span>
                    <span className="mono text-[12px]" style={{ color: 'var(--text-3)' }}>
                      {pm?.positions.length ?? positions?.count ?? 0} active &middot; {formatUsd(pm?.positions_value ?? bal?.in_trades_usd ?? 0)} value
                    </span>
                  </div>
                  <Source live={!!pm} label={pm ? 'Polymarket live' : 'Bot DB'} />
                </div>

                {/* Polymarket live positions */}
                {pm && pm.positions.length > 0 && (
                  <div className="divide-y" style={{ borderColor: 'var(--border)' }}>
                    {pm.positions.map((p, i) => (
                      <div key={p.condition_id || i} className={cn('px-4 py-3.5 transition-colors', p.pnl > 0 ? 'row-win' : p.pnl < 0 ? 'row-loss' : 'hover:bg-[var(--bg-hover)]')}>
                        <div className="flex items-center gap-3">
                          <span className={cn('pill mono text-[11px] font-bold w-10 justify-center flex-shrink-0', p.side === 'YES' ? 'pill-green' : 'pill-red')}>
                            {p.side}
                          </span>
                          <div className="flex-1 min-w-0">
                            <p className="text-[13px] font-medium truncate" style={{ color: 'var(--text-1)' }}>{p.market}</p>
                            <p className="text-[11px] mono" style={{ color: 'var(--text-3)' }}>
                              {p.shares} shares &middot; entry {p.avg_price_cents}c &middot; now {p.current_price_cents}c
                            </p>
                          </div>
                          <div className="text-right shrink-0">
                            <p className={cn('text-[15px] font-bold mono', pnlCls(p.pnl))}>
                              {sign(p.pnl)}{formatUsd(p.pnl)}
                            </p>
                            <p className={cn('text-[11px] mono font-medium', pnlCls(p.pnl_pct))}>
                              {formatPct(p.pnl_pct)}
                            </p>
                          </div>
                        </div>
                        {/* Progress bar */}
                        <div className="mt-2 flex items-center gap-3">
                          <div className="flex-1 h-1.5 rounded-full overflow-hidden" style={{ background: 'var(--bg-3)' }}>
                            <div
                              className="h-full rounded-full transition-all"
                              style={{
                                width: `${Math.min(100, Math.max(0, 50 + p.pnl_pct))}%`,
                                background: p.pnl_pct >= 0 ? 'var(--green)' : 'var(--red)',
                              }}
                            />
                          </div>
                          <div className="flex items-center gap-2">
                            <span className="mono text-[11px]" style={{ color: 'var(--text-3)' }}>
                              Cost: {formatUsd(p.cost)} &middot; Value: {formatUsd(p.value)}
                            </span>
                            {p.slug && (
                              <a
                                href={`https://polymarket.com/event/${p.slug}`}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="text-[11px] inline-flex items-center gap-0.5 hover:underline"
                                style={{ color: 'var(--blue)' }}
                              >
                                View <ExternalLink className="w-3 h-3" />
                              </a>
                            )}
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {/* Bot DB positions (fallback or additional) */}
                {(!pm || pm.positions.length === 0) && positions && positions.positions.length > 0 && (
                  <div className="divide-y" style={{ borderColor: 'var(--border)' }}>
                    {positions.positions.map(p => {
                      const pid = typeof p.id === 'string' ? parseInt(p.id) : p.id;
                      const cs = closeState.get(pid) ?? 'idle';
                      const prev = previews.get(pid);
                      const cres = closeResults.get(pid);
                      return (
                        <div key={p.id} className={cn('px-4 py-3 transition-colors', p.pnl_usd > 0 ? 'row-win' : p.pnl_usd < 0 ? 'row-loss' : 'hover:bg-[var(--bg-hover)]')}>
                          <div className="flex items-center gap-3">
                            <span className={cn('pill mono text-[11px] font-bold w-10 justify-center flex-shrink-0', p.side.toUpperCase() === 'YES' ? 'pill-green' : 'pill-red')}>
                              {p.side}
                            </span>
                            <div className="flex-1 min-w-0">
                              <p className="text-[13px] font-medium truncate" style={{ color: 'var(--text-1)' }}>{truncate(p.market, 60)}</p>
                              <p className="text-[11px] mono" style={{ color: 'var(--text-3)' }}>
                                {cents(p.entry_price)} &rarr; <span className={pnlCls(p.current_price - p.entry_price)}>{cents(p.current_price)}</span>
                                <span className="ml-2">{p.held}</span>
                              </p>
                            </div>
                            <div className="text-right shrink-0">
                              <p className={cn('text-[15px] font-bold mono', pnlCls(p.pnl_usd))}>{sign(p.pnl_usd)}{formatUsd(p.pnl_usd)}</p>
                              <p className={cn('text-[12px] mono font-medium', pnlCls(p.pnl_percent))}>{formatPct(p.pnl_percent)}</p>
                            </div>
                          </div>

                          {/* Close flow */}
                          {cs === 'idle' && (
                            <div className="mt-2 flex justify-end">
                              <button onClick={() => handleCloseClick(pid)} className="text-[12px] px-3 py-1.5 rounded-lg transition-colors hover:bg-[var(--bg-3)]" style={{ border: '1px solid var(--border)', color: 'var(--text-3)' }}>
                                Close position
                              </button>
                            </div>
                          )}
                          {cs === 'preview' && prev && (
                            <div className="mt-3 p-3 rounded-lg" style={{ background: 'var(--bg-2)', border: '1px solid var(--border)' }}>
                              <p className="text-[12px] mb-2" style={{ color: 'var(--text-3)' }}>Confirm close (FOK order)</p>
                              <div className="flex justify-between items-center mb-2">
                                <span className="text-[13px] mono" style={{ color: 'var(--text-2)' }}>{prev.entry_cents}c &rarr; {prev.current_cents}c</span>
                                <span className={cn('text-[15px] font-bold mono', pnlCls(prev.pnl_usd))}>{sign(prev.pnl_usd)}{formatUsd(prev.pnl_usd)} ({formatPct(prev.pnl_percent)})</span>
                              </div>
                              <p className="text-[11px] mono mb-3" style={{ color: 'var(--text-3)' }}>
                                {prev.actual_shares.toFixed(2)} shares &middot; exit value {formatUsd(prev.exit_value)}
                                {!prev.shares_match && <span className="ml-2" style={{ color: 'var(--yellow)' }}>Balance mismatch: {prev.actual_shares.toFixed(4)} of {prev.db_shares.toFixed(4)}</span>}
                              </p>
                              <div className="flex gap-2">
                                <button onClick={() => handleConfirmClose(pid)} className="text-[12px] px-4 py-1.5 rounded-lg font-semibold text-white" style={{ background: prev.will_profit ? 'var(--green)' : 'var(--red)' }}>Confirm close</button>
                                <button onClick={() => handleCancelClose(pid)} className="text-[12px] px-3 py-1.5 rounded-lg transition-colors hover:bg-[var(--bg-3)]" style={{ border: '1px solid var(--border)', color: 'var(--text-3)' }}>Cancel</button>
                              </div>
                            </div>
                          )}
                          {cs === 'preview' && !prev && <p className="mt-2 text-[12px]" style={{ color: 'var(--text-3)' }}>Loading preview...</p>}
                          {cs === 'closing' && <p className="mt-2 text-[12px]" style={{ color: 'var(--text-3)' }}>Placing FOK sell order...</p>}
                          {cs === 'done' && cres && (
                            <div className={cn('mt-3 p-3 rounded-lg text-[12px] font-medium', cres.pnl_usd >= 0 ? 'bg-[var(--green-bg)]' : 'bg-[var(--red-bg)]')}>
                              {cres.status === 'closed' && <span className={pnlCls(cres.pnl_usd)}>{cres.message}</span>}
                              {cres.status === 'phantom' && <span style={{ color: 'var(--yellow)' }}>{cres.message}</span>}
                              {cres.status === 'failed' && <span style={{ color: 'var(--red)' }}>Failed: {cres.message}</span>}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}

                {!pm?.positions.length && !positions?.positions.length && (
                  <p className="px-4 py-6 text-center text-[13px]" style={{ color: 'var(--text-3)' }}>No open positions</p>
                )}
              </div>

              {/* ── Activity (from Polymarket live) ── */}
              <div className="card overflow-hidden">
                <div className="px-4 py-3 flex items-center justify-between border-b" style={{ borderColor: 'var(--border)' }}>
                  <div className="flex items-center gap-2">
                    <span className="text-[14px] font-semibold" style={{ color: 'var(--text-1)' }}>Activity</span>
                    <span className="text-[12px] mono" style={{ color: 'var(--text-3)' }}>
                      {actBuys} buy{actBuys !== 1 ? 's' : ''} &middot; {actSells} sell{actSells !== 1 ? 's' : ''}
                    </span>
                    <Source live={!!activityData || !!pm} label="from Polymarket" />
                  </div>
                  <div className="flex gap-1">
                    {(['all', 'BUY', 'SELL'] as const).map(f => (
                      <button
                        key={f}
                        onClick={() => setActivityFilter(f)}
                        className={cn('text-[11px] px-2.5 py-1 rounded-lg font-medium transition-colors', activityFilter === f ? '' : 'hover:bg-[var(--bg-3)]')}
                        style={activityFilter === f ? { background: 'var(--blue-bg)', color: 'var(--blue)' } : { color: 'var(--text-3)' }}
                      >
                        {f === 'all' ? `All ${allActivity.length}` : f === 'BUY' ? `Buys ${actBuys}` : `Sells ${actSells}`}
                      </button>
                    ))}
                  </div>
                </div>

                {/* Summary bar */}
                <div className="px-4 py-2.5 border-b flex items-center gap-1 text-[12px]" style={{ borderColor: 'var(--border)', background: 'var(--bg-2)' }}>
                  <span style={{ color: 'var(--text-3)' }}>Total spent:</span>
                  <span className="mono font-semibold" style={{ color: 'var(--text-1)' }}>{formatUsd(actTotalSpent)}</span>
                  <span style={{ color: 'var(--text-3)' }}>&middot; Total returned:</span>
                  <span className="mono font-semibold" style={{ color: 'var(--text-1)' }}>{formatUsd(actTotalReceived)}</span>
                  <span style={{ color: 'var(--text-3)' }}>&middot;</span>
                  {actSells === 0
                    ? <span style={{ color: 'var(--text-3)' }}>No sells yet &mdash; all positions still open</span>
                    : <span className={cn('mono font-semibold', pnlCls(actTotalReceived - actTotalSpent))}>
                        Net: {sign(actTotalReceived - actTotalSpent)}{formatUsd(actTotalReceived - actTotalSpent)}
                      </span>
                  }
                </div>

                <div className="divide-y" style={{ borderColor: 'var(--border)' }}>
                  {filteredActivity.length === 0 && (
                    <p className="px-4 py-8 text-center text-[13px]" style={{ color: 'var(--text-3)' }}>
                      No {activityFilter === 'SELL' ? 'sell' : activityFilter === 'BUY' ? 'buy' : ''} activity yet
                    </p>
                  )}
                  {filteredActivity.map((a, i) => (
                    <div key={`${a.tx_hash}-${i}`} className="px-4 py-3 flex items-center gap-3 transition-colors hover:bg-[var(--bg-hover)]">
                      <span className={cn('pill mono text-[11px] font-bold w-10 justify-center flex-shrink-0', a.type === 'BUY' ? 'pill-green' : 'pill-red')}>
                        {a.type}
                      </span>
                      <div className="flex-1 min-w-0">
                        <p className="text-[13px] font-medium truncate" style={{ color: 'var(--text-1)' }}>{truncate(a.market, 52)}</p>
                        <p className="text-[11px] mono" style={{ color: 'var(--text-3)' }}>
                          {a.outcome} &middot; {a.shares} shares @ {a.price_cents}c
                          {a.timestamp > 0 && <> &middot; {timeAgo((Date.now() / 1000) - a.timestamp)} ago</>}
                        </p>
                      </div>
                      <div className="text-right shrink-0 flex items-center gap-2.5">
                        <span className={cn('mono text-[14px] font-semibold', a.type === 'SELL' ? 'c-green' : '')} style={a.type !== 'SELL' ? { color: 'var(--text-1)' } : undefined}>
                          {formatUsd(a.amount)}
                        </span>
                        {a.tx_hash && (
                          <a
                            href={`https://polygonscan.com/tx/${a.tx_hash}`}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="text-[10px] inline-flex items-center gap-0.5 hover:underline"
                            style={{ color: 'var(--blue)' }}
                          >
                            View <ExternalLink className="w-3 h-3" />
                          </a>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* ── Withdraw (collapsible) ── */}
              {showWithdraw && (
                <div className="card overflow-hidden animate-in">
                  <div className="px-4 py-3 flex items-center justify-between border-b" style={{ borderColor: 'var(--border)' }}>
                    <div className="flex items-center gap-2">
                      <ArrowUpRight className="w-4 h-4" style={{ color: 'var(--text-3)' }} />
                      <span className="text-[14px] font-semibold" style={{ color: 'var(--text-1)' }}>Withdraw USDC.e</span>
                    </div>
                    <button onClick={() => setShowWithdraw(false)} className="w-7 h-7 rounded-lg flex items-center justify-center hover:bg-[var(--bg-3)]" style={{ color: 'var(--text-3)' }}>
                      <X className="w-4 h-4" />
                    </button>
                  </div>
                  <div className="p-4 space-y-3">
                    <p className="text-[12px]" style={{ color: 'var(--text-3)' }}>
                      Available: <span className="mono font-medium" style={{ color: 'var(--text-1)' }}>{formatUsd(pm?.usdc_balance ?? bal?.exchange_usdc ?? 0)}</span>
                      <span className="ml-2">Positions must be closed to free USDC</span>
                    </p>
                    <input
                      type="text" placeholder="Recipient address (0x...)" value={withdrawAddr}
                      onChange={e => setWithdrawAddr(e.target.value)}
                      className="w-full px-3 py-2.5 rounded-lg text-[13px] mono"
                      style={{ background: 'var(--bg-2)', border: '1px solid var(--border)', color: 'var(--text-1)' }}
                    />
                    <div className="flex gap-2">
                      <input
                        type="number" placeholder="Amount USD" value={withdrawAmt}
                        onChange={e => setWithdrawAmt(e.target.value)} step="0.01" min="0"
                        className="flex-1 px-3 py-2.5 rounded-lg text-[13px] mono"
                        style={{ background: 'var(--bg-2)', border: '1px solid var(--border)', color: 'var(--text-1)' }}
                      />
                      <button
                        onClick={() => setWithdrawAmt(String((pm?.usdc_balance ?? bal?.exchange_usdc ?? 0).toFixed(2)))}
                        className="px-4 py-2.5 rounded-lg text-[12px] font-semibold transition-colors hover:opacity-80"
                        style={{ background: 'var(--bg-3)', color: 'var(--text-2)' }}
                      >MAX</button>
                    </div>
                    <button
                      onClick={handleWithdraw}
                      disabled={withdrawing || !withdrawAddr.trim() || !withdrawAmt.trim()}
                      className={cn('w-full py-2.5 rounded-lg text-[13px] font-semibold transition-all text-white', (withdrawing || !withdrawAddr.trim() || !withdrawAmt.trim()) ? 'opacity-50 cursor-not-allowed' : 'hover:opacity-90')}
                      style={{ background: 'var(--blue)' }}
                    >
                      {withdrawing ? 'Sending...' : 'Send USDC.e'}
                    </button>
                    {withdrawResult && (
                      <div className={cn('p-3 rounded-lg text-[12px]', withdrawResult.success ? 'bg-[var(--green-bg)]' : 'bg-[var(--red-bg)]')}>
                        <p style={{ color: withdrawResult.success ? 'var(--green)' : 'var(--red)' }}>{withdrawResult.message}</p>
                        {withdrawResult.explorer && (
                          <a href={withdrawResult.explorer} target="_blank" rel="noopener noreferrer" className="underline mt-1 inline-flex items-center gap-1" style={{ color: 'var(--blue)' }}>
                            View on Polygonscan <ExternalLink className="w-3 h-3" />
                          </a>
                        )}
                      </div>
                    )}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* ════════ MARKETS TAB ════════ */}
          {tab === 'markets' && (
            <div className="max-w-5xl mx-auto px-4 md:px-6 py-6 space-y-6 animate-in">

              {/* Search */}
              <div className="relative">
                <Search className="absolute left-4 top-1/2 -translate-y-1/2 w-5 h-5" style={{ color: 'var(--text-3)' }} />
                <input
                  type="text"
                  placeholder="Search Polymarket markets..."
                  value={query}
                  onChange={e => setQuery(e.target.value)}
                  onKeyDown={e => e.key === 'Enter' && handleSearch()}
                  className="w-full pl-12 pr-4 py-3.5 rounded-xl text-[14px] focus:outline-none transition-all"
                  style={{ background: 'var(--bg-2)', border: '1px solid var(--border)', color: 'var(--text-1)' }}
                />
                {query && (
                  <button onClick={() => { setQuery(''); setResults([]); }} className="absolute right-4 top-1/2 -translate-y-1/2" style={{ color: 'var(--text-3)' }}>
                    <X className="w-4 h-4" />
                  </button>
                )}
              </div>

              {searching && <p className="text-[13px] text-center py-4" style={{ color: 'var(--text-3)' }}>Searching...</p>}

              {/* Search Results */}
              {results.length > 0 && (
                <div className="card overflow-hidden">
                  <div className="px-4 py-3 border-b" style={{ borderColor: 'var(--border)' }}>
                    <span className="text-[14px] font-semibold" style={{ color: 'var(--text-1)' }}>Search Results</span>
                    <span className="mono text-[12px] ml-2" style={{ color: 'var(--text-3)' }}>{results.length}</span>
                  </div>
                  <div className="divide-y" style={{ borderColor: 'var(--border)' }}>
                    {results.map(r => (
                      <div key={r.condition_id} className="px-4 py-3 flex items-center gap-4 transition-colors hover:bg-[var(--bg-hover)]">
                        <div className="flex-1 min-w-0">
                          <p className="text-[13px] font-medium truncate" style={{ color: 'var(--text-1)' }}>{r.question}</p>
                          <p className="text-[11px] mono mt-0.5" style={{ color: 'var(--text-3)' }}>
                            Vol: {formatUsd(r.volume_24h)} &middot; Liq: {formatUsd(r.liquidity)}
                            {r.end_date && <> &middot; Ends: {new Date(r.end_date).toLocaleDateString()}</>}
                          </p>
                        </div>
                        <div className="flex items-center gap-2 shrink-0">
                          {/* Probability bar */}
                          <div className="w-24 h-2 rounded-full overflow-hidden" style={{ background: 'var(--bg-3)' }}>
                            <div className="h-full rounded-full" style={{ width: `${r.yes_price * 100}%`, background: 'var(--green)' }} />
                          </div>
                          <span className="mono text-[12px] font-semibold w-10 text-right" style={{ color: 'var(--text-1)' }}>
                            {Math.round(r.yes_price * 100)}%
                          </span>
                        </div>
                        <div className="flex gap-1.5 shrink-0">
                          <button
                            onClick={() => setSelectedMarket(r)}
                            className="text-[11px] px-3 py-1.5 rounded-lg font-semibold transition-colors"
                            style={{ background: 'var(--green-bg)', color: 'var(--green)' }}
                          >
                            YES {Math.round(r.yes_price * 100)}c
                          </button>
                          <button
                            onClick={() => setSelectedMarket(r)}
                            className="text-[11px] px-3 py-1.5 rounded-lg font-semibold transition-colors"
                            style={{ background: 'var(--red-bg)', color: 'var(--red)' }}
                          >
                            NO {Math.round(r.no_price * 100)}c
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Bot Opportunities */}
              {(opportunities?.opportunities || []).length > 0 && (
                <div className="card overflow-hidden">
                  <div className="px-4 py-3 flex items-center justify-between border-b" style={{ borderColor: 'var(--border)' }}>
                    <div className="flex items-center gap-2">
                      <span className="text-[14px] font-semibold" style={{ color: 'var(--text-1)' }}>Bot Opportunities</span>
                      <span className="mono text-[12px]" style={{ color: 'var(--text-3)' }}>
                        {opportunities?.count ?? 0} found
                      </span>
                    </div>
                    <Source live={false} label="Bot scanner" />
                  </div>
                  <div className="divide-y" style={{ borderColor: 'var(--border)' }}>
                    {(opportunities?.opportunities || []).slice(0, 10).map((opp, i) => (
                      <div key={i} className="px-4 py-3 flex items-center gap-3">
                        <span className={cn('pill mono text-[11px] font-bold w-10 justify-center flex-shrink-0', opp.side === 'YES' ? 'pill-green' : 'pill-red')}>
                          {opp.side}
                        </span>
                        <div className="flex-1 min-w-0">
                          <p className="text-[13px] font-medium truncate" style={{ color: 'var(--text-1)' }}>{opp.market}</p>
                          <p className="text-[11px] mono" style={{ color: 'var(--text-3)' }}>
                            Edge: {opp.edge.toFixed(1)}% &middot; Conv: {(opp.conviction * 100).toFixed(0)}% &middot; Liq: {formatUsd(opp.liquidity_usd)}
                          </p>
                        </div>
                        <div className="text-right shrink-0">
                          <p className="text-[13px] mono font-semibold" style={{ color: 'var(--text-1)' }}>{cents(opp.probability)}</p>
                          <p className="text-[11px] mono" style={{ color: 'var(--text-3)' }}>Bet: {formatUsd(opp.suggested_size_usd)}</p>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* My Activity (in Markets tab) */}
              <div className="card overflow-hidden">
                <div className="px-4 py-3 flex items-center justify-between border-b" style={{ borderColor: 'var(--border)' }}>
                  <div className="flex items-center gap-2">
                    <span className="text-[14px] font-semibold" style={{ color: 'var(--text-1)' }}>My Activity</span>
                    <span className="text-[12px] mono" style={{ color: 'var(--text-3)' }}>
                      {actBuys} buy{actBuys !== 1 ? 's' : ''} &middot; {actSells} sell{actSells !== 1 ? 's' : ''}
                    </span>
                    <Source live={!!activityData || !!pm} label="Polymarket" />
                  </div>
                </div>
                <div className="px-4 py-2.5 border-b text-[12px]" style={{ borderColor: 'var(--border)', background: 'var(--bg-2)' }}>
                  <span style={{ color: 'var(--text-3)' }}>Spent: </span>
                  <span className="mono font-semibold" style={{ color: 'var(--text-1)' }}>{formatUsd(actTotalSpent)}</span>
                  <span style={{ color: 'var(--text-3)' }}> &middot; Returned: </span>
                  <span className="mono font-semibold" style={{ color: 'var(--text-1)' }}>{formatUsd(actTotalReceived)}</span>
                  {actSells === 0 && <span style={{ color: 'var(--text-3)' }}> &middot; No sells yet</span>}
                </div>
                <div className="divide-y" style={{ borderColor: 'var(--border)' }}>
                  {allActivity.length === 0 && (
                    <p className="px-4 py-6 text-center text-[13px]" style={{ color: 'var(--text-3)' }}>No activity yet</p>
                  )}
                  {allActivity.slice(0, 10).map((a, i) => (
                    <div key={`mkt-${a.tx_hash}-${i}`} className="px-4 py-2.5 flex items-center gap-3 transition-colors hover:bg-[var(--bg-hover)]">
                      <span className={cn('pill mono text-[11px] font-bold w-10 justify-center flex-shrink-0', a.type === 'BUY' ? 'pill-green' : 'pill-red')}>
                        {a.type}
                      </span>
                      <div className="flex-1 min-w-0">
                        <p className="text-[13px] font-medium truncate" style={{ color: 'var(--text-1)' }}>{truncate(a.market, 50)}</p>
                        <p className="text-[11px] mono" style={{ color: 'var(--text-3)' }}>
                          {a.outcome} &middot; {a.shares} shares @ {a.price_cents}c
                          {a.timestamp > 0 && <> &middot; {timeAgo((Date.now() / 1000) - a.timestamp)} ago</>}
                        </p>
                      </div>
                      <div className="text-right shrink-0 flex items-center gap-2">
                        <span className="mono text-[13px] font-semibold" style={{ color: 'var(--text-1)' }}>{formatUsd(a.amount)}</span>
                        {a.tx_hash && (
                          <a href={`https://polygonscan.com/tx/${a.tx_hash}`} target="_blank" rel="noopener noreferrer"
                            className="text-[10px] hover:underline" style={{ color: 'var(--blue)' }}>
                            View <ExternalLink className="w-3 h-3 inline" />
                          </a>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* ════════ STOCKS TAB ════════ */}
          {tab === 'stocks' && (
            <div className="max-w-5xl mx-auto px-4 md:px-6 py-6 space-y-6 animate-in">

              {/* Connection Status */}
              <div className="card p-4 flex items-center gap-4">
                <div className="flex items-center gap-2">
                  <div className={cn('w-2 h-2 rounded-full', stocksStatus?.enabled ? 'bg-[var(--green)] pulse' : 'bg-[var(--text-3)]')} />
                  <span className="text-[13px] font-medium" style={{ color: 'var(--text-1)' }}>
                    Alpaca {stocksStatus?.paper ? 'Paper' : 'Live'}
                  </span>
                </div>
                {stockStats && (
                  <span className="mono text-[12px]" style={{ color: 'var(--text-3)' }}>
                    {stockStats.positions}/{stockStats.max_positions} positions &middot; {formatUsd(stockStats.exposure_usd)}/{formatUsd(stockStats.max_exposure_usd)}
                  </span>
                )}
              </div>

              {/* Stock Positions */}
              {(stockPositions?.positions || []).length > 0 && (
                <div className="card overflow-hidden">
                  <div className="px-4 py-3 border-b" style={{ borderColor: 'var(--border)' }}>
                    <span className="text-[14px] font-semibold" style={{ color: 'var(--text-1)' }}>Stock Positions</span>
                  </div>
                  <div className="divide-y" style={{ borderColor: 'var(--border)' }}>
                    {(stockPositions?.positions || []).map(p => (
                      <div key={p.id} className={cn('px-4 py-3 flex items-center gap-4 group transition-colors', p.pnl_usd > 0 ? 'row-win' : p.pnl_usd < 0 ? 'row-loss' : 'hover:bg-[var(--bg-hover)]')}>
                        <span className="pill pill-blue mono text-[11px] font-bold w-12 justify-center flex-shrink-0">{p.symbol}</span>
                        <div className="flex-1 min-w-0">
                          <p className="text-[13px] font-medium truncate" style={{ color: 'var(--text-1)' }}>{p.label || p.symbol}</p>
                          <p className="text-[11px] mono" style={{ color: 'var(--text-3)' }}>
                            {formatUsd(p.entry_price)} &rarr; {formatUsd(p.current_price)} &middot; {p.shares} shares &middot; {p.held}
                          </p>
                        </div>
                        <div className="text-right shrink-0">
                          <p className={cn('text-[15px] font-bold mono', pnlCls(p.pnl_usd))}>{sign(p.pnl_usd)}{formatUsd(p.pnl_usd)}</p>
                          <p className={cn('text-[12px] mono font-medium', pnlCls(p.pnl_percent))}>{formatPct(p.pnl_percent)}</p>
                        </div>
                        <button
                          onClick={() => handleCloseStock(p.id)}
                          disabled={closingId === p.id}
                          className="w-7 h-7 rounded-lg flex items-center justify-center opacity-0 group-hover:opacity-100 transition-all hover:bg-[var(--red-bg)]"
                          style={{ color: 'var(--red)' }}
                        >
                          <X className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Politician Trades */}
              {(politicians?.trades || []).length > 0 && (
                <div className="card overflow-hidden">
                  <div className="px-4 py-3 border-b" style={{ borderColor: 'var(--border)' }}>
                    <span className="text-[14px] font-semibold" style={{ color: 'var(--text-1)' }}>Politician Trades</span>
                    <span className="mono text-[12px] ml-2" style={{ color: 'var(--text-3)' }}>{politicians?.count ?? 0}</span>
                  </div>
                  <div className="divide-y" style={{ borderColor: 'var(--border)' }}>
                    {(politicians?.trades || []).slice(0, 15).map((t, i) => (
                      <div key={i} className="px-4 py-3 flex items-center gap-4">
                        <span className={cn('pill mono text-[11px] font-bold w-12 justify-center flex-shrink-0', t.type === 'purchase' ? 'pill-green' : 'pill-red')}>{t.symbol}</span>
                        <div className="flex-1 min-w-0">
                          <p className="text-[13px] font-medium truncate" style={{ color: 'var(--text-1)' }}>{t.representative}</p>
                          <p className="text-[11px] mono" style={{ color: 'var(--text-3)' }}>
                            {t.type} &middot; {formatUsd(t.amount_low)}-{formatUsd(t.amount_high)} &middot; {t.date}
                          </p>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Insider Trades */}
              {(insiders?.trades || []).length > 0 && (
                <div className="card overflow-hidden">
                  <div className="px-4 py-3 border-b" style={{ borderColor: 'var(--border)' }}>
                    <span className="text-[14px] font-semibold" style={{ color: 'var(--text-1)' }}>Insider Trades</span>
                    <span className="mono text-[12px] ml-2" style={{ color: 'var(--text-3)' }}>{insiders?.count ?? 0}</span>
                  </div>
                  <div className="divide-y" style={{ borderColor: 'var(--border)' }}>
                    {(insiders?.trades || []).slice(0, 15).map((t, i) => (
                      <div key={i} className="px-4 py-3 flex items-center gap-4">
                        <span className="pill pill-blue mono text-[11px] font-bold w-12 justify-center flex-shrink-0">{t.symbol}</span>
                        <div className="flex-1 min-w-0">
                          <p className="text-[13px] font-medium truncate" style={{ color: 'var(--text-1)' }}>{t.name}</p>
                          <p className="text-[11px] mono" style={{ color: 'var(--text-3)' }}>
                            {t.shares.toLocaleString()} shares @ {formatUsd(t.price)} = {formatUsd(t.value_usd)} &middot; {t.transaction_date}
                          </p>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* ════════ CONFIG TAB ════════ */}
          {tab === 'config' && (
            <div className="max-w-5xl mx-auto px-4 md:px-6 py-6 space-y-6 animate-in">

              <div className="flex items-center gap-3">
                <span className="text-[14px] font-semibold" style={{ color: 'var(--text-1)' }}>Settings</span>
                {status && (
                  <span className={cn('pill mono text-[12px]', status.mode === 'LIVE' ? 'pill-red' : 'pill-yellow')}>{status.mode}</span>
                )}
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {/* Risk Settings */}
                {cfgData?.risk && (
                  <div className="card overflow-hidden">
                    <div className="px-4 py-3 border-b" style={{ borderColor: 'var(--border)' }}>
                      <span className="text-[14px] font-semibold" style={{ color: 'var(--text-1)' }}>Risk</span>
                    </div>
                    <div className="divide-y" style={{ borderColor: 'var(--border)' }}>
                      {Object.entries(cfgData.risk).map(([key, value]) => (
                        <div key={key} className="px-4 py-2.5 flex items-center justify-between">
                          <span className="text-[13px]" style={{ color: 'var(--text-2)' }}>{key.replace(/_/g, ' ')}</span>
                          <span className="mono text-[13px] font-medium" style={{ color: 'var(--text-1)' }}>{String(value)}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Strategy Settings */}
                {cfgData?.strategy && (
                  <div className="card overflow-hidden">
                    <div className="px-4 py-3 border-b" style={{ borderColor: 'var(--border)' }}>
                      <span className="text-[14px] font-semibold" style={{ color: 'var(--text-1)' }}>Strategy</span>
                    </div>
                    <div className="divide-y" style={{ borderColor: 'var(--border)' }}>
                      {Object.entries(cfgData.strategy).map(([key, value]) => (
                        <div key={key} className="px-4 py-2.5 flex items-center justify-between">
                          <span className="text-[13px]" style={{ color: 'var(--text-2)' }}>{key.replace(/_/g, ' ')}</span>
                          <span className="mono text-[13px] font-medium" style={{ color: 'var(--text-1)' }}>{typeof value === 'object' ? JSON.stringify(value) : String(value)}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              {/* Operational */}
              {status && (
                <div className="card overflow-hidden">
                  <div className="px-4 py-3 border-b" style={{ borderColor: 'var(--border)' }}>
                    <span className="text-[14px] font-semibold" style={{ color: 'var(--text-1)' }}>Bot Status</span>
                  </div>
                  <div className="divide-y" style={{ borderColor: 'var(--border)' }}>
                    {[
                      ['Status', status.paused ? 'Paused' : 'Running'],
                      ['Uptime', status.uptime],
                      ['Scan interval', `${status.scan_interval}s`],
                      ['Check interval', `${status.check_interval}s`],
                    ].map(([k, v]) => (
                      <div key={k} className="px-4 py-2.5 flex items-center justify-between">
                        <span className="text-[13px]" style={{ color: 'var(--text-2)' }}>{k}</span>
                        <span className="mono text-[13px] font-medium" style={{ color: k === 'Status' ? (status.paused ? 'var(--yellow)' : 'var(--green)') : 'var(--text-1)' }}>{v}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {cfgData?.stock_strategy && (
                <div className="card overflow-hidden">
                  <div className="px-4 py-3 border-b" style={{ borderColor: 'var(--border)' }}>
                    <span className="text-[14px] font-semibold" style={{ color: 'var(--text-1)' }}>Stock Strategy</span>
                  </div>
                  <div className="divide-y" style={{ borderColor: 'var(--border)' }}>
                    {Object.entries(cfgData.stock_strategy).map(([key, value]) => (
                      <div key={key} className="px-4 py-2.5 flex items-center justify-between">
                        <span className="text-[13px]" style={{ color: 'var(--text-2)' }}>{key.replace(/_/g, ' ')}</span>
                        <span className="mono text-[13px] font-medium" style={{ color: 'var(--text-1)' }}>{typeof value === 'object' ? JSON.stringify(value) : String(value)}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>

        {/* ════ MOBILE BOTTOM BAR ════ */}
        <nav className="md:hidden flex-shrink-0 border-t flex items-center justify-around h-14" style={{ borderColor: 'var(--border)', background: 'var(--bg)' }}>
          {NAV_ITEMS.map(item => {
            const Icon = item.icon;
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setTab(item.id)}
                className="flex flex-col items-center gap-0.5 py-1"
                style={{ color: active ? 'var(--blue)' : 'var(--text-3)' }}
              >
                <Icon className="w-5 h-5" />
                <span className="text-[10px] font-medium">{item.label}</span>
              </button>
            );
          })}
        </nav>
      </main>

      {/* ════ BET MODAL ════ */}
      {selectedMarket && (
        <BetModal
          market={selectedMarket}
          onClose={() => setSelectedMarket(null)}
          onSuccess={() => { mutatePositions(); mutateProfile(); }}
        />
      )}
    </div>
  );
}
