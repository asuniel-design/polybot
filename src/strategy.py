"""Trading strategy — realistic mode targeting mid-range markets."""
from dataclasses import dataclass
from typing import Optional, List
from src.config import config
from src.utils import logger


@dataclass
class Opportunity:
    market_id: str
    market_question: str
    token_id: str
    side: str  # YES or NO
    current_probability: float
    conviction_score: float
    suggested_size_usd: float
    expected_edge: float
    liquidity_usd: float


# Spread simulation: realistic slippage for paper trading
PAPER_SPREAD_PCT = 0.02  # 2% spread cost on entry
PAPER_EXIT_SPREAD_PCT = 0.02  # 2% spread cost on exit


class Strategy:
    """
    Realistic probability-based trading strategy.

    Targets markets in the 15-45c (YES) or 55-85c (NO) range where:
    - Liquidity is decent (tighter spreads)
    - Price movements are meaningful
    - There's actual edge, not just noise

    Avoids:
    - Extreme longshots (<10c) — wide spreads, no liquidity
    - Near-certainties (>90c) — no upside
    - Dead markets — no volume
    """

    def __init__(self):
        self.config = config.strategy
        self._bankroll = 100.0

    def set_bankroll(self, amount: float):
        self._bankroll = amount
        logger.info("Bankroll updated", amount=amount)

    def evaluate_market(
        self,
        market_id: str,
        market_question: str,
        yes_token_id: str,
        no_token_id: str,
        yes_price: float,
        no_price: float,
        liquidity_usd: float,
    ) -> Optional[Opportunity]:
        """
        Evaluate a market for trading opportunity.

        Realistic strategy:
        - BUY YES when 15c-40c (undervalued, room to grow)
        - BUY NO when 60c-85c (overvalued YES, buy cheap NO)
        - Skip extremes (<10c or >90c) — bad risk/reward
        - Require meaningful liquidity
        """
        yes_prob = yes_price
        no_prob = no_price if no_price else (1 - yes_price)

        # Skip illiquid markets (can't exit without massive slippage)
        if liquidity_usd < config.strategy.min_volume_24h_usd:
            return None

        # Skip extreme prices — bad spreads, no real edge
        if yes_prob < 0.10 or yes_prob > 0.90:
            return None

        opportunity = None

        # BUY YES: price in the 15-40c range (undervalued)
        if yes_prob < self.config.buy_yes_threshold:
            # Only if there's meaningful room — skip if barely below threshold
            if yes_prob < 0.15:
                return None  # Too cheap, wide spread will kill you

            # Conviction: how far below threshold, normalized
            distance = self.config.buy_yes_threshold - yes_prob
            conviction = distance / (self.config.buy_yes_threshold - 0.15)
            conviction = min(conviction, 1.0)

            if conviction >= self.config.min_conviction:
                edge = distance
                size = self._calculate_position_size(edge, conviction, yes_prob)

                opportunity = Opportunity(
                    market_id=market_id,
                    market_question=market_question,
                    token_id=yes_token_id,
                    side="YES",
                    current_probability=yes_prob,
                    conviction_score=round(conviction, 3),
                    suggested_size_usd=size,
                    expected_edge=edge,
                    liquidity_usd=liquidity_usd,
                )

        # BUY NO: YES price in the 60-85c range (overvalued YES → cheap NO)
        elif yes_prob > self.config.buy_no_threshold:
            if yes_prob > 0.85:
                return None  # Too expensive, NO is dirt cheap with wide spread

            distance = yes_prob - self.config.buy_no_threshold
            conviction = distance / (0.85 - self.config.buy_no_threshold)
            conviction = min(conviction, 1.0)

            if conviction >= self.config.min_conviction:
                edge = distance
                size = self._calculate_position_size(edge, conviction, no_prob)

                opportunity = Opportunity(
                    market_id=market_id,
                    market_question=market_question,
                    token_id=no_token_id,
                    side="NO",
                    current_probability=no_prob,
                    conviction_score=round(conviction, 3),
                    suggested_size_usd=size,
                    expected_edge=edge,
                    liquidity_usd=liquidity_usd,
                )

        if opportunity:
            logger.debug(
                "Opportunity found",
                market=market_question[:50],
                side=opportunity.side,
                price=opportunity.current_probability,
                conviction=opportunity.conviction_score,
                edge=f"{opportunity.expected_edge:.1%}",
                liquidity=f"${liquidity_usd:,.0f}",
            )

        return opportunity

    def _calculate_position_size(self, edge: float, conviction: float, price: float) -> float:
        """
        Position sizing based on conviction tiers and available bankroll.

        Tiers:
          High conviction  (>0.8): 25% of max position
          Med conviction   (>0.6): 15% of max position
          Low conviction   (>0.4): 10% of max position

        Always between MIN_BET ($5) and max_position_size_usd.
        Never risks more than 30% of total bankroll on one trade.
        """
        import os

        max_pos = config.risk.max_position_size_usd
        total_cap = config.risk.max_total_exposure_usd

        # Conviction tiers
        if conviction >= 0.8:
            fraction = 0.25
        elif conviction >= 0.6:
            fraction = 0.15
        else:
            fraction = 0.10

        # Scale by edge (higher edge = bigger bet, max 1.3x)
        edge_multiplier = 1.0 + min(edge, 0.3)

        raw_size = max_pos * fraction * edge_multiplier

        # Hard limits
        min_bet = float(os.getenv("MIN_BET_USD", "5.0"))
        max_bet = min(max_pos, total_cap * 0.30)

        size = round(max(min_bet, min(raw_size, max_bet)), 2)
        return size

    def rank_opportunities(self, opportunities: List[Opportunity]) -> List[Opportunity]:
        """Rank by edge * conviction * liquidity score."""
        def score(o: Opportunity) -> float:
            # Bonus for higher liquidity (easier to enter/exit)
            liq_score = min(o.liquidity_usd / 50000, 1.0)  # Cap at $50K
            return o.expected_edge * o.conviction_score * (0.5 + 0.5 * liq_score)

        return sorted(opportunities, key=score, reverse=True)


def apply_spread(price: float, direction: str = "buy") -> float:
    """Apply realistic spread to a price for paper trading."""
    if direction == "buy":
        return price * (1 + PAPER_SPREAD_PCT)  # Pay more to buy
    else:
        return price * (1 - PAPER_EXIT_SPREAD_PCT)  # Get less when selling


# Global instance
strategy = Strategy()
