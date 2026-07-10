"""One-page financial tear-sheet generator. CSV or Excel in, PDF out.

    python main.py --csv data/ITX_financials.csv
    python main.py --csv my_company.xlsx
    python main.py --ticker AAPL              # fetch first (needs internet), then render
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))
from checks import run_checks
from ratios import load_financials
from tearsheet import build_pdf


def main():
    p = argparse.ArgumentParser(description="Generate a one-page PDF tear-sheet from company financials.")
    p.add_argument("--csv", help="Path to financials file, .csv or .xlsx (see data/ITX_financials.csv for schema)")
    p.add_argument("--ticker", help="Fetch financials from Yahoo Finance first (writes the CSV, then renders)")
    p.add_argument("--out", help="Output PDF path (default: out/<TICKER>_tearsheet.pdf)")
    a = p.parse_args()

    if not a.csv and not a.ticker:
        p.error("provide --csv or --ticker")

    path = a.csv
    if a.ticker:
        from fetch import fetch
        path = path or f"data/{a.ticker.split('.')[0]}_financials.csv"
        fetch(a.ticker, path)

    fin = load_financials(path)

    # audit habit: validate before analyzing
    checks = run_checks(fin)
    print("Data checks:")
    for level, msg in checks:
        print(f"  [{level}] {msg}")
    if any(level == "ERROR" for level, _ in checks):
        print("  -> ERRORs above mean the inputs contradict themselves. The PDF will still "
              "render, with the problem printed on the sheet, but fix the data first.")

    ticker = fin["meta"].get("ticker", "company").split(".")[0]
    out = a.out or f"out/{ticker}_tearsheet.pdf"
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    build_pdf(fin, out, checks=checks)
    print(f"Tear-sheet written to {out}")


if __name__ == "__main__":
    main()
