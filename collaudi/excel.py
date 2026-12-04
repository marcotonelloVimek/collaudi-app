"""Importazione del modulo Excel v003 ed esportazione in Excel."""
from __future__ import annotations

import copy
import datetime as dt
import io
import math

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from . import calcoli as K
from .modello import rid

NAVY = "052341"
FILL = {"OK": "E0F2E7", "Accettabile": "FBEED2", "NOK": "FBE3DF", "N.A.": "E1EAF3", "Da fare": "E9EDF1",
        "Aperta": "FBE3DF", "Chiusa": "E0F2E7"}
FONT_ES = {"OK": "1B7440", "Accettabile": "8D5B00", "NOK": "B42318"}
THIN = Side(style="thin", color="C8D1DB")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def _cell(v):
    if isinstance(v, (dt.datetime, dt.date)):
        return K.to_iso(v)
    return "" if v is None else v


# ====================================================================== import
def importa_v003(data: bytes, model: dict, base_rows: dict | None = None, ctx_base: dict | None = None):
    """Legge un Modulo Collaudo STD v003 compilato.
    Restituisce (copertina, rete, righe per sezione, numero righe lette, fogli riconosciuti)."""
    wb = load_workbook(io.BytesIO(data), data_only=True, read_only=False)
    names = wb.sheetnames
    cop, rete = {}, {}

    cs = next((n for n in names if "copertina" in n.lower()), None)
    if cs:
        ws = wb[cs]
        A = [[_cell(v) for v in row] for row in ws.iter_rows(values_only=True)]

        def find(pred):
            return [(ri, ci) for ri, row in enumerate(A) for ci, v in enumerate(row)
                    if isinstance(v, str) and pred(K.norm_t(v))]

        for g in model["cop"]:
            hx = K.norm_t(g.get("xl") or g["title"])
            hs = find(lambda t: t == hx or t.startswith(hx + " ("))
            if not hs:
                continue
            h0, h1 = hs[0]
            for fl in g["fields"]:
                lab = K.norm_t(fl["l"])
                best = None
                for ri in range(h0 + 1, min(h0 + 11, len(A))):
                    for ci in range(h1, min(h1 + 8, len(A[ri]))):
                        if K.norm_t(A[ri][ci]) == lab:
                            d = (ci - h1) * 100 + (ri - h0)
                            if best is None or d < best[2]:
                                best = (ri, ci, d)
                if best:
                    row = A[best[0]]
                    v = row[best[1] + 1] if best[1] + 1 < len(row) else ""
                    if v == "" and best[1] + 2 < len(row):
                        v = row[best[1] + 2]
                    s = K.to_iso(v) if fl["t"] == "date" else K.fmt_num(v) if isinstance(v, (int, float)) else str(v).strip()
                    if s:
                        cop[fl["k"]] = s
        rh = find(lambda t: t.startswith("parametri di rete"))
        if rh:
            P = {K.norm_t(l): k for k, l in K.RETE_PARAM}
            r0, c0 = rh[0]
            for ri in range(r0 + 1, min(r0 + 9, len(A))):
                if c0 < len(A[ri]):
                    k = P.get(K.norm_t(A[ri][c0]))
                    if k and c0 + 3 < len(A[ri]) and A[ri][c0 + 3] not in ("", None):
                        rete[k] = K.fmt_num(A[ri][c0 + 3])

    ctx = ctx_base or K.mk_ctx({"def": model, "cop": cop, "rete": rete})
    rows_out: dict[str, list] = {}
    n_read, found = 0, []
    for sec in model["secs"]:
        sn = next((n for n in names if sec.get("sheet") and K.norm_t(n) == K.norm_t(sec["sheet"])), None) or \
             next((n for n in names if sec.get("code") and n.startswith(sec["code"] + "_")), None)
        if not sn:
            continue
        A = [[_cell(v) for v in row] for row in wb[sn].iter_rows(values_only=True)]
        hi, mp = -1, None
        for i in range(min(12, len(A))):
            m = []
            for h in A[i]:
                c = next((c for c in sec["cols"] if K.norm_t(c["l"]) == K.norm_t(h)), None) if h != "" else None
                m.append(c["k"] if c else None)
            if sum(1 for x in m if x) >= 2:
                hi, mp = i, m
                break
        if hi < 0:
            continue
        found.append(sn)
        base = copy.deepcopy((base_rows or {}).get(sec["id"], sec.get("rows", [])))
        keyc = next((c for c in sec["cols"] if c["k"] == sec.get("key")), None)
        touched = set()
        for line in A[hi + 1:]:
            r = {}
            for ci, k in enumerate(mp):
                if not k or ci >= len(line):
                    continue
                c = next(x for x in sec["cols"] if x["k"] == k)
                if c["t"] in ("calc", "coll"):
                    continue
                v = line[ci]
                if v in ("", None):
                    continue
                r[k] = K.to_iso(v) if c["t"] == "date" else v
            if not r:
                continue
            n_read += 1
            kv = r.get(keyc["k"]) if keyc else None
            ex = None
            if kv is not None:
                ex = next((x for x in base if x["_id"] not in touched
                           and str(K.cell_val(sec, keyc, x, ctx)).strip() == str(kv).strip()), None)
            if ex:
                for k, v in r.items():
                    c = next(x for x in sec["cols"] if x["k"] == k)
                    cur = K.cell_val(sec, c, ex, ctx)
                    if str(cur) == str(v) or (K.isnum(cur) and K.num(cur) == K.num(v)):
                        continue
                    K.set_cell(sec, ex, k, v, ctx, "model")
                touched.add(ex["_id"])
            else:
                nr = {"_id": rid()}
                for k, v in r.items():
                    K.set_cell(sec, nr, k, v, ctx, "model")
                touched.add(nr["_id"])
                base.append(nr)
        rows_out[sec["id"]] = base
    return cop, rete, rows_out, n_read, found


