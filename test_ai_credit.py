import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from datetime import date

import ai_credit as c
import cds_isda as engine
import QuantLib as ql

CURVES = {"USD":{"2026-12-09":(4.,4.,4.,4.,4.,4.)}}


def trade(identifier="1", action="NEWT", original="", **changes):
    return {"Dissemination Identifier": identifier, "Original Dissemination Identifier": original,
            "Action type": action, "Event type": "TRAD" if action == "NEWT" else "",
            "UPI FISN": "NA/CDS Corp SN Sr", "Underlying Asset Name": "Oracle Corporation",
            "UPI Underlier Name": "NT", "Execution Timestamp": "2026-12-09T13:34:20Z",
            "Expiration Date": "2031-12-20", "Notional currency-Leg 1": "USD",
            "Notional amount-Leg 1": "2,000,000", "Package indicator": "FALSE",
            "Spread-Leg 1": "0.012", "Spread notation-Leg 1": "3", "Fixed rate-Leg 1": "0.01",
            "Other payment type": "", "Other payment amount": "", "Other payment currency": "", **changes}


def points(*rows):
    return c.aggregate(rows, date(2026, 1, 1), date(2026, 12, 13), curves=CURVES)["ORCL"]


def upfront(**changes):
    return trade(**{"Spread-Leg 1": "", "Other payment type": "UFRO",
                    "Other payment amount": "50,000", "Other payment currency": "USD", **changes})


