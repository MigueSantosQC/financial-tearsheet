"""
Layer 2: ratio engine.
Reads the interchange file (CSV or XLSX), computes ratios + YoY trend, generates
audit-style flags and a driver-based scenario table. Pure computation.

Design rule: every ratio is DECLARED as data (name, group, format, polarity,
flag threshold), not written as one-off code. Trends and flags derive from the
declaration, so adding a ratio is one line and the flags section updates itself.
Judgment values (thresholds, scenario assumptions) live in config.json.
"""
import csv
import json
import os
from dataclasses import dataclass, field

META_KEYS = {"company", "ticker", "currency", "unit", "source", "fiscal_year_end"}

DEFAULT_CONFIG = {
    "flag_thresholds": {},   # ratio name -> override; defaults are set per-ratio below
    "scenarios": {
        "downside": {"growth_delta": -0.05, "margin_delta": -0.010},
        "upside": {"growth_delta": 0.035, "margin_delta": 0.005},
    },
}


def load_config(path=None):
    """Merge config.json (if present) over code defaults. Missing file is fine."""
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))  # deep copy
    if path is None:
        path = os.path.join(os.path.dirname(__file__), "..", "config.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            user = json.load(f)
        cfg["flag_thresholds"].update(user.get("flag_thresholds", {}))
        for k in ("downside", "upside"):
            cfg["scenarios"][k].update(user.get("scenarios", {}).get(k, {}))
    return cfg


# ---------- loading ----------

def _read_rows(path):
    """Return the raw grid from a CSV or XLSX file. Same schema either way."""
    if path.lower().endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook
        ws = load_workbook(path, data_only=True).active
        rows = []
        for row in ws.iter_rows():
            rows.append(["" if c.value is None else str(c.value) for c in row])
        return rows
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.reader(f))


def load_financials(path):
    """Parse into {'meta': {...}, 'years': [...], 'data': {item: {year: float|None}}}."""
    rows = _read_rows(path)
    header = rows[0]
    years = [y for y in header[1:] if y.strip()]
    meta, data = {}, {}
    for row in rows[1:]:
        if not row or not row[0].strip():
            continue
        item, values = row[0].strip(), (row[1:] + [""] * len(years))[:len(years)]
        if item == "fiscal_year_end":
            meta[item] = {y: v.split(" ")[0] for y, v in zip(years, values)}  # tolerate Excel datetimes
        elif item in META_KEYS:
            meta[item] = values[0]
        else:
            data[item] = {y: (float(v) if str(v).strip() else None) for y, v in zip(years, values)}
    return {"meta": meta, "years": years, "data": data}


# ---------- safe arithmetic (missing data -> None, never a crash) ----------

def div(a, b):
    return a / b if (a is not None and b not in (None, 0)) else None

def sub(a, b):
    return a - b if (a is not None and b is not None) else None

def add(a, b):
    return a + b if (a is not None and b is not None) else None


# ---------- ratio declarations ----------

@dataclass
class Ratio:
    name: str
    group: str
    fmt: str                    # 'pct', 'x', 'days', 'money'
    higher_is_better: bool
    values: dict = field(default_factory=dict)   # year -> float|None
    flag_threshold: float = None  # adverse YoY move that triggers a flag


def compute_ratios(fin, config=None):
    config = config or load_config()
    d, years = fin["data"], fin["years"]

    def g(item, y):
        return d.get(item, {}).get(y)

    specs = []

    def ratio(name, group, fmt, hib, func, flag=None):
        r = Ratio(name, group, fmt, hib, {y: func(y) for y in years}, flag)
        specs.append(r)

    def yoy(item):
        def f(y):
            i = years.index(y)
            return div(sub(g(item, y), g(item, years[i - 1])), g(item, years[i - 1])) if i > 0 else None
        return f

    def cogs(y):
        return sub(g("revenue", y), g("gross_profit", y))

    # --- the declaration table: name, group, format, higher-is-better, formula, default threshold ---
    ratio("Revenue growth",    "Growth",     "pct",  True,  yoy("revenue"),    -0.02)
    ratio("Net income growth", "Growth",     "pct",  True,  yoy("net_income"), -0.05)
    ratio("Gross margin",      "Margins",    "pct",  True,  lambda y: div(g("gross_profit", y), g("revenue", y)), -0.01)
    ratio("EBITDA margin",     "Margins",    "pct",  True,  lambda y: div(g("ebitda", y), g("revenue", y)), -0.01)
    ratio("EBIT margin",       "Margins",    "pct",  True,  lambda y: div(g("ebit", y), g("revenue", y)), -0.01)
    ratio("Net margin",        "Margins",    "pct",  True,  lambda y: div(g("net_income", y), g("revenue", y)), -0.01)
    ratio("Return on equity",  "Returns",    "pct",  True,  lambda y: div(g("net_income", y), g("equity", y)), -0.02)
    ratio("Return on assets",  "Returns",    "pct",  True,  lambda y: div(g("net_income", y), g("total_assets", y)))
    ratio("Current ratio",     "Liquidity",  "x",    True,  lambda y: div(g("current_assets", y), g("current_liabilities", y)), -0.15)
    ratio("Quick ratio",       "Liquidity",  "x",    True,  lambda y: div(sub(g("current_assets", y), g("inventories", y)), g("current_liabilities", y)), -0.15)
    ratio("Cash + ST investments", "Liquidity", "money", True, lambda y: add(g("cash", y), g("short_term_investments", y)), -1500)
    ratio("Inventory days",    "Efficiency", "days", False, lambda y: div(g("inventories", y), div(cogs(y), 365.0)), 8)
    ratio("Receivable days",   "Efficiency", "days", False, lambda y: div(g("receivables", y), div(g("revenue", y), 365.0)), 5)
    ratio("Asset turnover",    "Efficiency", "x",    True,  lambda y: div(g("revenue", y), g("total_assets", y)))
    ratio("Equity / assets",   "Solvency",   "pct",  True,  lambda y: div(g("equity", y), g("total_assets", y)), -0.03)

    # config.json overrides the per-ratio defaults
    for r in specs:
        if r.name in config["flag_thresholds"]:
            r.flag_threshold = config["flag_thresholds"][r.name]
    return specs


