"""DTCC SEC public dissemination: single-name corporate CDS, not quotes."""
import csv
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import io
import json
import math
import re
from statistics import median
import os
import tempfile
from pathlib import Path
import zipfile
import requests

BASE = "https://kgc0418-tdw-data-0.s3.amazonaws.com/sec/eod"
OUTPUT = Path("data/ai-credit.json")
VERSION = 3
MAX_AGE = 7

# Exact legal reference names, not a fuzzy ticker search. Related issuers
# (Google LLC vs Alphabet, parent vs financing subsidiary) stay separate.
GROUPS = {
    "Financing": [
        ("ORCL", "Oracle", "Oracle Corporation|Oracle Corp"),
        ("9984", "SoftBank Group", "SoftBank Group Corp|SoftBank Group Corporation"),
        ("SPACEX", "SpaceX", "Space Exploration Technologies Corp|Space Exploration Technologies Corporation"),
        ("OPENAI", "OpenAI", "OpenAI Group PBC|OpenAI LLC"),
    ],
    "Neocloud": [
        ("CRWV", "CoreWeave", "CoreWeave Inc"),
        ("NBIS", "Nebius", "Nebius Group NV"),
        ("IREN", "IREN", "IREN Limited"),
        ("NSCALE", "Nscale", "Nscale plc"),
        ("NSCALE-GH", "Nscale Global Holdings", "Nscale Global Holdings Limited|Nscale Global Holdings Ltd"),
        ("LAMBDA", "Lambda", "Lambda Inc"),
        ("CRUSOE", "Crusoe", "Crusoe Technologies LLC"),
        ("FLUIDSTACK", "Fluidstack", "Fluidstack Limited|Fluidstack Ltd"),
        ("SHAZ", "SharonAI", "SharonAI Holdings Inc"),
        ("BTDR", "Bitdeer", "Bitdeer Technologies Group"),
    ],
    "Cloud & platforms": [
        ("MSFT", "Microsoft", "Microsoft Corp|Microsoft Corporation"),
        ("AMZN", "Amazon", "Amazon.com Inc"),
        ("GOOGL", "Alphabet", "Alphabet Inc"),
        ("META", "Meta Platforms", "Meta Platforms Inc"),
        ("GOOGLE", "Google LLC", "Google LLC"),
        ("IBM", "IBM", "International Business Machines Corp|International Business Machines Corporation"),
        ("AAPL", "Apple", "Apple Inc"),
        ("BABA", "Alibaba Group", "Alibaba Group Holding Limited|Alibaba Group Holding Ltd"),
        ("0700", "Tencent", "Tencent Holdings Ltd|Tencent Holdings Limited"),
        ("BIDU", "Baidu", "Baidu Inc"),
        ("CRM", "Salesforce", "Salesforce Inc|Salesforce.com Inc"),
        ("DXC", "DXC Technology", "DXC Technology Company"),
    ],
    "Chips & hardware": [
        ("NVDA", "NVIDIA", "NVIDIA Corporation|NVIDIA Corp"),
        ("AVGO", "Broadcom", "Broadcom Inc"),
        ("AMD", "AMD", "Advanced Micro Devices Inc"),
        ("INTC", "Intel", "Intel Corporation|Intel Corp"),
        ("TSM", "TSMC", "Taiwan Semiconductor Manufacturing Company Limited|Taiwan Semiconductor Manufacturing Co Ltd"),
        ("000660", "SK hynix", "SK Hynix Inc"),
        ("005930", "Samsung Electronics", "Samsung Electronics Co Ltd|Samsung Electronics Co Limited"),
        ("MU", "Micron", "Micron Technology Inc"),
        ("MRVL", "Marvell", "Marvell Technology Inc"),
        ("QCOM", "Qualcomm", "Qualcomm Incorporated|Qualcomm Inc"),
        ("ASML", "ASML", "ASML Holding NV"),
        ("STM", "STMicroelectronics", "STMicroelectronics NV"),
        ("IFX", "Infineon", "Infineon Technologies AG"),
        ("NEC", "NEC", "NEC Corporation"),
        ("6501", "Hitachi", "Hitachi Ltd"),
        ("6758", "Sony Group", "Sony Group Corporation"),
        ("DELL", "Dell Inc.", "Dell Inc"),
        ("HPQ", "HP Inc.", "HP Inc"),
        ("HPE", "Hewlett Packard Enterprise", "Hewlett Packard Enterprise Company"),
        ("SMCI", "Super Micro Computer", "Super Micro Computer Inc"),
        ("CSCO", "Cisco", "Cisco Systems Inc|Cisco Syss Inc"),
        ("AVT", "Avnet", "Avnet Inc"),
        ("ARW", "Arrow Electronics", "Arrow Electronics Inc"),
    ],
    "Data centers & networks": [
        ("APLD", "Applied Digital", "Applied Digital Corporation"),
        ("CORZ", "Core Scientific", "Core Scientific Inc"),
        ("CIFR", "Cipher Digital", "Cipher Digital Inc"),
        ("WULF", "TeraWulf", "TeraWulf Inc"),
        ("DLR", "Digital Realty Trust", "Digital Realty Trust Inc"),
        ("DLR-LP", "Digital Realty Trust LP", "Digital Realty Trust LP"),
        ("EQIX", "Equinix", "Equinix Inc"),
        ("IRM", "Iron Mountain", "Iron Mountain Incorporated|Iron Mountain Inc"),
        ("AMT", "American Tower", "American Tower Corporation|American Tower Corp"),
        ("LUMN", "Lumen Technologies", "Lumen Technologies Inc"),
        ("VZ", "Verizon", "Verizon Communications Inc|Verizon Comms Inc"),
        ("T", "AT&T", "AT&T Inc"),
        ("TMUS", "T-Mobile USA", "T-Mobile USA Inc"),
        ("NOK", "Nokia", "Nokia Oyj"),
        ("ERIC", "Ericsson", "Telefonaktiebolaget LM Ericsson"),
        ("DTE", "Deutsche Telekom", "Deutsche Telekom AG"),
        ("VOD", "Vodafone", "Vodafone Group Public Limited Company|Vodafone Group PLC|Vodafone GP PLC"),
        ("TEF", "Telefónica", "Telefonica SA|Telefónica SA"),
        ("NTT", "Nippon Telegraph and Telephone", "Nippon Telegraph and Telephone Corporation"),
        ("SIE", "Siemens", "Siemens AG|Siemens Aktiengesellschaft"),
        ("SU-PAR", "Schneider Electric", "Schneider Electric SE"),
        ("JCI", "Johnson Controls", "Johnson Controls International Public Limited Company|Johnson Controls International PLC"),
        ("VRT", "Vertiv", "Vertiv Holdings Co"),
    ],
    "Power": [
        ("CEG", "Constellation Energy Generation LLC", "Constellation Energy Generation LLC"),
        ("VST", "Vistra Operations", "Vistra Operations Company LLC|Vistra Operations Co LLC"),
        ("TLN", "Talen Energy Supply LLC", "Talen Energy Supply LLC"),
        ("NRG", "NRG Energy", "NRG Energy Inc"),
        ("NEE", "NextEra Energy Capital Holdings", "NextEra Energy Capital Holdings Inc|NextEra Energy Cap Hldgs Inc"),
        ("D", "Dominion Energy", "Dominion Energy Inc"),
        ("AEP", "American Electric Power", "American Electric Power Company Inc|American Electric Power Co Inc"),
        ("AES", "AES", "The AES Corporation|AES Corporation"),
        ("DUK", "Duke Energy", "Duke Energy Corporation|Duke Energy Corp"),
        ("DUK-NC", "Duke Energy Carolinas LLC", "Duke Energy Carolinas LLC"),
        ("EXC", "Exelon", "Exelon Corporation|Exelon Corp"),
        ("SO", "Southern Company", "The Southern Company|Southern Company"),
        ("FE", "FirstEnergy", "FirstEnergy Corp"),
        ("SRE", "Sempra", "Sempra"),
        ("NG", "National Grid", "National Grid PLC"),
        ("IBE", "Iberdrola", "Iberdrola SA|Iberdrola Sociedad Anonima"),
        ("EOAN", "E.ON", "E.ON SE"),
    ],
    "Credit providers": [
        ("BCRED", "Blackstone Private Credit Fund", "Blackstone Private Credit Fund"),
        ("ARCC", "Ares Capital", "Ares Capital Corporation|Ares Capital Corp"),
        ("ADS", "Apollo Debt Solutions BDC", "Apollo Debt Solutions BDC"),
        ("OBDC", "Blue Owl Capital Corp.", "Blue Owl Capital Corporation|Blue Owl Capital Corp"),
        ("OCIC", "Blue Owl Credit Income Corp.", "Blue Owl Credit Income Corp|Blue Owl Credit Income Corporation"),
    ]
}