class TestCDS(unittest.TestCase):
    def test_gap_diagnostics_after_reconciliation(self):
        screen = {}
        stream = [trade("1", **{"UPI FISN": "other"}),
                  trade("2", "EROR", "1"),
                  trade("3", **{"Underlying Asset Name": "Nebius Group NV", "UPI FISN": "other"}),
                  trade("4", **{"Underlying Asset Name": "International Business Machines Corp",
                                "Spread-Leg 1": "60.56"}),
                  trade("5", **{"Underlying Asset Name": "Google LLC", "Execution Timestamp": "2026-12-01"}),
                  trade("6", **{"Underlying Asset Name": "Amazon.com Inc"})]
        series = c.aggregate(stream, date(2026,1,1), date(2026,12,13), screen)
        self.assertEqual(series, c.aggregate(stream, date(2026,1,1), date(2026,12,13)))
        view = c.current_view({"series":series, "screen":screen},date(2026,12,14))
        gaps = view["gaps"]
        self.assertEqual(gaps["ORCL"]["status"], "unmatched")
        self.assertEqual(gaps["NBIS"]["status"], "excluded")
        self.assertEqual(gaps["NBIS"]["reasons"], ["product"])
        self.assertEqual(gaps["NBIS"]["lastMatch"], "2026-12-09")
        self.assertEqual(gaps["IBM"]["status"], "unpriced")
        self.assertEqual(gaps["IBM"]["reasons"], ["spread_format"])
        self.assertEqual(gaps["GOOGLE"]["status"], "expired")
        self.assertEqual(gaps["GOOGLE"]["lastSpread"], "2026-12-01")
        self.assertNotIn("AMZN", gaps)
        self.assertEqual(set(gaps) | set(view["series"]), set(c.ISSUERS))
        self.assertEqual(c.current_view({"series":{}},date(2026,12,14))["gaps"]["NBIS"]["status"], "unknown")

    def test_recent_unpriced_trade_never_refreshes_spread(self):
        snap = {"series":{"IBM":[{"d":"2026-12-01","reported":65,"trades":1},
                                 {"d":"2026-12-10","trades":2}]}}
        gap = c.current_view(snap,date(2026,12,14))["gaps"]["IBM"]
        self.assertEqual((gap["status"],gap["lastSpread"],gap["lastTrade"]),
                         ("unpriced","2026-12-01","2026-12-10"))
        self.assertNotIn("reported", gap)
        snap["series"]["IBM"].append({"d":"2026-12-13","trades":1,"pay":85})
        self.assertNotIn("IBM", c.current_view(snap,date(2026,12,14))["gaps"])

    def test_current_per_measure(self):
        rows = [{"d":"2026-12-06","trades":2,"reported":135,"reportedN":1,"pay":130,"payN":1},
                {"d":"2026-12-07","trades":1,"pay":136,"payN":1},
                {"d":"2026-12-13","trades":1}]
        snap = {"series":{"ORCL":rows, "TSLA":rows, "CRWV":rows[:1], "NBIS":[]}}
        active = c.current_view(snap, date(2026,12,14))
        self.assertEqual(list(active["series"]), ["ORCL"])
        self.assertEqual(active["series"]["ORCL"][0], {"d":"2026-12-06","trades":2,"pay":130,"payN":1})
        self.assertIn("reported", rows[0])
        self.assertFalse(c.current_view(snap, date(2026,12,21))["issuers"])

    def test_neocloud_entry(self):
        self.assertNotIn("TSLA", c.ISSUERS)
        for key in ("CRWV","IREN","NBIS","NSCALE","LAMBDA","CRUSOE","SHAZ","FLUIDSTACK"):
            name = c.ISSUERS[key]["reference"]
            self.assertEqual(c.ISSUERS[key]["group"], "Neocloud")
            row = trade(**{"Underlying Asset Name":name})
            data = c.aggregate([row], date(2026,1,1), date(2026,12,13))
            self.assertEqual(c.current_view({"series":data}, date(2026,12,14))["issuers"][0]["id"], key)
        self.assertIsNone(c.identity(trade(**{"Underlying Asset Name":"Lambda Compute II LLC"})))

    def test_focused_monitor(self):
        recent = [{"d":"2026-12-12", "trades":3}]
        priced = [{**recent[0], "reported":70, "reportedN":1}]
        snap = {"series":{"NVDA":priced, "MSFT":priced, "IBM":recent}}
        view = c.current_view(snap, date(2026,12,14))
        self.assertEqual(list(view["series"]), ["MSFT"])
        self.assertIn("SHAZ", view["coverage"]["Neocloud"])
        self.assertNotIn("NVDA", view["roster"])
        for k in ("AMZN","MSFT","GOOGL","META","ORCL","AAPL","BABA","0700","BIDU","BYTEDANCE"):
            self.assertIn(k, view["coverage"]["Hyperscalers"])
        self.assertEqual(c.identity(trade(**{"Underlying Asset Name":"Sharon AI Holdings, Inc."})), "SHAZ")
        self.assertEqual(c.identity(trade(**{"Underlying Asset Name":"Amazon Web Services, Inc."})), "AWS")

    def test_spacex_corporate_scope(self):
        row = trade(**{"Underlying Asset Name":"SPACE EXPLORATION TECHNOLOGIES CORP."})
        self.assertEqual(c.identity(row), "SPCX")
        self.assertEqual(c.identity(trade(**{"Underlying Asset Name":"",
            "UPI Underlier Name":"Space Exploration Technologies Corporation"})), "SPCX")
        for other in ("SpaceX Project Finance LLC", "Starlink Services LLC", "X.AI Corp."):
            self.assertIsNone(c.identity(trade(**{"Underlying Asset Name":other})))
        data = {"series": c.aggregate([row], date(2026,1,1), date(2026,12,13))}
        self.assertIn("SPCX", c.current_view(data, date(2026,12,16))["series"])
        self.assertNotIn("SPCX", c.current_view(data, date(2026,12,17))["series"])

    def test_aliases(self):
        self.assertEqual(c.identity(trade(**{"Underlying Asset Name": "Coreweave;Inc."})), "CRWV")
        self.assertIsNone(c.identity(trade(**{"Underlying Asset Name": "Coreweave Financing DDTL V"})))
        self.assertIsNone(c.identity(trade(**{"Underlying Asset Name": "SoftBank Corp."})))
        self.assertIsNone(c.identity(trade(**{"UPI Underlier Name": "Microsoft Corporation"})))
        self.assertEqual(c.identity(trade(**{"Underlying Asset Name": "", "UPI Underlier Name": "SoftBank Group Corp."})), "9984")

    def test_spread_units(self):
        self.assertEqual(points(trade())[0]["reported"], 120)
        self.assertEqual(points(trade(**{"Spread-Leg 1": "130.5", "Spread notation-Leg 1": "4"}))[0]["reported"], 130.5)
        for s in ("60.56", "NaN", "-1", "0.00005", "inf", ""):
            self.assertNotIn("reported", points(trade(**{"Spread-Leg 1": s}))[0])

    def test_sample(self):
        for key, value in (("Package indicator", "TRUE"), ("Event type", "NOVA"),
                           ("Notional currency-Leg 1", "EUR"), ("Expiration Date", "2030-06-20"),
                           ("Expiration Date", "2031-06-21"), ("Non-standardized term indicator", "TRUE"),
                           ("UPI FISN", "NA/CDS Corp SN Sub"), ("Execution Timestamp", "2027-01-01")):
            self.assertFalse(points(trade(**{key: value})))

    def test_corrections(self):
        row = trade("2", "CORR", "1", **{"Spread-Leg 1": "0.013"})
        self.assertEqual(points(row, trade())[0]["reported"], 130)
        self.assertFalse(points(trade(), row, trade("3", "EROR", "2")))
        self.assertEqual(points(trade(), trade("2","EROR","1"), trade("3","REVI","2"))[0]["trades"], 1)
        self.assertEqual(points(trade(), trade("2","TERM","1"))[0]["trades"], 1)

    def test_dedup_and_median(self):
        result=points(trade(), trade("2"), trade("3", **{"Spread-Leg 1":"0.015"}))
        self.assertEqual(result,[{"d":"2026-12-09","trades":2,"reported":135,"reportedN":2}])

    def test_no_substitution(self):
        point = points(upfront())[0]
        self.assertGreater(point["pay"], 100)
        self.assertLess(point["receive"], 100)
        self.assertNotIn("reported", point)
        self.assertNotIn("receive", points(upfront(**{"Other payment amount": "250000"}))[0])
        self.assertEqual(c.aggregate([upfront()],date(2026,12,9),date(2026,12,9))["ORCL"],
                         [{"d":"2026-12-09","trades":1}])

    def test_isda_cash_round_trip(self):
        # Independent par-spread check with QuantLib's conventionalSpread solver.
        original = ql.Settings.instance().evaluationDate
        try:
            for ccy,rates in [("USD",(4.,4.1,4.2,4.3,4.4,4.5)),("JPY",(1.,)*7)]:
                for trade_date in (date(2026,12,8),date(2026,3,20),date(2026,6,19)):
                    expiry=date(2031,6,20)
                    day=ql.Date.from_date(trade_date)
                    ql.Settings.instance().evaluationDate=day
                    cds,h=engine.contract(day,ql.Date.from_date(expiry),ccy,.01,rates)
                    h.setValue(.067)
                    cash=cds.fairUpfront()-cds.accrualRebate().amount()
                    dates=ql.Schedule(day,ql.Date.from_date(expiry),ql.Period(ql.Quarterly),engine.calendar(ccy),
                                      ql.Following,ql.Unadjusted,ql.DateGeneration.CDS2015,False)
                    quoted=ql.CreditDefaultSwap(ql.Protection.Buyer,1.,cds.fairUpfront(),.01,dates,
                               ql.Following,ql.Actual360(),True,True,day,cds.accrualRebate().date(),
                               None,ql.Actual360(True),True,day,3)
                    expected=quoted.conventionalSpread(.4,engine.discount_curve(day,ccy,rates),
                                 ql.Actual365Fixed(),ql.CreditDefaultSwap.ISDA)*10000
                    pay,receive=engine.scenarios(trade_date,expiry,ccy,.01,cash,rates)
                    self.assertAlmostEqual(pay,expected,delta=.006)
                    self.assertIsNone(receive)
                    self.assertEqual(cds.protectionEndDate(),ql.Date.from_date(expiry))
                    self.assertEqual(ql.Settings.instance().evaluationDate,day)
                    self.assertAlmostEqual(engine.solve(cds,h,0),100,delta=.01)
        finally:
            ql.Settings.instance().evaluationDate=original

    def test_proxy_curve_inputs(self):
        day=date(2026,12,9)
        usd=b"Date,6 Mo,1 Yr,2 Yr,3 Yr,5 Yr,7 Yr\n12/09/2026,4,4,4,4,4,4\n12/08/2026,1,,2,3,4,5"
        jpy=b"Interest Rate\nDate,1Y,2Y,3Y,4Y,5Y,6Y,7Y\n2026/12/9,1,2,3,4,5,6,7"
        self.assertEqual(dict(engine.parse_rates(usd,"USD",date(2026,12,8),day)),CURVES["USD"])
        self.assertEqual(dict(engine.parse_rates(jpy,"JPY",day,day)),{"2026-12-09":(1,2,3,4,5,6,7)})
        shifted={"USD":{"2026-12-08":(4.,)*6}}
        self.assertNotIn("pay",c.aggregate([upfront()],day,day,curves=shifted)["ORCL"][0])
        self.assertEqual(c.aggregate([trade()],day,day,curves=shifted)["ORCL"][0]["reported"],120)
        low=engine.scenarios(day,date(2031,12,20),"USD",.01,.1,(1.,)*6)
        high=engine.scenarios(day,date(2031,12,20),"USD",.01,.1,(5.,)*6)
        self.assertGreater(high[0],low[0])

    def test_archive_retry_scope(self):
        old={"through":"2026-12-13","version":c.VERSION,"missing":["2024-10-01"]}
        self.assertFalse(c.due(old,date(2026,12,14)))
        self.assertTrue(c.due(old,date(2026,12,15)))
        self.assertTrue(c.due({**old,"missing":["2026-12-11"]},date(2026,12,14)))
        self.assertTrue(c.due({**old,"curvePending":True},date(2026,12,14)))

    def test_retired_history_not_repriced_or_forward_filled(self):
        prior={"version":c.VERSION,"start":"2024-09-02","through":"2026-12-12","missing":[],
               "series":{"ORCL":[{"d":"2024-10-02","pay":120},{"d":"2026-12-11","pay":355}]}}
        points={"ORCL":[{"d":"2026-12-11","pay":362}]}
        missing=["2024-10-02"]
        c.keep_history({**prior,"version":6},points,missing,"2025-12-14")
        self.assertEqual(len(points["ORCL"]),1)
        c.keep_history(prior,points,missing,"2025-12-14")
        self.assertEqual(points["ORCL"],[{"d":"2024-10-02","pay":120},{"d":"2026-12-11","pay":362}])
        old={**prior,"missing":missing,"retainedBefore":"2025-12-14","series":points}
        newer={"ORCL":[]}
        self.assertEqual(c.keep_history(old,newer,missing,"2025-12-15"),"2025-12-15")
        self.assertEqual(newer["ORCL"],[{"d":"2024-10-02","pay":120}])

    def test_uncertain_cash(self):
        for key, value in (("Notional amount-Leg 1","5,000,000+"), ("Other payment currency","JPY"),
                           ("Other payment type","UFRO;UWIN"), ("Fixed rate-Leg 1",""), ("Spread-Leg 1","60.56")):
            self.assertNotIn("pay",points(upfront(**{key:value}))[0])

    def test_no_fill(self):
        self.assertEqual([p["d"] for p in points(trade(),trade("2",**{"Execution Timestamp":"2026-12-11"}))],
                         ["2026-12-09","2026-12-11"])

    def test_fresh_cache(self):
        with tempfile.TemporaryDirectory() as t, patch.object(c,"archive") as mocked:
            path=Path(t)/"snapshot.json"
            payload={"through":"2026-12-13","version":c.VERSION,"missing":[]}
            path.write_text(json.dumps(payload))
            self.assertEqual(c.refresh(Path(t),path,date(2026,12,14)),payload)
            mocked.assert_not_called()

    def test_missing_latest_does_not_replace_history(self):
        with tempfile.TemporaryDirectory() as t, patch.object(c,"archive",return_value=None):
            path=Path(t)/"snapshot.json"
            path.write_text('{"through":"2026-12-12"}')
            with self.assertRaises(ValueError):
                c.refresh(Path(t),path,date(2026,12,14))
            self.assertEqual(json.loads(path.read_text())["through"],"2026-12-12")
