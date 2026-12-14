"""Create the V5 Pages site from the tested, single-run dashboard report.

The report is a build intermediate. Keep the two historical JSON blocks byte
for byte in the new index, which is the input to the next scheduled run.
"""
import argparse
from datetime import date, timedelta
from html import escape
import json
from pathlib import Path
import re
import shutil

from bs4 import BeautifulSoup
import ai_credit

ROOT = Path(__file__).parent
PAGES = {
    "index": ("Overview", "总览", "layout-dashboard"),
    "watchlist": ("Watchlist", "自选指标", "star"),
    "funding": ("Funding stress", "资金压力", "activity"),
    "liquidity": ("Liquidity & Fed", "流动性与美联储", "landmark"),
    "credit": ("Credit markets", "信用市场", "layers"),
    "rates": ("Rates & bonds", "利率与债券", "chart-no-axes-combined"),
    "positioning": ("Positioning & COT", "期货持仓", "chart-column"),
    "breadth": ("Market breadth", "市场广度", "chart-pie"),
    "volatility": ("Volatility & gamma", "波动与做市商对冲", "chart-candlestick"),
    "recovery": ("Recovery signals", "修复信号", "heart-pulse"),
    "ai-credit": ("AI Credit Stress", "AI 信用压力", "cpu"),
    "calendar": ("Stress calendar", "压力日历", "calendar-days"),
    "methods": ("Methodology", "方法说明", "book-open"),
    "health": ("Data health", "数据健康", "database"),
}
GROUPS = {"funding": "Macro & liquidity", "positioning": "Market structure",
          "ai-credit": "Thematic research", "calendar": "Resources"}
LABELS = {
    "chart-fsi": "Funding Stress Index (FSI)", "mcc-sofr-disp": "SOFR 99th minus median",
    "mcc-sofr-vol": "SOFR volume", "mcc-srf": "Standing Repo Facility (SRF)",
    "mcc-wtregen": "Treasury General Account (TGA)", "mcc-rvol": "10Y realized volatility",
    "mcc-oas-hy": "High yield OAS (HY)", "mcc-oas-ig": "Investment grade OAS (IG)",
    "fcc-conc": "S&P 500 top 10 weight", "fcc-ai": "AI basket above 50d MA",
    "mcc-bankts": "Bank Treasury holdings", "mcc-dgs10": "10Y Treasury yield",
    "lfc-short_rate": "LPI · Short rate", "lfc-duration_supply": "LPI · Duration supply",
    "lfc-net_liquidity": "LPI · Net liquidity", "lfc-vol_amplifier": "LPI · Volatility",
}
PRIMARY = ["chart-sofr-hero", "chart-lpi", "mcc-oas-hy", "mcc-dgs10",
           "mcc-netliq", "fcc-tape-rsp", "chart-vix", "gxc-spy"]


