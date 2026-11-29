"""Illustrative research valuations, never a floor or a trade instruction."""
from math import isfinite
from dataclasses import dataclass


def cost_of_equity(risk_free, beta, equity_risk_premium):
    if not all(isfinite(x) for x in (risk_free,beta,equity_risk_premium)) or equity_risk_premium < 0:
        raise ValueError("Finite rates and beta, nonnegative risk premium required")
    return risk_free + beta * equity_risk_premium


@dataclass(frozen=True)
class PIE:
    # All cash flows/balances/EBIT are in KRW; use period fractions measured from valuation date.
    rate: float
    tax: float
    reinvestment: float
    net_cash: float
    shares: int
    terminal_at: float

    def __post_init__(self):
        if (not all(isfinite(x) for x in (self.rate,self.tax,self.reinvestment,self.net_cash,self.terminal_at))
            or self.rate<=0 or not 0<=self.tax<1 or self.reinvestment<0
            or self.terminal_at<0 or type(self.shares) is not int or self.shares<=0):
            raise ValueError("Invalid valuation inputs; stationary terminal requires r > 0")

    def factors(self, periods):
        b=self.net_cash
        times = set()
        for t,ebit,sales_delta,haircut in periods:
            if (not all(isfinite(x) for x in (t,ebit,sales_delta,haircut)) or
                not 0<t<=self.terminal_at or haircut<0 or t in times):
                raise ValueError("Invalid or duplicate explicit period")
            times.add(t)
            # No assumed working-capital windfall on negative incremental sales.
            fcf=ebit*(1-self.tax)-self.reinvestment*max(0,sales_delta)-haircut
            b+=fcf/(1+self.rate)**t
        return b, (1-self.tax)/self.rate/(1+self.rate)**self.terminal_at

    def value(self, periods, trough, recovery=None, years=0):
        recovery=trough if recovery is None else recovery
        if not all(isfinite(x) for x in (trough,recovery,years)) or years<0:
            raise ValueError("Invalid terminal path")
        b,k=self.factors(periods)
        e=trough+(recovery-trough)/(1+self.rate)**years
        return (b+k*e)/self.shares

    def implied_ebit(self, periods, observed_price):
        if not isfinite(observed_price) or observed_price<=0:
            raise ValueError("A positive observed price is required")
        b,k=self.factors(periods)
        return (observed_price*self.shares-b)/k
