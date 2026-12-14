import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from datetime import date

import ai_credit as c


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
    return c.aggregate(rows, date(2026, 1, 1), date(2026, 12, 13))["ORCL"]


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
        self.assertAlmostEqual(c.implied(.05,5,.04,0),500)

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