# ---------- trend + flags ----------

def trend(ratio, years):
    """Change latest vs prior year: (delta, 'good'/'bad'/'flat') or (None, None)."""
    if len(years) < 2:
        return None, None
    cur, prev = ratio.values.get(years[-1]), ratio.values.get(years[-2])
    if cur is None or prev is None:
        return None, None
    delta = cur - prev
    if abs(div(delta, prev) or 0) < 0.005:
        return delta, "flat"
    good = (delta > 0) == ratio.higher_is_better
    return delta, ("good" if good else "bad")


def audit_flags(ratios, years):
    """Analytical-review notes: adverse moves beyond each ratio's threshold."""
    notes = []
    for r in ratios:
        if r.flag_threshold is None:
            continue
        limit = r.flag_threshold if r.flag_threshold < 0 else -r.flag_threshold
        # Growth ratios ARE a change measure: an outright decline past the
        # threshold is flagged on its own, even without a prior-year comparison.
        cur = r.values.get(years[-1])
        if r.group == "Growth" and cur is not None and cur <= limit:
            notes.append(f"{r.name} is {fmt_value(cur, r.fmt)} — decline beyond "
                         f"threshold, investigate driver.")
            continue
        delta, direction = trend(r, years)
        if delta is None or direction != "bad":
            continue
        adverse = delta if r.higher_is_better else -delta
        if adverse <= limit:
            notes.append(f"{r.name}: {fmt_value(r.values[years[-2]], r.fmt)} → "
                         f"{fmt_value(r.values[years[-1]], r.fmt)} — adverse move, investigate driver.")
    if not notes:
        notes.append("No ratio moved adversely beyond flag thresholds vs prior year.")
    missing = sorted({r.name for r in ratios
                      for y, v in r.values.items() if v is None and years.index(y) > 0})
    if missing:
        notes.append("Not computable for all periods (missing inputs): " + ", ".join(missing) + ".")
    return notes


# ---------- scenarios ----------

def scenarios(fin, config=None):
    """Illustrative next-FY projection from two drivers: revenue growth and net margin."""
    config = config or load_config()
    d, years = fin["data"], fin["years"]
    last = years[-1]
    rev, ni = d["revenue"][last], d["net_income"][last]
    prev_rev = d["revenue"][years[-2]] if len(years) > 1 else None
    base_g = div(sub(rev, prev_rev), prev_rev) or 0.03
    base_m = div(ni, rev)
    dn, up = config["scenarios"]["downside"], config["scenarios"]["upside"]
    cases = {
        "Downside": (base_g + dn["growth_delta"], base_m + dn["margin_delta"]),
        "Base":     (base_g, base_m),
        "Upside":   (base_g + up["growth_delta"], base_m + up["margin_delta"]),
    }
    out = {}
    for name, (growth, margin) in cases.items():
        proj_rev = rev * (1 + growth)
        out[name] = {"growth": growth, "margin": margin,
                     "revenue": proj_rev, "net_income": proj_rev * margin}
    return out


# ---------- formatting ----------

def fmt_value(v, fmt):
    if v is None:
        return "–"
    if fmt == "pct":
        return f"{v * 100:.1f}%"
    if fmt == "x":
        return f"{v:.2f}x"
    if fmt == "days":
        return f"{v:.0f}"
    if fmt == "money":
        return f"{v:,.0f}"
    return f"{v:,.1f}"


def fmt_delta(delta, fmt):
    if delta is None:
        return ""
    sign = "+" if delta >= 0 else "−"
    a = abs(delta)
    if fmt == "pct":
        return f"{sign}{a * 100:.1f}pp"
    if fmt == "x":
        return f"{sign}{a:.2f}x"
    if fmt == "days":
        return f"{sign}{a:.0f}d"
    if fmt == "money":
        return f"{sign}{a:,.0f}"
    return f"{sign}{a:,.1f}"
