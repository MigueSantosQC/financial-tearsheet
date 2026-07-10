"""
Layer 3: presentation. Computed ratios -> one-page A4 PDF via ReportLab.
Knows nothing about where data came from. All styling constants live up top.
"""
from datetime import date

from reportlab.graphics.shapes import Drawing, PolyLine, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (BaseDocTemplate, Frame, PageTemplate, Paragraph,
                                Spacer, Table, TableStyle)

from ratios import (audit_flags, compute_ratios, div, fmt_delta, fmt_value,
                    load_config, scenarios, trend)

# ---- palette / type ----
NAVY = colors.HexColor("#1a2e4a")
LIGHT = colors.HexColor("#eef1f6")
MID = colors.HexColor("#c9d2e0")
GOOD = colors.HexColor("#1e7d32")
BAD = colors.HexColor("#b3261e")
GREY = colors.HexColor("#5a6472")

def P(**kw):
    return ParagraphStyle("s", **{"fontName": "Helvetica", "fontSize": 8, "leading": 10, **kw})

STY_H = ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=9, textColor=NAVY, spaceAfter=2)
STY_NOTE = P(textColor=GREY, fontSize=7, leading=9)
STY_WARN = P(textColor=BAD, fontSize=7, leading=9)


CUR_SYM = {"EUR": "€", "USD": "$", "GBP": "£", "CHF": "CHF ", "JPY": "¥"}


def _money_table(fin, cur="€"):
    d, years = fin["data"], fin["years"]
    rows_def = [("Revenue", "revenue"), ("Gross profit", "gross_profit"),
                ("EBITDA", "ebitda"), ("EBIT", "ebit"), ("Net income", "net_income"),
                ("Total assets", "total_assets"), ("Equity", "equity"),
                ("Inventories", "inventories"), ("Cash + ST investments", None)]
    body = [[f"{cur}m"] + years]
    for label, key in rows_def:
        if key:
            vals = [d[key][y] for y in years]
        else:
            vals = [None if (d["cash"][y] is None or d["short_term_investments"][y] is None)
                    else d["cash"][y] + d["short_term_investments"][y] for y in years]
        body.append([label] + [("–" if v is None else f"{v:,.0f}") for v in vals])
    t = Table(body, colWidths=[40 * mm] + [21 * mm] * len(years))
    t.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, -1), "Helvetica", 8),
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8),
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("LINEBELOW", (0, -1), (-1, -1), 0.5, MID),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    return t


def _trend_chart(fin, cur="€", w=68 * mm, h=48 * mm):
    """Revenue bars + net margin line. Hand-drawn shapes: no chart library magic to debug."""
    d, years = fin["data"], fin["years"]
    pts = [(y, d["revenue"][y], div(d["net_income"][y], d["revenue"][y]))
           for y in years if d["revenue"][y] is not None]
    dr = Drawing(w, h)
    if not pts:
        return dr
    left, bottom, top = 2 * mm, 8 * mm, 10 * mm
    plot_w, plot_h = w - left - 2 * mm, h - bottom - top
    n = len(pts)
    max_rev = max(r for _, r, _ in pts) * 1.12
    bar_w = plot_w / (n * 1.8)
    margins = [m for _, _, m in pts if m is not None]
    m_lo, m_hi = (min(margins) - 0.01, max(margins) + 0.01) if margins else (0, 1)
    line = []
    for i, (y, rev, m) in enumerate(pts):
        cx = left + plot_w * (i + 0.5) / n
        bh = plot_h * rev / max_rev
        dr.add(Rect(cx - bar_w / 2, bottom, bar_w, bh, fillColor=NAVY, strokeColor=None))
        dr.add(String(cx, bottom + bh + 1.5 * mm, f"{rev / 1000:,.1f}",
                      fontName="Helvetica-Bold", fontSize=6.5, fillColor=NAVY, textAnchor="middle"))
        dr.add(String(cx, bottom - 3.5 * mm, y, fontName="Helvetica", fontSize=6.5,
                      fillColor=GREY, textAnchor="middle"))
        if m is not None:
            my = bottom + plot_h * (m - m_lo) / (m_hi - m_lo)
            line.append((cx, my))
            label_y = min(my + 1.8 * mm, bottom + plot_h - 2.5 * mm)
            dr.add(String(cx, label_y, f"{m * 100:.1f}%",
                          fontName="Helvetica", fontSize=6, fillColor=GOOD, textAnchor="middle"))
    if len(line) > 1:
        dr.add(PolyLine([c for xy in line for c in xy], strokeColor=GOOD, strokeWidth=1.2))
    dr.add(String(left, h - 4 * mm, f"Revenue ({cur}bn, bars)  ·  net margin (line)",
                  fontName="Helvetica", fontSize=6.5, fillColor=GREY))
    return dr


