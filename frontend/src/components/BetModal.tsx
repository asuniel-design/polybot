'use client';

import { useState } from 'react';
import { cn, formatUsd } from '@/lib/utils';
import { X } from 'lucide-react';
import { placeBet, type SearchResult } from '@/lib/api';

interface BetModalProps {
  market: SearchResult;
  onClose: () => void;
  onSuccess: () => void;
}

export default function BetModal({ market, onClose, onSuccess }: BetModalProps) {
  const [side, setSide] = useState<'YES' | 'NO'>('YES');
  const [sizeUsd, setSizeUsd] = useState('10');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  const price = side === 'YES' ? market.yes_price : market.no_price;
  const tokenId = side === 'YES' ? market.yes_token_id : market.no_token_id;
  const shares = parseFloat(sizeUsd) / (price / 100);
  const potentialProfit = shares * (1 - price / 100);

  const handleSubmit = async () => {
    setError(''); setSuccess(''); setSubmitting(true);
    try {
      const res = await placeBet({
        condition_id: market.condition_id,
        question: market.question,
        token_id: tokenId,
        side,
        price: price / 100,
        size_usd: parseFloat(sizeUsd),
      });
      if (res.success) {
        setSuccess(res.message || 'Bet placed!');
        setTimeout(() => { onSuccess(); onClose(); }, 1200);
      } else { setError(res.message || 'Failed'); }
    } catch (err) { setError(err instanceof Error ? err.message : 'Error'); }
    finally { setSubmitting(false); }
  };

  return (
    <div className="fixed inset-0 z-[100] flex items-center justify-center">
      <div className="absolute inset-0 backdrop-blur-sm" style={{ background: 'rgba(0,0,0,0.4)' }} onClick={onClose} />
      <div className="relative w-full max-w-md mx-4 card overflow-hidden animate-in">
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-3.5 border-b" style={{ borderColor: 'var(--border)' }}>
          <span className="text-[14px] font-semibold" style={{ color: 'var(--text-1)' }}>Place Bet</span>
          <button onClick={onClose} className="w-7 h-7 rounded-lg flex items-center justify-center hover:bg-[var(--bg-3)] transition-colors" style={{ color: 'var(--text-3)' }}>
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5 space-y-4">
          <p className="text-[13px] leading-relaxed" style={{ color: 'var(--text-2)' }}>{market.question}</p>

          {/* Side */}
          <div className="grid grid-cols-2 gap-2">
            <button
              onClick={() => setSide('YES')}
              className={cn('py-3 rounded-lg text-[13px] font-bold mono transition-all border', side === 'YES' ? 'border-[var(--green)]' : 'border-[var(--border)] hover:border-[var(--border-2)]')}
              style={side === 'YES' ? { background: 'var(--green-bg)', color: 'var(--green)' } : { color: 'var(--text-3)' }}
            >
              YES {market.yes_price.toFixed(1)}c
            </button>
            <button
              onClick={() => setSide('NO')}
              className={cn('py-3 rounded-lg text-[13px] font-bold mono transition-all border', side === 'NO' ? 'border-[var(--red)]' : 'border-[var(--border)] hover:border-[var(--border-2)]')}
              style={side === 'NO' ? { background: 'var(--red-bg)', color: 'var(--red)' } : { color: 'var(--text-3)' }}
            >
              NO {market.no_price.toFixed(1)}c
            </button>
          </div>

          {/* Amount */}
          <div>
            <label className="block text-[12px] font-medium mb-1.5" style={{ color: 'var(--text-3)' }}>Amount (USD)</label>
            <input
              type="number" min="1" step="1" value={sizeUsd}
              onChange={e => setSizeUsd(e.target.value)}
              className="w-full border rounded-lg px-4 py-2.5 text-[14px] mono focus:outline-none transition-all"
              style={{ background: 'var(--bg-2)', borderColor: 'var(--border)', color: 'var(--text-1)' }}
              placeholder="10"
            />
          </div>

          {/* Summary */}
          <div className="rounded-lg p-4 space-y-2" style={{ background: 'var(--bg-2)' }}>
            <div className="flex justify-between text-[13px]">
              <span style={{ color: 'var(--text-3)' }}>Price</span>
              <span className="mono font-medium" style={{ color: 'var(--text-1)' }}>{price.toFixed(1)}c</span>
            </div>
            <div className="flex justify-between text-[13px]">
              <span style={{ color: 'var(--text-3)' }}>Est. Shares</span>
              <span className="mono font-medium" style={{ color: 'var(--text-1)' }}>{isFinite(shares) ? shares.toFixed(2) : '0'}</span>
            </div>
            <div className="flex justify-between text-[13px]">
              <span style={{ color: 'var(--text-3)' }}>Potential Profit</span>
              <span className="mono font-bold c-green">{isFinite(potentialProfit) ? formatUsd(potentialProfit) : '$0.00'}</span>
            </div>
          </div>

          {error && <div className="rounded-lg px-4 py-2.5 text-[13px] font-medium" style={{ background: 'var(--red-bg)', color: 'var(--red)' }}>{error}</div>}
          {success && <div className="rounded-lg px-4 py-2.5 text-[13px] font-medium" style={{ background: 'var(--green-bg)', color: 'var(--green)' }}>{success}</div>}

          <button
            onClick={handleSubmit}
            disabled={submitting || !sizeUsd || parseFloat(sizeUsd) <= 0}
            className={cn('w-full py-3 rounded-lg text-[14px] font-bold transition-all text-white', (submitting || !sizeUsd || parseFloat(sizeUsd) <= 0) && 'opacity-50 cursor-not-allowed')}
            style={{ background: side === 'YES' ? 'var(--green)' : 'var(--red)' }}
          >
            {submitting ? 'Placing...' : `Buy ${side}`}
          </button>
        </div>
      </div>
    </div>
  );
}