def norm(s):
    return re.sub("[^A-Z0-9]", "", s.upper())


EUR = {"STM","IFX","ASML","ERIC","NOK","DTE","VOD","TEF","SIE","SU-PAR","NG","IBE","EOAN"}
JPY = {"9984","NEC","6501","6758","NTT"}
ISSUERS = {k: {"id": k, "name": n, "group": g, "ccy": "JPY" if k in JPY else "EUR" if k in EUR else "USD",
               "reference": a.split("|")[0]} for g, entries in GROUPS.items() for k, n, a in entries}
ALIASES = {norm(alias): k for entries in GROUPS.values() for k, _, names in entries for alias in names.split("|")}


def current_view(snapshot, asof):
    """Only expose current series, without shortening their history or editing the cache."""
    cutoff = (asof - timedelta(days=MAX_AGE)).isoformat()
    series = {}
    for key in ISSUERS:
        points = snapshot["series"].get(key, [])
        recent = [p for p in points if cutoff <= p["d"] <= asof.isoformat()]
        if not recent:
            continue
        allowed = {"d", "trades"}
        for field in ("reported", "pay", "receive"):
            if any(p.get(field) is not None for p in recent):
                allowed.update((field, field+"N"))
        series[key] = [{k: v for k, v in p.items() if k in allowed}
                       for p in points if p["d"] <= asof.isoformat()]
    return {**snapshot, "series": series, "issuers": [ISSUERS[k] for k in series],
            "asof": asof.isoformat(), "maxAge": MAX_AGE}


