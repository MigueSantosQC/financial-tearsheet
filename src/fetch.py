"""
Layer 1 (optional): ticker -> interchange CSV via yfinance.
Best-effort: Yahoo line-item names drift, so every mapping is a list of candidates
and anything not found is simply left blank - the ratio engine tolerates gaps.
Run this on your own machine (Yahoo is blocked in some sandboxes/CIs):
    python src/fetch.py ITX.MC data/ITX_financials.csv
"""
import csv
import sys

import yfinance as yf

# our schema -> candidate yfinance row labels (statement, [labels])
MAP = {
    "revenue":                 ("income", ["Total Revenue", "Operating Revenue"]),
    "gross_profit":            ("income", ["Gross Profit"]),
    "ebitda":                  ("income", ["EBITDA", "Normalized EBITDA"]),
    "ebit":                    ("income", ["EBIT", "Operating Income"]),
    "net_income":              ("income", ["Net Income", "Net Income Common Stockholders"]),
    "total_assets":            ("balance", ["Total Assets"]),
    "equity":                  ("balance", ["Stockholders Equity", "Total Equity Gross Minority Interest"]),
    "non_current_liabilities": ("balance", ["Total Non Current Liabilities Net Minority Interest"]),
    "current_assets":          ("balance", ["Current Assets"]),
    "current_liabilities":     ("balance", ["Current Liabilities"]),
    "inventories":             ("balance", ["Inventory"]),
    "receivables":             ("balance", ["Accounts Receivable", "Receivables"]),
    "cash":                    ("balance", ["Cash And Cash Equivalents"]),
    "short_term_investments":  ("balance", ["Other Short Term Investments", "Short Term Investments"]),
}


def fetch(ticker_symbol, out_csv):
    t = yf.Ticker(ticker_symbol)
    stmts = {"income": t.income_stmt, "balance": t.balance_sheet}
    info = t.info

    # newest-last fiscal year columns, keep up to 3
    cols = sorted(stmts["income"].columns)[-3:]
    # FY naming convention: a year ending Jan-Jun belongs to the PRIOR calendar
    # year (Inditex FYE Jan-2026 = FY2025); ending Jul-Dec, the SAME year
    # (Apple FYE Sep-2025 = FY2025).
    year_labels = [f"FY{c.year - 1}" if c.month <= 6 else f"FY{c.year}" for c in cols]

    def get(item, col):
        stmt, labels = MAP[item]
        df = stmts[stmt]
        for lb in labels:
            if lb in df.index:
                v = df.loc[lb, col]
                if v == v:  # not NaN
                    return f"{v / 1e6:.0f}"  # Yahoo reports units -> millions
        return ""

    rows = [["item"] + year_labels,
            ["company", info.get("longName", ticker_symbol), "", ""][:len(year_labels) + 1],
            ["ticker", ticker_symbol, "", ""][:len(year_labels) + 1],
            ["currency", info.get("financialCurrency", ""), "", ""][:len(year_labels) + 1],
            ["unit", "millions", "", ""][:len(year_labels) + 1],
            ["source", "Yahoo Finance via yfinance - verify against filed accounts", "", ""][:len(year_labels) + 1],
            ["fiscal_year_end"] + [c.strftime("%Y-%m-%d") for c in cols]]
    for item in MAP:
        rows.append([item] + [get(item, c) for c in cols])

    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)
    print(f"Wrote {out_csv} ({len(year_labels)} fiscal years). Review before use - Yahoo data is unaudited.")


if __name__ == "__main__":
    fetch(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else f"data/{sys.argv[1].split('.')[0]}_financials.csv")
