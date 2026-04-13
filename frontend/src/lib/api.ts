const BASE = '';

async function get<T>(path: string): Promise<T> {
  const res = await fetch(`${BASE}${path}`);
  if (!res.ok) throw new Error(`GET ${path} failed: ${res.status}`);
  return res.json();
}

async function post<T>(path: string, body?: Record<string, unknown>): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    method: 'POST',
    headers: body ? { 'Content-Type': 'application/json' } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw new Error(`POST ${path} failed: ${res.status}`);
  return res.json();
}

// ── Status ──
export interface StatusData {
  mode: string;
  paused: boolean;
  uptime: string;
  uptime_seconds: number;
  scan_interval: number;
  check_interval: number;
  timestamp: string;
}
export const fetchStatus = () => get<StatusData>('/api/status');

// ── Positions ──
export interface Position {
  id: string;
  market: string;
  side: string;
  entry_price: number;
  current_price: number;
  size: number;
  entry_value_usd: number;
  current_value_usd: number;
  pnl_usd: number;
  pnl_percent: number;
  order_id: string;
  held_seconds: number;
  held: string;
}
export interface PositionsData {
  count: number;
  positions: Position[];
}
export const fetchPositions = () => get<PositionsData>('/api/positions');

// ── History ──
export interface Trade {
  id: string;
  market: string;
  side: string;
  entry_price: number;
  exit_price: number;
  size: number;
  entry_value_usd: number;
  pnl_usd: number;
  pnl_percent: number;
  status: string;
  entry_time: string;
  exit_time: string;
  won: boolean;
}
export interface HistoryData {
  count: number;
  trades: Trade[];
}
export const fetchHistory = () => get<HistoryData>('/api/history');

// ── Opportunities ──
export interface Opportunity {
  market: string;
  side: string;
  probability: number;
  edge: number;
  conviction: number;
  suggested_size_usd: number;
  liquidity_usd: number;
}
export interface OpportunitiesData {
  count: number;
  tracked_markets: number;
  opportunities: Opportunity[];
}
export const fetchOpportunities = () => get<OpportunitiesData>('/api/opportunities');

// ── Stats ──
export interface StatsData {
  daily: {
    date: string;
    total_trades: number;
    winning_trades: number;
    losing_trades: number;
    total_pnl_usd: number;
    win_rate: number;
  };
  exposure: {
    current_usd: number;
    max_usd: number;
    utilization_percent: number;
  };
  positions: {
    open: number;
    max: number;
  };
}
export const fetchStats = () => get<StatsData>('/api/stats');

// ── Config ──
export interface ConfigData {
  risk: Record<string, unknown>;
  strategy: Record<string, unknown>;
  stock_strategy?: Record<string, unknown>;
}
export const fetchConfig = () => get<ConfigData>('/api/config');

// ── Wallet ──
export interface WalletTrading {
  base_usd: number;
  current_value: number;
  return_usd: number;
  return_pct: number;
  realized_pnl: number;
  unrealized_pnl: number;
}
export interface WalletTrueCost {
  total_paid: number;
  moonpay_fees: number;
  swap_gas_fees: number;
  total_fees: number;
  crypto_received: number;
  current_value: number;
  return_usd: number;
  return_pct: number;
}
export interface WalletBalances {
  exchange_usdc: number;
  onchain_usdc: number;
  in_trades_usd: number;
  pol: number;
}
export interface WalletData {
  trading: WalletTrading;
  true_cost: WalletTrueCost;
  balances: WalletBalances;
  open_positions: number;
  price_age_seconds: number;
  price_stale: boolean;
  last_updated: string;
}
export const fetchWallet = () => get<WalletData>('/api/wallet');

// ── Search ──
export interface SearchResult {
  condition_id: string;
  question: string;
  slug: string;
  image: string;
  end_date: string;
  yes_token_id: string;
  no_token_id: string;
  yes_price: number;
  no_price: number;
  volume_24h: number;
  liquidity: number;
  accepting_orders: boolean;
  enable_order_book: boolean;
}
export interface SearchData {
  count: number;
  results: SearchResult[];
}
export const fetchSearch = (q: string) => get<SearchData>(`/api/search?q=${encodeURIComponent(q)}`);

// ── Bet ──
export interface BetPayload {
  condition_id: string;
  question: string;
  token_id: string;
  side: string;
  price: number;
  size_usd: number;
}
export interface BetResponse {
  success: boolean;
  position_id?: string;
  order_id?: string;
  mode?: string;
  message?: string;
}
export const placeBet = (payload: BetPayload) => post<BetResponse>('/api/bet', payload as unknown as Record<string, unknown>);

// ── Pause / Resume ──
export interface PauseResponse { success: boolean; paused: boolean; }
export const pauseBot = () => post<PauseResponse>('/api/pause');
export const resumeBot = () => post<PauseResponse>('/api/resume');

// ── Close position ──
export interface CloseResponse { success: boolean; message: string; }
export const closePosition = (id: string) => post<CloseResponse>(`/api/close/${id}`);