def archive_url(day):
    return f"{BASE}/SEC_CUMULATIVE_CREDITS_{day:%Y_%m_%d}.zip"


def archive(day, folder):
    path = folder / (day.isoformat() + ".zip")
    if not path.exists():
        r = requests.get(archive_url(day), timeout=(8, 30))
        r.raise_for_status()
        z = zipfile.ZipFile(io.BytesIO(r.content))
        if len(z.namelist()) != 1 or z.testzip() is not None:
            raise ValueError("invalid archive")
        folder.mkdir(parents=True, exist_ok=True)
        path.write_bytes(r.content)
    return path


def rows(path):
    with zipfile.ZipFile(path) as z, z.open(z.namelist()[0]) as f:
        reader = csv.reader(io.TextIOWrapper(f, encoding="utf-8-sig", newline=""))
        header = next(reader, [])
        required = ["Action type", "Event type", "UPI FISN", "Dissemination Identifier",
                    "Original Dissemination Identifier", "Execution Timestamp", "Expiration Date",
                    "Spread-Leg 1", "Spread notation-Leg 1", "Underlying Asset Name", "UPI Underlier Name",
                    "Notional amount-Leg 1", "Notional currency-Leg 1", "Fixed rate-Leg 1",
                    "Other payment amount", "Other payment type", "Other payment currency", "Package indicator"]
        if not set(required).issubset(header):
            raise ValueError("unexpected DTCC schema")
        action, fisn = header.index("Action type"), header.index("UPI FISN")
        for row in reader:
            if not row:
                continue
            if row[action] in ("CORR", "EROR", "REVI") or (
                    row[action] == "NEWT" and "CDS Corp SN Sr" in row[fisn]):
                yield dict(zip(header, row))


