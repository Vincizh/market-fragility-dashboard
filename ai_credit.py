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
import cds_isda

BASE = "https://kgc0418-tdw-data-0.s3.amazonaws.com/sec/eod"
OUTPUT = Path("data/ai-credit.json")
VERSION = 7
HISTORY_START = date(2024, 9, 2)
MAX_AGE = 7

# Exact legal reference names, not a fuzzy ticker search. Related issuers
# (Google LLC vs Alphabet, parent vs financing subsidiary) stay separate.
GROUPS = {
    "Hyperscalers": [
        ("ORCL", "Oracle", "Oracle Corporation|Oracle Corp"),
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
        ("BYTEDANCE", "ByteDance", "ByteDance Ltd|ByteDance Limited"),
        ("HUAWEI", "Huawei", "Huawei Technologies Co Ltd|Huawei Technologies Co Limited"),
        ("AWS", "Amazon Web Services", "Amazon Web Services Inc"),
        ("OPENAI", "OpenAI", "OpenAI Group PBC"),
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
        ("SHAZ", "Sharon AI", "SharonAI Holdings Inc"),
        ("BTDR", "Bitdeer", "Bitdeer Technologies Group"),
    ],
    "Financing": [
        ("9984", "SoftBank Group", "SoftBank Group Corp|SoftBank Group Corporation"),
    ],
    "AI infrastructure": [
        ("SPCX", "SpaceX", "Space Exploration Technologies Corp.|Space Exploration Technologies Corporation"),
    ],
}


def norm(s):
    return re.sub("[^A-Z0-9]", "", s.upper())


ISSUERS = {k: {"id": k, "name": n, "group": g, "ccy": "JPY" if k == "9984" else "USD",
               "reference": a.split("|")[0]} for g, entries in GROUPS.items() for k, n, a in entries}
ALIASES = {norm(alias): k for entries in GROUPS.values() for k, _, names in entries for alias in names.split("|")}


def gap_status(points, audit, cutoff, asof):
    """Summarize only dates and rejection codes. Never display stale prices."""
    points = [p for p in points if p["d"] <= asof]
    priced = [p for p in points if p.get("reported") is not None or p.get("pay") is not None]
    last = points[-1]["d"] if points else None
    result = {"lastTrade": last, "lastSpread": priced[-1]["d"] if priced else None,
              "tradeDays": len(points)}
    if last and (last >= cutoff or not priced):
        reason = audit.get("unpriced", {}) if audit else {}
        result.update(status="unpriced", reasons=reason.get("codes", []) if reason.get("date")==last else [])
    elif priced:
        result.update(status="expired")
    elif audit is None:
        result.update(status="unknown")
    elif audit.get("excluded"):
        result.update(status="excluded", reasons=sorted(audit["excluded"]),
                      lastMatch=max(audit["excluded"].values()))
    else:
        result.update(status="unmatched")
    return result