def _ratio_table(ratios, years):
    body = [["Ratio"] + years + ["Δ YoY"]]
    styles, group_rows = [], []
    last_group = None
    for r in ratios:
        if r.group != last_group:
            group_rows.append(len(body))
            body.append([r.group] + [""] * (len(years) + 1))
            last_group = r.group
        delta, direction = trend(r, years)
        body.append([r.name] + [fmt_value(r.values[y], r.fmt) for y in years]
                    + [fmt_delta(delta, r.fmt)])
        if direction in ("good", "bad"):
            styles.append(("TEXTCOLOR", (-1, len(body) - 1), (-1, len(body) - 1),
                           GOOD if direction == "good" else BAD))
    t = Table(body, colWidths=[42 * mm] + [21 * mm] * len(years) + [21 * mm])
    base = [
        ("FONT", (0, 0), (-1, -1), "Helvetica", 8),
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8),
        ("FONT", (-1, 1), (-1, -1), "Helvetica-Bold", 8),
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
        ("LINEBELOW", (0, -1), (-1, -1), 0.5, MID),
    ]
    for gr in group_rows:
        base += [("BACKGROUND", (0, gr), (-1, gr), MID),
                 ("FONT", (0, gr), (0, gr), "Helvetica-Bold", 8),
                 ("TEXTCOLOR", (0, gr), (0, gr), NAVY)]
    t.setStyle(TableStyle(base + styles))
    return t


def _scenario_table(sc, currency):
    cases = ("Downside", "Base", "Upside")
    body = [["FY next (illustrative)", *cases],
            ["Revenue growth", *(f"{sc[c]['growth'] * 100:+.1f}%" for c in cases)],
            ["Net margin", *(f"{sc[c]['margin'] * 100:.1f}%" for c in cases)],
            [f"Revenue ({currency}m)", *(f"{sc[c]['revenue']:,.0f}" for c in cases)],
            [f"Net income ({currency}m)", *(f"{sc[c]['net_income']:,.0f}" for c in cases)]]
    t = Table(body, colWidths=[34 * mm, 17 * mm, 17 * mm, 17 * mm])
    t.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, -1), "Helvetica", 7.5),
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7.5),
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("FONT", (0, -1), (-1, -1), "Helvetica-Bold", 7.5),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    return t


def build_pdf(fin, out_path, checks=None):
    meta, years = fin["meta"], fin["years"]
    config = load_config()
    ratios = compute_ratios(fin, config)
    flags = audit_flags(ratios, years)
    sc = scenarios(fin, config)
    cur = CUR_SYM.get(meta.get("currency", ""), meta.get("currency", ""))

    def header(canvas, doc):
        canvas.saveState()
        w, h = A4
        canvas.setFillColor(NAVY)
        canvas.rect(0, h - 26 * mm, w, 26 * mm, stroke=0, fill=1)
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 15)
        canvas.drawString(14 * mm, h - 15 * mm, meta.get("company", "Company"))
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#b9c4d6"))
        fye = meta.get("fiscal_year_end", {}).get(years[-1], "")
        canvas.drawString(14 * mm, h - 21 * mm,
                          f"{meta.get('ticker', '')}   |   FYE {fye}   |   {meta.get('currency', '')} millions   |   Financial tear-sheet")
        canvas.drawRightString(w - 14 * mm, h - 21 * mm, f"Generated {date.today().isoformat()}")
        canvas.setFillColor(GREY)
        canvas.setFont("Helvetica", 6.5)
        canvas.drawString(14 * mm, 10 * mm, f"Source: {meta.get('source', '')}")
        canvas.drawString(14 * mm, 6.5 * mm,
                          "Automated analytical review for information only — not investment advice, not an audit opinion. Scenarios are illustrative.")
        canvas.restoreState()

    doc = BaseDocTemplate(out_path, pagesize=A4,
                          leftMargin=14 * mm, rightMargin=14 * mm,
                          topMargin=30 * mm, bottomMargin=15 * mm)
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="main")
    doc.addPageTemplates([PageTemplate(id="p", frames=[frame], onPage=header)])

    # data-quality warnings (from checks.py) render first, in red
    flag_paras = [Paragraph(f"• Data quality — {msg}", STY_WARN)
                  for level, msg in (checks or []) if level in ("ERROR", "WARN")]
    flag_paras += [Paragraph(f"• {n}", STY_NOTE) for n in flags]

    top = Table([[_money_table(fin, cur), _trend_chart(fin, cur)]], colWidths=[107 * mm, 72 * mm])
    top.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                             ("LEFTPADDING", (0, 0), (0, 0), 0)]))
    bottom = Table([[
        [Paragraph("Analytical review flags", STY_H)] + flag_paras,
        [Paragraph("Scenario view", STY_H), _scenario_table(sc, cur)],
    ]], colWidths=[92 * mm, 90 * mm])
    bottom.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("LEFTPADDING", (0, 0), (0, 0), 0)]))

    doc.build([
        Paragraph("Financial snapshot & trend", STY_H), top, Spacer(0, 5 * mm),
        Paragraph("Key ratios & trend", STY_H), _ratio_table(ratios, years), Spacer(0, 5 * mm),
        bottom,
    ])
    return out_path