def identity(r):
    names = {ALIASES.get(norm(r.get(field, ""))) for field in ("Underlying Asset Name", "UPI Underlier Name")} - {None}
    return next(iter(names)) if len(names) == 1 else None


def reconcile(stream):
    """Resolve corrections to the original print across archive days.

    A subsequent lifecycle termination is not a cancellation of the trade.
    """
    trades, parent, updates = {}, {}, []
    for r in stream:
        key, action = r["Dissemination Identifier"], r["Action type"]
        if not key:
            continue
        if action == "NEWT":
            if r["Event type"] == "TRAD" and identity(r):
                trades[key] = r
        elif action in ("CORR", "EROR", "REVI") and r["Original Dissemination Identifier"]:
            parent[key] = r["Original Dissemination Identifier"]
            updates.append(r)
    errors = set()
    for row in sorted(updates, key=lambda r: (r.get("Event timestamp", ""), r["Dissemination Identifier"])):
        root = row["Original Dissemination Identifier"]
        seen = set()
        while root in parent and root not in seen:
            seen.add(root)
            root = parent[root]
        if root not in trades:
            continue
        if row["Action type"] == "EROR":
            errors.add(root)
        else:
            if row["Action type"] == "REVI":
                errors.discard(root)
            trades[root] = {**trades[root], **row, "Event type": row["Event type"] or trades[root]["Event type"]}
    return (row for k, row in trades.items() if k not in errors)


def number(s):
    try:
        v = float(s.replace(",", ""))
        return v if math.isfinite(v) else None
    except (ValueError, AttributeError):
        return None


def implied(coupon, years, discount, clean):
    """Flat intensity, continuous premium and protection. Not an ISDA mark."""
    def pv(spread):
        rate = discount + spread / .6
        return (spread - coupon) * -math.expm1(-rate * years) / rate
    lo, hi = 0., 1.
    if not pv(lo) <= clean <= pv(hi):
        return None
    for _ in range(40):
        mid = (lo + hi) / 2
        if pv(mid) < clean:
            lo = mid
        else:
            hi = mid
    return round(10000 * (lo + hi) / 2, 2)


def measures(r, day, years, key):
    val = number(r["Spread-Leg 1"])
    notation = r["Spread notation-Leg 1"]
    direct = val * {"3": 10000, "4": 1}.get(notation, 0) if val else None
    # Some notation-3 rows contain whole numbers (e.g. 60.56); never guess units.
    if not direct or not 10 <= direct <= 10000:
        direct = None
    # CRWV's spread field on upfront contracts can be an adjustment rather
    # than the par spread. Keep these rows out of both direct and inferred levels.
    if key == "CRWV" and r["Other payment type"] == "UFRO" and not r["Fixed rate-Leg 1"]:
        direct = None
    notional, cash = number(r["Notional amount-Leg 1"]), number(r["Other payment amount"])
    coupon = number(r["Fixed rate-Leg 1"])
    if (r["Spread-Leg 1"] or not notional or notional <= 0 or not cash or cash <= 0
            or coupon not in (.01, .05) or r["Other payment type"] != "UFRO"
            or r["Other payment currency"] != ISSUERS[key]["ccy"]):
        return direct, None, None
    last = max(date(y, m, 20) for y in (day.year-1, day.year) for m in (3, 6, 9, 12)
               if date(y, m, 20) <= day)
    accrual = coupon * ((day-last).days + 1) / 360
    rate = {"USD": .04, "EUR": .025, "JPY": .01}[ISSUERS[key]["ccy"]]
    return (None, implied(coupon, years, rate, accrual + cash/notional),
            implied(coupon, years, rate, accrual - cash/notional))


