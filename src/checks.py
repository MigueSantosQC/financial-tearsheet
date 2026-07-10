"""
Data-quality checks: run BEFORE analyzing, exactly like an auditor agrees the
trial balance before testing it. Each check returns (severity, message).
ERROR = the data contradicts itself; WARN = suspicious; INFO = disclosure.
"""
from ratios import add, div, sub

NON_NEGATIVE = ["revenue", "total_assets", "current_assets", "current_liabilities",
                "inventories", "receivables", "cash", "short_term_investments", "equity"]


def run_checks(fin):
    d, years = fin["data"], fin["years"]
    out = []

    def g(item, y):
        return d.get(item, {}).get(y)

    for y in years:
        # 1. Balance sheet equation: assets = equity + liabilities (0.5% tolerance)
        ta = g("total_assets", y)
        rhs = add(add(g("equity", y), g("non_current_liabilities", y)), g("current_liabilities", y))
        if ta is not None and rhs is not None:
            gap = abs(ta - rhs)
            if div(gap, ta) and gap / ta > 0.005:
                out.append(("ERROR", f"{y}: balance sheet does not balance "
                                     f"(assets {ta:,.0f} vs equity+liabilities {rhs:,.0f})."))
        # 2. Gross profit cannot exceed revenue
        if (v := sub(g("revenue", y), g("gross_profit", y))) is not None and v < 0:
            out.append(("ERROR", f"{y}: gross profit exceeds revenue."))
        # 3. EBIT should not exceed EBITDA (D&A is rarely negative)
        if (v := sub(g("ebitda", y), g("ebit", y))) is not None and v < 0:
            out.append(("WARN", f"{y}: EBIT above EBITDA — check the two lines."))
        # 4. Current asset components should not exceed the current assets total
        comp = add(add(g("inventories", y), g("receivables", y)),
                   add(g("cash", y), g("short_term_investments", y)))
        ca = g("current_assets", y)
        if comp is not None and ca is not None and comp > ca * 1.02:
            out.append(("WARN", f"{y}: current asset components ({comp:,.0f}) exceed the stated total ({ca:,.0f})."))
        # 5. Signs
        for item in NON_NEGATIVE:
            v = g(item, y)
            if v is not None and v < 0:
                out.append(("WARN", f"{y}: {item} is negative ({v:,.0f})."))

    # 6. Disclosure: what is missing entirely
    missing = [f"{item} ({y})" for item, vals in d.items() for y, v in vals.items() if v is None]
    if missing:
        out.append(("INFO", "Missing inputs left blank (not fabricated): " + ", ".join(missing) + "."))
    if not any(level == "ERROR" for level, _ in out):
        out.insert(0, ("INFO", "Internal consistency checks passed (balance sheet equation, margin sanity, signs)."))
    return out
