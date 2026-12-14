"""ISDA CDS engine with same-day public sovereign proxy curves, not dealer marks."""
import csv
from datetime import datetime
from functools import lru_cache
import io
import json
from pathlib import Path

import QuantLib as ql
import requests

UST = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
       "daily-treasury-rates.csv/{0}/all?type=daily_treasury_yield_curve&field_tdr_date_value={0}&page&_format=csv")
MOF = "https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/"
TENORS = {"USD": (6,12,24,36,60,84), "JPY": (12,24,36,48,60,72,84)}
RECOVERY = .40


def parse_rates(content, currency, start, end):
    lines = io.StringIO(content.decode("utf-8-sig" if currency=="USD" else "cp932", errors="replace"))
    if currency == "JPY":
        next(lines, None)  # MOF title / units
    fields = (["6 Mo","1 Yr","2 Yr","3 Yr","5 Yr","7 Yr"] if currency == "USD"
              else [f"{i}Y" for i in range(1,8)])
    for row in csv.DictReader(lines):
        try:
            day = datetime.strptime(row["Date"], "%m/%d/%Y" if currency=="USD" else "%Y/%m/%d").date()
            if start <= day <= end:
                values = tuple(float(row[k]) for k in fields)
                if all(-5 < v < 30 for v in values):
                    yield day.isoformat(), values
        except (KeyError, ValueError, TypeError):
            continue


def get_rates(folder, start, end):
    """Keep successful dates across refreshes. Never use a neighboring day's curve."""
    path = Path(folder)/"cds-curves.json"
    rates = json.loads(path.read_text()) if path.exists() else {"USD":{}, "JPY":{}}
    urls = [("USD",UST.format(y)) for y in range(start.year,end.year+1)]
    urls += [("JPY",MOF+"historical/jgbcme_all.csv"), ("JPY",MOF+"jgbcme.csv")]
    for ccy,url in urls:
        try:
            response = requests.get(url,timeout=(8,30))
            response.raise_for_status()
            rates[ccy].update(parse_rates(response.content,ccy,start,end))
        except requests.RequestException as exc:
            print("Curve source unavailable:", ccy, type(exc).__name__)
    if not all(rates.values()):
        raise ValueError("Missing sovereign proxy curve history")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rates,sort_keys=True))
    return rates


def discount_curve(day, ccy, rates):
    """Approximate semiannual par bootstrap. Linear interpolation in tenor only."""
    knots = TENORS[ccy]
    if len(rates) != len(knots):
        raise ValueError("Missing curve tenor")
    dates, dfs = [day], [1.]
    for m in range(6,85,6):
        right = next(i for i,n in enumerate(knots) if n>=m)
        left = max(0,right-1)
        weight = (m-knots[left])/(knots[right]-knots[left]) if right else 0
        half = (rates[left]+weight*(rates[right]-rates[left]))/200
        dates.append(day+ql.Period(m,ql.Months))
        dfs.append((1-half*sum(dfs[1:]))/(1+half))
    return ql.YieldTermStructureHandle(ql.DiscountCurve(dates,dfs,ql.Actual365Fixed()))


@lru_cache(maxsize=8)
def calendar(ccy):
    # Weekends and the payment-date holiday adjustments in the ISDA model.
    cal = ql.BespokeCalendar("CDS "+ccy)
    cal.addWeekend(ql.Saturday)
    cal.addWeekend(ql.Sunday)
    for year in range(2022,2100):
        june = ql.Date(19,6,year)
        cal.addHoliday(june+1 if june.weekday()==ql.Sunday else june)
    return ql.JointCalendar(cal,ql.Japan()) if ccy=="JPY" else cal


def contract(day, maturity, ccy, coupon, rates):
    """Caller sets evaluationDate; explicit dates keep off-the-run maturities."""
    disc = discount_curve(day,ccy,rates)
    dates = ql.Schedule(day,maturity,ql.Period(ql.Quarterly),calendar(ccy),
                        ql.Following,ql.Unadjusted,ql.DateGeneration.CDS2015,False)
    cds = ql.CreditDefaultSwap(ql.Protection.Buyer,1.,coupon,dates,ql.Following,ql.Actual360(),
                               True,True,day,None,ql.Actual360(True),True,day,3)
    hazard = ql.SimpleQuote(.01)
    survival = ql.DefaultProbabilityTermStructureHandle(
        ql.FlatHazardRate(day,ql.QuoteHandle(hazard),ql.Actual365Fixed()))
    cds.setPricingEngine(ql.IsdaCdsEngine(survival,RECOVERY,disc,False,ql.IsdaCdsEngine.Taylor,
                                       ql.IsdaCdsEngine.HalfDayBias,ql.IsdaCdsEngine.Piecewise))
    return cds,hazard


def solve(cds, hazard, clean):
    """Bracket a nonnegative intensity. Never force an impossible price to zero."""
    lo, hi = 0., 2.
    hazard.setValue(lo)
    if clean < cds.fairUpfront()-1e-12:
        return None
    hazard.setValue(hi)
    if clean > cds.fairUpfront():
        return None
    for _ in range(35):
        mid = (lo+hi)/2
        hazard.setValue(mid)
        if cds.fairUpfront() < clean:
            lo = mid
        else:
            hi = mid
    bp = cds.fairSpread()*10000
    return round(bp,2) if 0<=bp<=10000 else None


@lru_cache(maxsize=32768)
def scenarios(executed, expiry, ccy, coupon, fraction, rates):
    """UFRO interpreted as absolute net settlement cash, not clean points upfront.

    QuantLib evaluationDate is global. Run sequentially after archive downloads.
    """
    settings = ql.Settings.instance()
    original = settings.evaluationDate
    try:
        day = ql.Date.from_date(executed)
        settings.evaluationDate = day
        cds,hazard = contract(day,ql.Date.from_date(expiry),ccy,coupon,rates)
        accrued = cds.accrualRebate().amount()
        return tuple(solve(cds,hazard,accrued+sign*fraction) for sign in (1,-1))
    finally:
        settings.evaluationDate = original