def aggregate(stream, start, end):
    grouped, seen = defaultdict(list), set()
    for r in reconcile(stream):
        key = identity(r)
        if (not key or r["Event type"] != "TRAD" or r["UPI FISN"].strip() != "NA/CDS Corp SN Sr"
                or r["Package indicator"].upper() != "FALSE"
                or r.get("Non-standardized term indicator", "").upper() == "TRUE"
                or r["Notional currency-Leg 1"] != ISSUERS[key]["ccy"]):
            continue
        try:
            day = date.fromisoformat(r["Execution Timestamp"][:10])
            expiry = date.fromisoformat(r["Expiration Date"][:10])
        except ValueError:
            continue
        years = (expiry-day).days / 365.25
        if not start <= day <= end or not 4.5 <= years <= 5.5 or expiry.month not in (3,6,9,12) or expiry.day != 20:
            continue
        signature = (key, r["Execution Timestamp"], expiry, r["Notional amount-Leg 1"],
                     r["Fixed rate-Leg 1"], r["Spread-Leg 1"], r["Spread notation-Leg 1"],
                     r["Other payment amount"], r["Other payment type"])
        if signature in seen:
            continue
        seen.add(signature)
        grouped[key, day.isoformat()].append(measures(r, day, years, key))
    points = {k: [] for k in ISSUERS}
    for (key, day), group in sorted(grouped.items()):
        item = {"d": day, "trades": len(group)}
        for i, field in enumerate(("reported", "pay", "receive")):
            values = [tr[i] for tr in group if tr[i] is not None]
            if values:
                item[field] = round(median(values), 2)
                item[field+"N"] = len(values)
        points[key].append(item)
    return points


def refresh(folder, output=OUTPUT, today=None):
    today = today or datetime.now(timezone.utc).date()
    end = today - timedelta(days=1)
    start = end - timedelta(days=364)
    old = json.loads(output.read_text()) if output.exists() else {}
    if old.get("through") == end.isoformat() and old.get("version") == VERSION and not old.get("missing"):
        return old
    def get(day):
        try:
            return archive(day, folder)
        except (requests.RequestException, ValueError, zipfile.BadZipFile, OSError) as exc:
            print("DTCC unavailable:", day, type(exc).__name__)
            return None
    days = [start + timedelta(days=i) for i in range(365)]
    with ThreadPoolExecutor(4) as pool:
        paths = dict(zip(days, pool.map(get, days)))
    missing = [d.isoformat() for d, p in paths.items() if not p]
    if len(missing) > 8 or not paths[end] or (missing and old.get("through") and
            any(d <= old["through"] and d not in old.get("missing", []) for d in missing)):
        raise ValueError("incomplete archive, keeping last successful snapshot")
    points = aggregate((row for path in paths.values() if path for row in rows(path)), start, end)
    if not all(points[k] for k in ("ORCL","CRWV","9984")):
        raise ValueError("unexpected loss of core coverage")
    data = dict(version=VERSION, start=start.isoformat(), through=end.isoformat(), missing=missing, series=points)
    output.write_text(json.dumps(data, separators=(",", ":"), allow_nan=False) + "\n")
    return data


if __name__ == "__main__":
    folder = Path(os.getenv("DTCC_CACHE", tempfile.gettempdir()+"/dtcc"))
    try:
        data = refresh(folder)
    except Exception as exc:
        if not OUTPUT.exists():
            raise
        print("::warning::DTCC refresh failed; keeping dated prior observations:", type(exc).__name__)
        data = json.loads(OUTPUT.read_text())
    print("DTCC through", data["through"], "missing files", len(data["missing"]),
          "issuers with activity", sum(bool(x) for x in data["series"].values()))