# ====================================================================== export
def _intestazione(ws, titolo, head, ncol):
    ws["A1"] = titolo
    ws["A1"].font = Font(name="Arial", bold=True, size=14, color=NAVY)
    ws["A2"] = head
    ws["A2"].font = Font(name="Arial", size=10, color="5A6B7D")
    ws.row_dimensions[1].height = 22


def _header_row(ws, r, labels):
    for i, l in enumerate(labels, 1):
        c = ws.cell(r, i, l)
        c.font = Font(name="Arial", bold=True, color="FFFFFF", size=10)
        c.fill = PatternFill("solid", fgColor=NAVY)
        c.alignment = Alignment(vertical="center", wrap_text=True)
        c.border = BORDER
    ws.row_dimensions[r].height = 30


def _setup_print(ws, header_row):
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = f"1:{header_row}"
    ws.oddFooter.center.text = "Pagina &P di &N"


def _width(c):
    if c["t"] in ("esito", "esito2", "date", "coll"):
        return 14
    if c["t"] in ("num", "mis", "sino") or (c["t"] == "calc" and c.get("calc") in ("dir", "usato")):
        return 10
    if c["k"] in ("descr", "punto", "controllo", "note", "utenza", "sensore", "elemento", "azione", "nome"):
        return 38
    return 18