export interface ClosePreview {
  position_id: number;
  market: string;
  side: string;
  entry_price: number;
  current_price: number;
  entry_cents: number;
  current_cents: number;
  actual_shares: number;
  db_shares: number;
  shares_match: boolean;
  exit_value: number;
  entry_value: number;
  pnl_usd: number;
  pnl_percent: number;
  will_profit: boolean;
  time_held: string;
}
export const fetchClosePreview = (id: number) => get<ClosePreview>(`/api/positions/${id}/close-preview`);

export interface CloseResult {
  position_id: number;
  market: string;
  side: string;
  entry_price: number;
  exit_price: number | null;
  actual_shares: number;
  pnl_usd: number;
  pnl_percent: number;
  status: string;
  message: string;
  paper: boolean;
}
export const closePositionManual = (id: number) => post<CloseResult>(`/api/positions/${id}/close`);

// ── Stocks ──
export interface StocksStatusData {
  enabled: boolean;
  paper: boolean;
  politicians: string[];
}
export const fetchStocksStatus = () => get<StocksStatusData>('/api/stocks/status');

export interface StockPosition {
  id: string;
  symbol: string;
  label: string;
  entry_price: number;
  current_price: number;
  shares: number;
  entry_value_usd: number;
  current_value_usd: number;
  pnl_usd: number;
  pnl_percent: number;
  held: string;
}
export interface StockPositionsData {
  count: number;
  positions: StockPosition[];
}
export const fetchStockPositions = () => get<StockPositionsData>('/api/stocks/positions');

export interface StockTrade {
  id: string;
  symbol: string;
  label: string;
  entry_price: number;
  exit_price: number;
  shares: number;
  pnl_usd: number;
  pnl_percent: number;
  status: string;
  won: boolean;
}
export interface StockHistoryData {
  count: number;
  trades: StockTrade[];
}
export const fetchStockHistory = () => get<StockHistoryData>('/api/stocks/history');

export interface StockStatsData {
  exposure_usd: number;
  max_exposure_usd: number;
  positions: number;
  max_positions: number;
}
export const fetchStockStats = () => get<StockStatsData>('/api/stocks/stats');

export interface PoliticianTrade {
  symbol: string;
  representative: string;
  type: string;
  amount_low: number;
  amount_high: number;
  date: string;
}
export interface PoliticianTradesData {
  count: number;
  trades: PoliticianTrade[];
}
export const fetchPoliticianTrades = () => get<PoliticianTradesData>('/api/stocks/politicians');

export interface InsiderTrade {
  symbol: string;
  name: string;
  shares: number;
  price: number;
  value_usd: number;
  transaction_date: string;
  filing_date: string;
}
export interface InsiderTradesData {
  count: number;
  last_scan: string;
  trades: InsiderTrade[];
}
export const fetchInsiderTrades = () => get<InsiderTradesData>('/api/stocks/insiders');

export interface StockPriceData {
  symbol: string;
  price: number;
}
export const fetchStockPrice = (symbol: string) => get<StockPriceData>(`/api/stocks/price/${encodeURIComponent(symbol)}`);

export interface StockBuyResponse {
  success: boolean;
  position_id?: string;
  mode?: string;
}
export const buyStock = (symbol: string, amount_usd: number) =>
  post<StockBuyResponse>('/api/stocks/buy', { symbol, amount_usd });

export const closeStockPosition = (id: string) => post<CloseResponse>(`/api/stocks/close/${id}`);

// ── Polymarket Live Profile ──
export interface PolymarketPosition {
  market: string;
  outcome: string;
  side: string;
  shares: number;
  avg_price: number;
  avg_price_cents: number;
  current_price: number;
  current_price_cents: number;
  value: number;
  cost: number;
  pnl: number;
  pnl_pct: number;
  condition_id: string;
  slug: string;
  icon: string;
  end_date: string;
  asset: string;
}
export interface PolymarketActivity {
  type: string;
  market: string;
  outcome: string;
  shares: number;
  price: number;
  price_cents: number;
  amount: number;
  timestamp: number;
  time_iso: string;
  tx_hash: string;
  slug: string;
  icon: string;
}
export interface PolymarketProfile {
  wallet: string;
  usdc_balance: number;
  positions_value: number;
  positions_cost: number;
  unrealized_pnl: number;
  total_value: number;
  positions: PolymarketPosition[];
  activity: PolymarketActivity[];
  source: string;
  last_updated: string;
}
export const fetchPolymarketProfile = () => get<PolymarketProfile>('/api/polymarket/profile');

// ── Activity ──
export interface ActivityData {
  total: number;
  buys: number;
  sells: number;
  total_spent: number;
  total_received: number;
  net: number;
  activity: PolymarketActivity[];
}
export const fetchActivity = (limit = 50) => get<ActivityData>(`/api/polymarket/activity?limit=${limit}`);

// ── Withdraw ──
export interface WithdrawResponse {
  success: boolean;
  tx_hash?: string;
  amount?: number;
  to?: string;
  explorer?: string;
  error?: string;
}
export const withdrawUsdc = (to_address: string, amount_usd: number) =>
  post<WithdrawResponse>('/api/withdraw', { to_address, amount_usd });
