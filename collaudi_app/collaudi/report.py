"""Report PDF del collaudo (A4 orizzontale), pronto da firmare."""
from __future__ import annotations

import datetime as dt
import io
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

from . import calcoli as K

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont


def _registra_font():
    """Usa Arial (Windows) o DejaVu (Linux) per avere Δ, Ω, ≤, φ; altrimenti Helvetica."""
    coppie = [("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
              ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
              ("/usr/share/fonts/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"),
              ("/Library/Fonts/Arial.ttf", "/Library/Fonts/Arial Bold.ttf")]
    for reg, bold in coppie:
        try:
            pdfmetrics.registerFont(TTFont("AppFont", reg))
            pdfmetrics.registerFont(TTFont("AppFont-Bold", bold))
            pdfmetrics.registerFontFamily("AppFont", normal="AppFont", bold="AppFont-Bold",
                                          italic="AppFont", boldItalic="AppFont-Bold")
            return "AppFont", "AppFont-Bold", True
        except Exception:  # noqa: BLE001
            continue
    return "Helvetica", "Helvetica-Bold", False


FN, FB, UNICODE_OK = _registra_font()
NAVY = colors.HexColor("#052341")
GRID = colors.HexColor("#C8D1DB")
MUTED = colors.HexColor("#5A6B7D")
ES_COL = {"OK": "#1B7440", "Accettabile": "#8D5B00", "NOK": "#B42318", "N.A.": "#35587C",
          "COLLAUDO POSITIVO": "#1B7440", "COLLAUDO CON RISERVE": "#8D5B00", "COLLAUDO NEGATIVO": "#B42318",
          "Aperta": "#B42318", "Chiusa": "#1B7440"}
ES_BG = {"OK": "#E0F2E7", "Accettabile": "#FBEED2", "NOK": "#FBE3DF"}

S_TIT = ParagraphStyle("t", fontName=FB, fontSize=16, textColor=NAVY, spaceAfter=4)
S_H2 = ParagraphStyle("h2", fontName=FB, fontSize=12, textColor=NAVY, spaceBefore=8, spaceAfter=4)
S_TXT = ParagraphStyle("p", fontName=FN, fontSize=9, leading=11)
S_SM = ParagraphStyle("s", fontName=FN, fontSize=7, leading=8.5, alignment=TA_LEFT)
S_SMH = ParagraphStyle("sh", parent=S_SM, fontName=FB, textColor=colors.white)


_SOST = {"Δ": "D", "Ω": "ohm", "≤": "<=", "≥": ">=", "φ": "phi", "±": "+/-"}


def _x(s) -> str:
    s = str(s if s is not None else "")
    if not UNICODE_OK:
        for a, b in _SOST.items():
            s = s.replace(a, b)
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _p(v, style=S_SM, color=None, bold=False):
    t = _x(v)
    if bold:
        t = f"<b>{t}</b>"
    if color:
        t = f'<font color="{color}">{t}</font>'
    return Paragraph(t, style)


def _tbl(data, widths, header=True, extra=None):
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    st = [("GRID", (0, 0), (-1, -1), 0.4, GRID), ("VALIGN", (0, 0), (-1, -1), "TOP"),
          ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
          ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]
    if header:
        st.append(("BACKGROUND", (0, 0), (-1, 0), NAVY))
    t.setStyle(TableStyle(st + (extra or [])))
    return t


def _w(c):
    if c["t"] in ("num", "mis", "sino") or (c["t"] == "calc" and c.get("calc") in ("dir", "usato")):
        return 1.0
    if c["t"] in ("esito", "esito2", "date", "calc", "coll"):
        return 1.4
    if c["k"] in ("descr", "punto", "controllo", "note", "utenza", "sensore", "elemento", "azione", "nome"):
        return 3.0
    return 1.7


def genera_pdf(main: dict, rows: dict, solo_usati: bool = True) -> bytes:
    st = K.all_stats(main, rows)
    ctx = st["ctx"]
    cop = main["cop"]
    esito = main.get("esito") or {}
    page = landscape(A4)
    W = page[0] - 24 * mm
    head = f"Commessa {cop.get('commessa','')}  ·  {cop.get('cliente','')}  ·  {cop.get('macchina','')}  ·  {cop.get('tipo','')}"

    def on_page(cv, doc):
        cv.saveState()
        cv.setFont(FN, 7.5)
        cv.setFillColor(MUTED)
        cv.drawString(12 * mm, 7 * mm, head)
        cv.drawRightString(page[0] - 12 * mm, 7 * mm, f"Pagina {doc.page}")
        cv.restoreState()

    bio = io.BytesIO()
    doc = SimpleDocTemplate(bio, pagesize=page, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm,
                            bottomMargin=14 * mm, title=f"Collaudo {cop.get('commessa','')}", author="Collaudi impianti")
    el = []
    logo = Path(__file__).with_name("vimek_logo.png")
    titolo = [Paragraph("Modulo collaudo", S_TIT), Paragraph(_x(head), S_TXT)]
    if logo.exists():
        h = 16 * mm
        t0 = Table([[Image(str(logo), width=h * 2496 / 2424, height=h), titolo]], colWidths=[h * 1.15, W - h * 1.15])
        t0.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        el.append(t0)
    else:
        el += titolo
    el.append(Spacer(1, 6))

    # copertina in due colonne
    groups = main["def"]["cop"]
    cw = W / 3
    blocks = []
    for g in groups:
        data = [[_p(g["title"], S_SMH), ""]]
        for f in g["fields"]:
            v = cop.get(f["k"], "")
            data.append([_p(f["l"], color="#5A6B7D"), _p(K.fmt_data(v) if f["t"] == "date" else v)])
        blocks.append(_tbl(data, [cw * 0.45 - 3, cw * 0.55 - 3], extra=[("SPAN", (0, 0), (1, 0))]))
    rv = K.rete_vals(cop, main.get("rete"))
    data = [[_p("Parametri di rete", S_SMH), ""]] + [[_p(l, color="#5A6B7D"), _p(K.fmt_num(rv[k]))] for k, l in K.RETE_PARAM]
    blocks.insert(1, _tbl(data, [cw * 0.45 - 3, cw * 0.55 - 3], extra=[("SPAN", (0, 0), (1, 0))]))
    grid = [blocks[i:i + 3] + [""] * (3 - len(blocks[i:i + 3])) for i in range(0, len(blocks), 3)]
    t = Table(grid, colWidths=[cw] * 3)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    el.append(t)

    # sezioni
    for s in main["def"]["secs"]:
        if s.get("hidden"):
            continue
        rs = []
        for r in rows.get(s["id"], []):
            if solo_usati and s.get("usato") and K.usato_of(s, r, ctx) == "No":
                continue
            vals = [K.cell_val(s, c, r, ctx) for c in s["cols"]]
            if any(str(v).strip() for v in vals):
                rs.append(vals)
        if not rs:
            continue
        el.append(PageBreak())
        el.append(Paragraph(_x((s.get("code") + " · " if s.get("code") else "") + s["title"]), S_H2))
        tot = sum(_w(c) for c in s["cols"])
        widths = [W * _w(c) / tot for c in s["cols"]]
        data = [[_p(c["l"], S_SMH) for c in s["cols"]]]
        extra = []
        for ri, vals in enumerate(rs, 1):
            line = []
            for ci, (c, v) in enumerate(zip(s["cols"], vals)):
                if c["t"] == "date":
                    v = K.fmt_data(v)
                elif isinstance(v, (int, float)):
                    v = K.fmt_num(v)
                col = ES_COL.get(v) if isinstance(v, str) else None
                line.append(_p(v, color=col, bold=bool(col)))
                if isinstance(v, str) and v in ES_BG:
                    extra.append(("BACKGROUND", (ci, ri), (ci, ri), colors.HexColor(ES_BG[v])))
            data.append(line)
        el.append(_tbl(data, widths, extra=extra))

    # riepilogo
    el.append(PageBreak())
    el.append(Paragraph("Riepilogo ed esito", S_H2))
    data = [[_p(h, S_SMH) for h in ["Sezione", "Verifiche", "Eseguite", "OK / N.A.", "Accettabili", "NOK", "Completamento"]]]
    for s in main["def"]["secs"]:
        if s.get("hidden") or s.get("kind") == "anomalie":
            continue
        x = st["per"][s["id"]]
        data.append([_p(s["title"]), _p(x["ver"]), _p(x["done"]), _p(x["ok"]), _p(x["acc"]),
                     _p(x["nok"], color="#B42318" if x["nok"] else None, bold=bool(x["nok"])),
                     _p(f"{round(x['done'] / x['ver'] * 100)}%" if x["ver"] else "–")])
    T = st["T"]
    data.append([_p("Totale", bold=True), _p(T["ver"], bold=True), _p(T["done"], bold=True), _p(T["ok"], bold=True),
                 _p(T["acc"], bold=True), _p(T["nok"], bold=True),
                 _p(f"{round(T['done'] / T['ver'] * 100)}%" if T["ver"] else "–", bold=True)])
    el.append(_tbl(data, [W * 0.34] + [W * 0.11] * 6))
    an = st["an"]
    el.append(Spacer(1, 6))
    el.append(Paragraph(f"Anomalie: {an['tot']} totali, {an['open']} aperte, {an['blk']} bloccanti aperte.", S_TXT))
    el.append(Paragraph(f'Esito proposto: <font color="{ES_COL.get(st["prop"], "#000000")}"><b>{_x(st["prop"] or "—")}</b></font>', S_TXT))
    fin = esito.get("finale", "")
    el.append(Paragraph(f'Esito finale: <font color="{ES_COL.get(fin, "#000000")}"><b>{_x(fin or "—")}</b></font>', S_TXT))
    if esito.get("note"):
        el.append(Spacer(1, 4))
        el.append(Paragraph("<b>Considerazioni finali</b><br/>" + _x(esito["note"]).replace("\n", "<br/>"), S_TXT))

    firme = [("Responsabile FAT", "resp_fat"), ("Responsabile SAT", "resp_sat"), ("Collaudatore parte meccanica", "coll_mec"),
             ("Collaudatore parte elettrica", "coll_el"), ("Collaudatore software", "coll_sw"), ("Accettazione cliente", "ref_cliente")]
    cells = [Paragraph(f'<font color="#5A6B7D" size="7">{l}</font><br/><b>{_x(cop.get(k, ""))}</b><br/><br/><br/>'
                       f'<font color="#5A6B7D" size="7">Firma ______________________</font>', S_TXT) for l, k in firme]
    ft = _tbl([cells[:3], cells[3:]], [W / 3] * 3, header=False)
    el.append(KeepTogether([Paragraph("Accettazione tecnica", S_H2), ft,
                            Spacer(1, 4), Paragraph(f"Data: {dt.date.today().strftime('%d/%m/%Y')}", S_TXT)]))
    doc.build(el, onFirstPage=on_page, onLaterPages=on_page)
    return bio.getvalue()