def current_view(snapshot, asof):
    """Only expose current series, without shortening their history or editing the cache."""
    cutoff = (asof - timedelta(days=MAX_AGE)).isoformat()
    series, gaps = {}, {}
    for key in ISSUERS:
        points = snapshot["series"].get(key, [])
        recent = [p for p in points if cutoff <= p["d"] <= asof.isoformat()]
        if not any(p.get("reported") is not None or p.get("pay") is not None for p in recent):
            gaps[key] = gap_status(points, snapshot.get("screen", {}).get(key), cutoff, asof.isoformat())
            continue
        allowed = {"d", "trades"}
        for field in ("reported", "pay", "receive"):
            if any(p.get(field) is not None for p in recent):
                allowed.update((field, field+"N"))
        series[key] = [{k: v for k, v in p.items() if k in allowed}
                       for p in points if p["d"] <= asof.isoformat()]
    return {**snapshot, "series": series, "gaps": gaps, "issuers": [ISSUERS[k] for k in series],
            "coverage": {g: [i["id"] for i in ISSUERS.values() if i["group"] == g]
                         for g in GROUPS}, "roster": ISSUERS,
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
        action, event = header.index("Action type"), header.index("Event type")
        underliers = [header.index(n) for n in ("Underlying Asset Name", "UPI Underlier Name")]
        for row in reader:
            if not row:
                continue
            # Keep other product types for exclusion diagnostics only. The
            # pricing sample still requires the exact senior corporate UPI.
            if row[action] in ("CORR", "EROR", "REVI") or (
                    row[action] == "NEWT" and row[event] == "TRAD"
                    and any(norm(row[i]) in ALIASES for i in underliers)):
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


def measures(r, day, expiry, key, rates):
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
    if not rates:
        return None, None, None
    return (None, *cds_isda.scenarios(day,expiry,ISSUERS[key]["ccy"],coupon,cash/notional,tuple(rates)))


def unpriced_code(r):
    if r["Spread-Leg 1"]:
        v = number(r["Spread-Leg 1"])
        scale = {"3": 10000, "4": 1}.get(r["Spread notation-Leg 1"])
        if v is None or scale is None or not 10 <= v * scale <= 10000:
            return "spread_format"
        return "spread_terms"
    if r["Other payment type"] != "UFRO" or not number(r["Other payment amount"]):
        return "no_upfront"
    if not number(r["Notional amount-Leg 1"]):
        return "notional"
    if number(r["Fixed rate-Leg 1"]) not in (.01, .05):
        return "coupon"
    return "model"


def aggregate(stream, start, end, screen=None, curves=None):
    grouped, seen = defaultdict(list), set()
    if screen is not None:
        screen.update({k: {"excluded": {}} for k in ISSUERS})
    for r in reconcile(stream):
        key = identity(r)
        if not key or r["Event type"] != "TRAD":
            continue
        try:
            day = date.fromisoformat(r["Execution Timestamp"][:10])
        except ValueError:
            continue
        if not start <= day <= end:
            continue
        reason = None
        if r["UPI FISN"].strip() != "NA/CDS Corp SN Sr":
            reason = "product"
        elif r["Package indicator"].upper() != "FALSE" or r.get("Non-standardized term indicator", "").upper() == "TRUE":
            reason = "terms"
        elif r["Notional currency-Leg 1"] != ISSUERS[key]["ccy"]:
            reason = "currency"
        else:
            try:
                expiry = date.fromisoformat(r["Expiration Date"][:10])
                years = (expiry-day).days / 365.25
                if not 4.5 <= years <= 5.5 or expiry.month not in (3,6,9,12) or expiry.day != 20:
                    reason = "tenor"
            except ValueError:
                reason = "expiry"
        if reason:
            if screen is not None:
                rejected = screen[key]["excluded"]
                rejected[reason] = max(rejected.get(reason, ""), day.isoformat())
            continue
        signature = (key, r["Execution Timestamp"], expiry, r["Notional amount-Leg 1"],
                     r["Fixed rate-Leg 1"], r["Spread-Leg 1"], r["Spread notation-Leg 1"],
                     r["Other payment amount"], r["Other payment type"])
        if signature in seen:
            continue
        seen.add(signature)
        rates = (curves or {}).get(ISSUERS[key]["ccy"],{}).get(day.isoformat())
        values = measures(r, day, expiry, key, rates)
        grouped[key, day.isoformat()].append(values)
        if screen is not None and values[0] is None and values[1] is None:
            item = screen[key].get("unpriced", {})
            if day.isoformat() > item.get("date", ""):
                item = screen[key]["unpriced"] = {"date":day.isoformat(), "codes":[]}
            if day.isoformat() == item["date"]:
                code = unpriced_code(r)
                if code=="model" and not rates:
                    code = "curve"
                item["codes"] = sorted(set(item["codes"]) | {code})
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


def due(old, today):
    end = today-timedelta(days=1)
    return (old.get("through")!=end.isoformat() or old.get("version")!=VERSION
            or any(d >= (end-timedelta(days=7)).isoformat() for d in old.get("missing",[]))
            or bool(old.get("curvePending")))


def keep_history(old, points, missing, recent):
    """If upstream retires an old archive, retain the previously reconciled prefix.

    Never substitute one model version for another or fill individual prices.
    Rebuild all recent days including corrections every time.
    """
    if old.get("version") != VERSION:
        return None
    retired = [d for d in missing if d<recent and old["start"]<=d<=old["through"]
               and (d not in old["missing"] or d < (old.get("retainedBefore") or ""))]
    if not retired:
        return None
    for k in points:
        points[k] = ([p for p in old["series"].get(k,[]) if p["d"]<recent] +
                     [p for p in points[k] if p["d"]>=recent])
    return recent


def refresh(folder, output=OUTPUT, today=None):
    today = today or datetime.now(timezone.utc).date()
    end = today - timedelta(days=1)
    start = HISTORY_START
    old = json.loads(output.read_text()) if output.exists() else {}
    if not due(old,today):
        return old
    def get(day):
        try:
            return archive(day, folder)
        except (requests.RequestException, ValueError, zipfile.BadZipFile, OSError) as exc:
            print("DTCC unavailable:", day, type(exc).__name__)
            return None
    days = [start + timedelta(days=i) for i in range((end-start).days+1)]
    with ThreadPoolExecutor(4) as pool:
        paths = dict(zip(days, pool.map(get, days)))
    missing = [d.isoformat() for d, p in paths.items() if not p]
    recent = (end-timedelta(days=364)).isoformat()
    if sum(d>=recent for d in missing)>8 or not paths[end] or (missing and old.get("through") and
            any(recent <= d <= old["through"] and d not in old.get("missing", []) for d in missing)):
        raise ValueError("incomplete archive, keeping last successful snapshot")
    curves = cds_isda.get_rates(folder,start,end)
    if any(len(values)<.5*len(days) for values in curves.values()):
        raise ValueError("incomplete proxy curve history")
    screen = {}
    points = aggregate((row for path in paths.values() if path for row in rows(path)), start, end, screen, curves)
    retained = keep_history(old,points,missing,recent)
    if old.get("version")==VERSION:
        for k,prior in old["series"].items():
            if k in ISSUERS and any(p.get("pay") is not None and p["d"] not in curves[ISSUERS[k]["ccy"]]
                                    and (not retained or p["d"]>=retained) for p in prior):
                raise ValueError("lost a previously available discount date")
    if not all(points[k] for k in ("ORCL","CRWV","9984")):
        raise ValueError("unexpected loss of core coverage")
    pending = any(item.get("unpriced",{}).get("date")==end.isoformat()
                  and "curve" in item["unpriced"]["codes"] for item in screen.values())
    data = dict(version=VERSION, start=start.isoformat(), through=end.isoformat(), missing=missing, series=points,
                screen=screen, model="QuantLib ISDA", curveThrough={k:max(v) for k,v in curves.items()},
                curvePending=pending, retainedBefore=retained)
    output.write_text(json.dumps(data, separators=(",", ":"), allow_nan=False) + "\n")
    return data


if __name__ == "__main__":
    folder = Path(os.getenv("DTCC_CACHE", tempfile.gettempdir()+"/dtcc"))
    try:
        data = refresh(folder)
    except Exception as exc:
        if not OUTPUT.exists() or json.loads(OUTPUT.read_text()).get("version") != VERSION:
            raise
        print("::warning::DTCC refresh failed; keeping dated prior observations:", type(exc).__name__)
        data = json.loads(OUTPUT.read_text())
    print("DTCC through", data["through"], "missing files", len(data["missing"]),
          "issuers with activity", sum(bool(x) for x in data["series"].values()))