def esporta_collaudo(main: dict, rows: dict) -> bytes:
    st = K.all_stats(main, rows)
    ctx = st["ctx"]
    cop = main["cop"]
    head = f"Commessa: {cop.get('commessa','')}     Cliente: {cop.get('cliente','')}     " \
           f"Macchina: {cop.get('macchina','')}     Collaudo: {cop.get('tipo','')}"
    wb = Workbook()
    ws = wb.active
    ws.title = "00_Copertina"
    _intestazione(ws, "MODULO COLLAUDO", head, 2)
    r = 4
    for g in main["def"]["cop"]:
        ws.cell(r, 1, g["title"]).font = Font(name="Arial", bold=True, color=NAVY)
        r += 1
        for f in g["fields"]:
            v = cop.get(f["k"], "")
            ws.cell(r, 1, f["l"]).font = Font(name="Arial", color="5A6B7D")
            ws.cell(r, 2, K.fmt_data(v) if f["t"] == "date" else v).font = Font(name="Arial")
            r += 1
        r += 1
    rv = K.rete_vals(cop, main.get("rete"))
    ws.cell(r, 1, "Parametri di rete").font = Font(name="Arial", bold=True, color=NAVY)
    for k, l in K.RETE_PARAM:
        r += 1
        ws.cell(r, 1, l).font = Font(name="Arial", color="5A6B7D")
        ws.cell(r, 2, rv[k]).font = Font(name="Arial")
    ws.column_dimensions["A"].width = 38
    ws.column_dimensions["B"].width = 44
    _setup_print(ws, 2)

    used = {"00_Copertina"}
    for s in main["def"]["secs"]:
        if s.get("hidden"):
            continue
        name = (s.get("sheet") or f"{s.get('code','')}_{s['title']}")[:31]
        for ch in "\\/?*[]:":
            name = name.replace(ch, " ")
        base, i = name, 2
        while name in used:
            name = f"{base[:28]} {i}"
            i += 1
        used.add(name)
        w = wb.create_sheet(name)
        _intestazione(w, s["title"], head, len(s["cols"]))
        _header_row(w, 4, [c["l"] for c in s["cols"]])
        rr = 5
        for row in rows.get(s["id"], []):
            vals = [K.cell_val(s, c, row, ctx) for c in s["cols"]]
            if not any(str(v).strip() for v in vals):
                continue
            unused = s.get("usato") and K.usato_of(s, row, ctx) == "No"
            for ci, (c, v) in enumerate(zip(s["cols"], vals), 1):
                if c["t"] == "date":
                    v = dt.date.fromisoformat(v) if v and len(str(v)) == 10 and str(v)[4] == "-" else v
                x = w.cell(rr, ci, v if v != "" else None)
                col = "8A97A5" if unused else FONT_ES.get(v, "000000") if isinstance(v, str) else "000000"
                x.font = Font(name="Arial", size=10, color=col, bold=isinstance(v, str) and v in FONT_ES)
                x.border = BORDER
                x.alignment = Alignment(vertical="top", wrap_text=_width(c) > 20)
                if isinstance(v, dt.date):
                    x.number_format = "DD/MM/YYYY"
                if isinstance(v, str) and v in FILL and (c.get("check") or c["t"] in ("esito", "esito2") or c.get("calc") == "stato"):
                    x.fill = PatternFill("solid", fgColor=FILL[v])
            rr += 1
        for ci, c in enumerate(s["cols"], 1):
            w.column_dimensions[get_column_letter(ci)].width = _width(c)
        w.freeze_panes = "A5"
        w.auto_filter.ref = f"A4:{get_column_letter(len(s['cols']))}{max(rr - 1, 4)}"
        _setup_print(w, 4)

    e = wb.create_sheet("17_Esito")
    _intestazione(e, "Riepilogo ed esito del collaudo", head, 7)
    _header_row(e, 4, ["Sezione", "Verifiche", "Eseguite", "OK / N.A.", "Accettabili", "NOK", "Completamento"])
    rr = 5
    for s in main["def"]["secs"]:
        if s.get("hidden") or s.get("kind") == "anomalie":
            continue
        x = st["per"][s["id"]]
        vals = [s["title"], x["ver"], x["done"], x["ok"], x["acc"], x["nok"], (x["done"] / x["ver"]) if x["ver"] else None]
        for ci, v in enumerate(vals, 1):
            c = e.cell(rr, ci, v)
            c.font = Font(name="Arial", color="B42318" if ci == 6 and v else "000000", bold=ci == 6 and bool(v))
            c.border = BORDER
        e.cell(rr, 7).number_format = "0%"
        rr += 1
    T = st["T"]
    for ci, v in enumerate(["TOTALE", T["ver"], T["done"], T["ok"], T["acc"], T["nok"],
                            (T["done"] / T["ver"]) if T["ver"] else None], 1):
        c = e.cell(rr, ci, v)
        c.font = Font(name="Arial", bold=True)
        c.border = BORDER
    e.cell(rr, 7).number_format = "0%"
    rr += 2
    an = st["an"]
    esito = main.get("esito") or {}
    for l, v in [("Anomalie totali", an["tot"]), ("Anomalie aperte", an["open"]), ("Bloccanti aperte", an["blk"]),
                 ("", ""), ("Esito proposto", st["prop"]), ("Esito finale", esito.get("finale", "")),
                 ("Considerazioni finali", esito.get("note", ""))]:
        e.cell(rr, 1, l).font = Font(name="Arial", bold=bool(l))
        e.cell(rr, 2, v).font = Font(name="Arial")
        rr += 1
    rr += 1
    e.cell(rr, 1, "Accettazione tecnica").font = Font(name="Arial", bold=True, color=NAVY)
    rr += 1
    for l, k in [("Responsabile FAT", "resp_fat"), ("Responsabile SAT", "resp_sat"),
                 ("Collaudatore parte meccanica", "coll_mec"), ("Collaudatore parte elettrica", "coll_el"),
                 ("Collaudatore software", "coll_sw"), ("Accettazione cliente", "ref_cliente")]:
        e.cell(rr, 1, l).font = Font(name="Arial")
        e.cell(rr, 2, cop.get(k, "")).font = Font(name="Arial")
        e.cell(rr, 3, "Firma: ____________________").font = Font(name="Arial", color="5A6B7D")
        rr += 1
    for col, wdt in zip("ABCDEFG", [36, 30, 28, 12, 12, 10, 14]):
        e.column_dimensions[col].width = wdt
    _setup_print(e, 2)

    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def esporta_elenco(righe: list[dict]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Commesse"
    _intestazione(ws, "Resoconto collaudi", f"Estratto il {dt.date.today().strftime('%d/%m/%Y')}", 12)
    cols = ["Commessa", "Cliente", "Macchina", "Tipo", "Luogo", "Stato", "Completamento", "Verifiche",
            "NOK", "Anomalie aperte", "Esito", "Inizio", "Fine", "Ultima modifica"]
    _header_row(ws, 4, cols)
    for i, d in enumerate(righe, 5):
        s = d.get("stats") or {}
        vals = [d.get("commessa"), d.get("cliente"), d.get("macchina"), d.get("tipo"), d.get("luogo"), d.get("stato"),
                (s.get("done", 0) / s["ver"]) if s.get("ver") else None, s.get("ver", 0), s.get("nok", 0),
                s.get("open", 0), d.get("finale") or d.get("prop") or "", K.fmt_data(d.get("data_inizio")),
                K.fmt_data(d.get("data_fine")),
                dt.datetime.fromtimestamp(d["updated_at"]) if d.get("updated_at") else None]
        for ci, v in enumerate(vals, 1):
            c = ws.cell(i, ci, v)
            c.font = Font(name="Arial")
            c.border = BORDER
        ws.cell(i, 7).number_format = "0%"
        ws.cell(i, 14).number_format = "DD/MM/YYYY HH:MM"
    for ci, wdt in enumerate([12, 22, 22, 10, 18, 13, 14, 10, 8, 14, 26, 12, 12, 18], 1):
        ws.column_dimensions[get_column_letter(ci)].width = wdt
    ws.freeze_panes = "A5"
    ws.auto_filter.ref = f"A4:N{max(4, 4 + len(righe))}"
    _setup_print(ws, 4)
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()