def pack(value):
    return json.dumps(value, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")


def js_value(script, name):
    match = re.search(r"\b" + name + r"=", script)
    return json.JSONDecoder().raw_decode(script[match.end():])[0]


def split_script(js):
    # Separate legacy chart families by their top-level declarations, not line
    # offsets. Fail the publish gate if the report contract changes.
    markers = [("base", "(function(){"), ("funding", "var SFR="),
               ("recovery", "var vixShape="), ("liquidity", "var t60="),
               ("volatility", "var hgS="), ("positioning", "var COTC="),
               ("factors", "var SPK="), ("calendar", "var SC="),
               ("payload", "var MFD="), ("render", "var MFD_LAYOUT="),
               ("resize", 'window.addEventListener("resize",function(){\n  ["chart-vix"')]
    offsets = [js.index(m) for _, m in markers] + [len(js)]
    assert offsets == sorted(offsets)
    parts = {key: js[offsets[i]:offsets[i+1]] for i, (key, _) in enumerate(markers)}
    parts["liquidity"] += parts.pop("factors")
    return parts


def summary(doc, js, icon):
    banner = doc.select_one(".chain-banner")
    level = banner["data-level"]
    rows = ""
    for stage in doc.select(".chain-grid .stage"):
        title = stage.select_one(".stage-title").find(string=True).strip()
        rows += f"""<a class="link-stage" href="{stage['href']}">
          <span class="step">{stage.select_one('.stage-num').text}</span>
          <span>{escape(title)}</span><small>{stage.select_one('.stage-n').text}</small>
          <span class="flag {stage['data-status']}">{stage['data-status']}</span>
          {icon('chevron-right')}</a>"""
    weekly = doc.select(".what-changed li")
    today = date.fromisoformat(js_value(js, "today"))
    events = []
    for li in doc.select(".cal-list li"):
        label = li.select_one(".d")
        if not label:
            continue
        if any((today + timedelta(days=i)).strftime("%a %b %d").replace(" 0", " ") ==
               label.text.strip().replace(" 0", " ") for i in range(15)):
            events.append(str(li))
    def lines(items, empty):
        return "".join(map(str, items)) or f"<li>{empty}</li>"
    more = (f'<details><summary>All {len(weekly)} changes</summary><ul>'
            + lines(weekly[4:], "") + "</ul></details>") if len(weekly) > 4 else ""
    return f"""
    <div class="v-heading" id="overview"><h1>Market overview</h1>
    <button class="flag risk {level}" data-open="analysis">{escape(level)} risk {icon('chevron-down')}</button>
    <button class="readout" data-open="analysis">{icon('notebook-text')} Key takeaway</button></div>
    <div class="v-lead"><section class="box focus">
      <div class="panel-line"><h2>Funding Stress Index</h2>
      <div id="timeframe">{''.join(f'<button>{n}</button>' for n in ('3M','6M','1Y','3Y','Max'))}</div></div>
      <div id="focus-chart"></div></section>
      <section class="box pipeline"><div class="panel-line"><h2>Fragility chain</h2>
      <button class="text-btn" data-open="analysis">Details {icon('arrow-up-right')}</button></div>
      <div class="steps">{rows}</div></section></div>
    <div class="panel-line pulse-line"><h2>Key indicators</h2>
    <div class="periods" aria-label="Indicator change period"><button>1W</button><button>1M</button><button>3M</button></div></div>
    <div class="ticker-grid" id="indicators"></div>
    <div class="v-bottom"><section class="box"><div class="panel-line"><h2>What changed</h2>
    <small>Past 7 days</small></div><ul class="moves">{lines(weekly[:4], 'No changes reported.')}</ul>{more}</section>
    <section class="box"><div class="panel-line"><h2>Upcoming events</h2><a class="text-btn" href="calendar.html">Calendar {icon('arrow-up-right')}</a></div>
    <ul class="cal-list">{lines(events[:5], 'No listed events in the next two weeks.')}</ul></section></div>
    <dialog id="analysis"><div class="panel-line"><h2>Risk assessment · 风险总览</h2>
    <button class="ico" aria-label="Close details" data-close>{icon('x')}</button></div>
    {banner}{doc.select_one('.takeaway')}{doc.select_one('.chain-grid')}{doc.select_one('.chain-log') or ''}</dialog>"""


def build(source, dest, modules):
    raw = source.read_text(encoding="utf-8")
    doc = BeautifulSoup(raw, "html.parser")
    js = doc.find("script", src=False, id=False).string
    parts = split_script(js)
    charts = js_value(js, "MFD")
    states = "".join(re.findall(r'<script id="(?:hgex|dash)-state"[^>]*>.*?</script>', raw, re.S))
    assert states.count('type="application/json"') == 2
    doc.select_one("#hgex-state").extract()
    dest.mkdir(parents=True, exist_ok=True)
    assets = dest / "ui"
    assets.mkdir(exist_ok=True)
    for lib, path, filename in [("@fontsource-variable/inter", "files/inter-latin-wght-normal.woff2", "inter.woff2"),
                                ("plotly.js-dist-min", "plotly.min.js", "plotly.min.js"),
                                ("lucide-static", "LICENSE", "icons.txt")]:
        shutil.copyfile(modules / lib / path, assets / filename)
        if path != "LICENSE":
            shutil.copyfile(modules / lib / "LICENSE", assets / (filename + ".LICENSE.txt"))
    for fname in ("desk.css", "desk.js", "cds.js", "cds.css"):
        shutil.copyfile(ROOT / "web" / fname, assets / fname)
    (assets / "charts.css").write_text("\n".join(x.get_text() for x in doc.select("style")))

    def icon(key):
        svg = (modules / "lucide-static/icons" / (key + ".svg")).read_text()
        return svg[svg.index("<svg"):].replace("<svg", '<svg aria-hidden="true"', 1)

    def section(key):
        node = doc.select_one("#sec-" + key)
        node["data-mobile"] = "open"
        return str(node)

    def area(key):
        return doc.select_one("#sec-" + key + " .sec-body")

    links = {"sec-" + k: v for k, v in dict(lpi="liquidity", funding="funding", fedbs="liquidity",
             credit="credit", rates="rates", crowding="positioning", amplifiers="volatility",
             recovery="recovery", calendar="calendar", methods="health").items()}
    links.update({"sofr-hero": "funding", "funding-pressure": "funding"})
    for a in doc.select('.stage[href^="#"]'):
        a["href"] = links[a["href"][1:]] + ".html" + a["href"]
    crowd = area("crowding")
    breadth = []
    for child in list(crowd.find_all(recursive=False)):
        if set(child.get("class", [])) & {"cot-fresh", "cot-stale"}:
            break
        breadth.append(str(child.extract()))
    assert crowd.select_one(".cot-fresh,.cot-stale"), "Missing COT boundary"
    # Preserve the detailed card even when FSI is unavailable.
    cds = json.loads((ROOT / ai_credit.OUTPUT).read_text())
    cds = ai_credit.current_view(cds, date.fromisoformat(js_value(js, "today")))
    cds_lag = (date.fromisoformat(cds["asof"]) - date.fromisoformat(cds["through"])).days
    cds_health = (f'<div class="related"><a href="ai-credit.html">AI Credit Stress · DTCC SEC ↗</a>'
                  f'<span>Separate feed · Through {cds["through"]} UTC · '
                  f'{"STALE" if cds_lag > 1 else "Partial year" if any((date.fromisoformat(cds["through"])-date.fromisoformat(d)).days<365 for d in cds["missing"]) else "Up to date"}'
                  f' · {len(cds["missing"])} missing files since {cds["start"]}</span></div>')
    content = {
        "index": summary(doc, js, icon),
        "watchlist": '<div id="favorites"></div>',
        "funding": str(doc.select_one(".sofr-hero")) + str(doc.select_one(".fsi-card")) + section("funding"),
        "liquidity": section("lpi") + section("fedbs"),
        "credit": '<div class="related"><a href="ai-credit.html">AI Credit Stress · Single-name CDS ↗</a></div>' + section("credit"),
        "rates": section("rates"),
        "breadth": "".join(breadth), "positioning": section("crowding"),
        "volatility": ('<div class="related"><a href="recovery.html#chart-vix">VIX spot ↗</a>'
                       '<a href="recovery.html#chart-vix-term">VIX term structure ↗</a>'
                       '<a href="recovery.html#chart-corr">Sector correlation ↗</a></div>'
                       + section("amplifiers")), "recovery": section("recovery"),
        "calendar": section("calendar"), "health": cds_health + section("methods"),
        "ai-credit": (ROOT / "web/cds.html").read_text() +
                     f'<script type="application/json" id="cds-data">{pack(cds)}</script>',
        "methods": (ROOT / "web/methods.html").read_text(),
    }
    catalog = {}
    def add(key, page, title, unit="", dates=None, values=None):
        item = {"name": title, "page": page, "unit": unit, "linkOnly": not unit and key not in PRIMARY}
        if dates and values:
            assert len(dates) == len(values)
            length = len(values) if key == "chart-fsi" else 100
            item.update(x=dates[-length:], y=values[-length:])
        catalog[key] = item

    # Retain the source's freshness decision when summarising historical charts.
    def mark_unavailable(selector, keys, reason="Stale"):
        if doc.select_one(selector):
            for key in keys:
                if key in catalog:
                    catalog[key]["unavailable"] = reason

    # Only ship full Plotly time series to their owning page.
    local_charts = {}
    for page, html in content.items():
        ids = set(re.findall(r' id="([^"]+)"', html))
        local_charts[page] = {}
        for group, plots in charts.items():
            owned = [c for c in plots if c["id"] in ids]
            if owned:
                local_charts[page][group] = owned
            for c in owned:
                t = c["traces"][0]
                key = c["id"]
                name = LABELS.get(key) or c.get("title") or t["name"]
                if c.get("mini") or key == "chart-fsi":
                    add(key, page, name, c["unit"], t["x"], t["y"])
                else:
                    add(key, page, name)
    for card in doc.select(".mc.st-na, .fast-card:has(.fast-stale), .gex-card:has(.gex-cached)") + [
            node for element in breadth for node in BeautifulSoup(element, "html.parser").select(".fast-card:has(.fast-stale)")]:
        for chart in card.select(".mfd-chart[id]"):
            if chart["id"] in catalog:
                catalog[chart["id"]]["unavailable"] = "Cached" if card.select_one(".gex-cached") else "Stale"
    sfr = js_value(js, "SFR")
    add("chart-sofr-hero", "funding", "SOFR − IORB", "bp",
        sfr.get("dates") if doc.select_one("#chart-sofr-hero") else None, sfr.get("raw"))
    add("chart-lpi", "liquidity", "Liquidity Pressure Index (LPI)", "score", js_value(js, "lpiD"), js_value(js, "lpiV"))
    vix = re.search(r'newPlot\("chart-vix",\[\{x:(\[.*?\]),y:(\[.*?\]),', js)
    if vix:
        add("chart-vix", "recovery", "VIX spot", "index", json.loads(vix[1]), json.loads(vix[2]))
    for key, data in js_value(js, "COTC").items():
        node = doc.find(id="cot-chart-" + key)
        if node:
            name = node.find_parent(class_="cot-card").select_one(".cot-sym").text
            add(node["id"], "positioning", "COT · " + name, "contracts", data["dates"], data["net"])
    mark_unavailable(".cot-stale", [k for k in catalog if k.startswith("cot-chart-")])
    mark_unavailable(".lpi-stale-flag", ["chart-lpi"] + [k for k in catalog if k.startswith("lfc-")])
    if " (stale)" in doc.select_one(".fsi-sub").text:
        mark_unavailable(".fsi-sub", ["chart-fsi"])
    if not js_value(js, "VIX_OK"):
        mark_unavailable("#chart-vix", ["chart-vix"], "Unconfirmed")
    for key, label, page in [("chart-lpi-full", "LPI history", "liquidity"),
                             ("chart-tail", "Conditional tail risk", "liquidity"),
                             ("chart-regime-clock", "Regime clock", "liquidity"),
                             ("chart-corr", "Sector correlation", "recovery"),
                             ("chart-vix-term", "VIX term structure", "recovery"),
                             ("chart-hgex-spy", "SPY gamma by strike", "volatility"),
                             ("chart-cot", "CTA proxy", "recovery"),
                             ("funding-pressure", "Dollar funding pressure", "funding")]:
        if doc.find(id=key):
            add(key, page, label)
    for key in PRIMARY:
        if key not in catalog:
            add(key, {"mcc-oas-hy":"credit","mcc-dgs10":"rates","mcc-netliq":"liquidity",
                      "fcc-tape-rsp":"breadth","gxc-spy":"volatility","chart-vix":"recovery"}[key],
                LABELS.get(key, {"mcc-netliq":"Net liquidity","fcc-tape-rsp":"RSP / SPY","gxc-spy":"SPY net GEX","chart-vix":"VIX spot"}.get(key)))
    stamp = doc.select_one(".timestamp").text.replace("Last updated: ", "")
    for item in cds["issuers"]:
        name = item["name"] + " · " + item["id"] + " 5Y CDS"
        add("cds-" + item["id"], "ai-credit", name)
    chip = doc.select_one(".health-chip")
    icons = {key: icon(key) for key in ("star", "arrow-up-right", "x", "search", "plus")}
    for page, html in content.items():
        nav = ""
        for key, (label, zh, glyph) in PAGES.items():
            if key in GROUPS:
                nav += f'<div class="group">{GROUPS[key]}</div>'
            current = ' aria-current="page"' if key == page else ''
            nav += f'<a href="{key}.html" title="{label}"{current}>{icon(glyph)}<span>{label}</span></a>'
        title, zh, _ = PAGES[page]
        header = "" if page == "index" else f'<div class="v-heading"><h1>{title}</h1><span>{zh}</span></div>'
        scripts = ""
        if page == "ai-credit":
            scripts = '<script src="ui/cds.js" defer></script>'
        elif page not in ("index", "methods", "watchlist", "health"):
            render = parts["render"]
            scripts = ('<script src="ui/plotly.min.js"></script><script>\n' + parts["base"]
                       + parts.get(page, "") + "var MFD=" + pack(local_charts[page]) + ";\n"
                       + render + "})();\n" + js[js.index("(function(){\n  var links="):] + "</script>")
        names = {key: value[:2] for key, value in PAGES.items()}
        meta = {k: (v if page == "watchlist" or (page == "index" and k in PRIMARY + ["chart-fsi"])
                    else {j: v[j] for j in ("name","page")}) for k,v in catalog.items()}
        config = dict(page=page, pages=names, links=links, items=meta, icons=icons, primary=PRIMARY,
                      fsiBand=(doc.select_one(".fsi-val .mc-badge").text if doc.select_one(".fsi-val .mc-badge") else ""))
        result = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
        <meta name="viewport" content="width=device-width,initial-scale=1">
        <title>{title} · Market Fragility Dashboard</title>
        <link rel="preload" href="ui/inter.woff2" as="font" type="font/woff2" crossorigin>
        <link rel="stylesheet" href="ui/charts.css"><link rel="stylesheet" href="ui/desk.css">
        {'<link rel="stylesheet" href="ui/cds.css">' if page == "ai-credit" else ''}</head>
        <body data-page="{page}"><aside id="rail">
        <a class="brand" href="index.html" title="Market Fragility Dashboard">{icon('activity')}<span>Market Fragility</span></a>
        <nav>{nav}</nav>
        <a class="status-link" href="health.html" title="{escape(chip.text)}">{icon('radio')}<span>{escape(chip.text)}</span></a>
        </aside><button id="shade" aria-label="Close menu"></button>
        <main><header class="toolbar"><button class="ico" id="menu" aria-label="Toggle navigation" title="Toggle navigation">{icon('panel-left')}</button>
        <button id="find" aria-label="Search indicators">{icon('search')}<span>Search indicators</span><kbd>Ctrl K</kbd></button>
        <span class="stamp">{icon('clock-3')} <span>Updated</span> {escape(stamp)}</span></header>
        <article>{header}{html}</article></main>
        <dialog id="finder"><div class="panel-line">{icon('search')}<input type="search" aria-label="Search indicators and pages" placeholder="Search indicators and pages" autocomplete="off">
        <button data-close class="ico" aria-label="Close search">{icon('x')}</button></div><div id="results"></div></dialog>
        {states if page == "index" else ""}
        <script id="desk-data" type="application/json">{pack(config)}</script>
        {scripts}<script src="ui/desk.js"></script></body></html>"""
        (dest / (page + ".html")).write_text(result, encoding="utf-8")
    print(f"V5: {len(content)} pages, {len(catalog)} indicator links")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--modules", type=Path, default=Path("node_modules"))
    args = parser.parse_args()
    build(args.source, args.dest, args.modules)
