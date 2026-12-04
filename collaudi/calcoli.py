"""Calcoli automatici: limiti, esiti, collaudatore, riepilogo ed esito proposto."""
from __future__ import annotations

import datetime as dt
import math
import re
import threading

from .modello import DONE, ESITO, ESITO2

REFV = {"V_TRI": "v_tri", "V_AUX": "v_aux", "FREQ": "freq", "V_LN": "v_ln"}
LIMK = ["minok", "maxok", "minacc", "maxacc"]
REF_KEYS = {"nom", "minok", "maxok", "minacc", "maxacc"}
RETE_PARAM = [("v_tri", "Tensione trifase (V)"), ("v_aux", "Tensione ausiliaria L-N (V)"),
              ("freq", "Frequenza (Hz)"), ("dv_ok", "ΔV fusibili - OK fino a (mV)"),
              ("dv_att", "ΔV fusibili - Attenzione fino a (mV)")]


# ---------------------------------------------------------------- utente collegato
_LOCALE = threading.local()


def imposta_utente(nome: str) -> None:
    """Nome di chi sta compilando (utente di Timbra): diventa il collaudatore delle righe
    in cui inserisce un esito, quando in copertina il collaudatore di quell'area è vuoto."""
    _LOCALE.nome = (nome or "").strip()


def utente_corrente() -> str:
    return getattr(_LOCALE, "nome", "")


# ---------------------------------------------------------------- utilità
def num(v):
    """Numero da testo con virgola o punto; NaN se non è un numero."""
    if v is None or v == "":
        return math.nan
    if isinstance(v, bool):
        return math.nan
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(" ", "").replace(",", ".")
    if re.fullmatch(r"[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?", s, re.I):
        return float(s)
    return math.nan


def isnum(v) -> bool:
    return not math.isnan(num(v))


def r2(x: float) -> float:
    return math.floor(x * 100 + 0.5 + 1e-9) / 100


def fmt_num(v) -> str:
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, (int, float)):
        if isinstance(v, float) and math.isnan(v):
            return ""
        if float(v).is_integer():
            return str(int(v))
        return f"{v:.4f}".rstrip("0").rstrip(".").replace(".", ",")
    return "" if v is None else str(v)


def fmt_data(s) -> str:
    if not s:
        return ""
    if isinstance(s, (dt.date, dt.datetime)):
        return s.strftime("%d/%m/%Y")
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", str(s))
    return f"{m[3]}/{m[2]}/{m[1]}" if m else str(s)


def to_iso(v) -> str:
    if v is None or v == "":
        return ""
    if isinstance(v, dt.datetime):
        return v.date().isoformat()
    if isinstance(v, dt.date):
        return v.isoformat()
    s = str(v).strip()
    m = re.match(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})$", s)
    if m:
        y = m[3] if len(m[3]) == 4 else "20" + m[3]
        return f"{y}-{int(m[2]):02d}-{int(m[1]):02d}"
    if re.match(r"^\d{4}-\d{2}-\d{2}", s):
        return s[:10]
    return s


def oggi() -> str:
    return dt.date.today().isoformat()


def norm_t(s) -> str:
    return re.sub(r"\s+", " ", str(s if s is not None else "").strip().lower())


def norm_esito(v) -> str:
    t = str(v).strip().upper().replace(" ", "")
    return {"OK": "OK", "NOK": "NOK", "KO": "NOK", "NA": "N.A.", "N.A.": "N.A.", "N/A": "N.A.",
            "ACC": "Accettabile", "ACCETTABILE": "Accettabile", "DAFARE": "Da fare"}.get(t, str(v).strip())


# ---------------------------------------------------------------- contesto
def rete_vals(cop: dict, rete: dict) -> dict:
    ul = (cop or {}).get("norma") == "UL"
    prop = {"v_tri": 480 if ul else 400, "v_aux": 277 if ul else 230, "freq": 60 if ul else 50,
            "dv_ok": 50, "dv_att": 150}
    out = {"prop": prop}
    for k, v in prop.items():
        n = num((rete or {}).get(k))
        out[k] = v if math.isnan(n) else n
    out["v_ln"] = round(out["v_tri"] / math.sqrt(3) * 10) / 10
    return out


def mk_ctx(main: dict) -> dict:
    d = main["def"]
    return {
        "cop": main.get("cop") or {},
        "rete": rete_vals(main.get("cop"), main.get("rete")),
        "sec_titles": [s["title"] for s in d["secs"] if not s.get("hidden") and s.get("kind") != "anomalie"] + ["Altro"],
        "catalog": d.get("catalog") or {},
    }


def ctx_vuoto(defn: dict) -> dict:
    return mk_ctx({"def": defn, "cop": {}, "rete": {}})


# ---------------------------------------------------------------- celle
def lim_val(row: dict, k: str, ctx: dict):
    if k == "nom":
        if row.get("_ref") in REFV:
            return ctx["rete"][REFV[row["_ref"]]]
        return row.get("nom", "")
    if k in LIMK and row.get("_pct"):
        n = num(lim_val(row, "nom", ctx))
        if math.isnan(n):
            return ""
        i = LIMK.index(k)
        p = row["_pct"][i]
        return r2(n * (1 + (p if i % 2 else -p) / 100))
    return row.get(k, "")


def is_derived(row: dict, k: str) -> bool:
    return (k == "nom" and row.get("_ref") in REFV) or (k in LIMK and bool(row.get("_pct")))


def coll_name(role: str, row: dict, ctx: dict) -> str:
    if role == "area":
        a = row.get("area")
        role = "mec" if a == "Meccanico" else "sw" if a == "Software" else "el"
    return ctx["cop"].get("coll_" + role, "") or ""


def _col(sec, k):
    for c in sec["cols"]:
        if c["k"] == k:
            return c
    return None


def calc_val(sec: dict, c: dict, row: dict, ctx: dict):
    kind = c.get("calc")
    if kind == "elettrico":
        m = row.get("mis", "")
        if m == "" or m is None:
            return ""
        n = num(m)
        if math.isnan(n):
            return norm_esito(m)
        a, b, cc, d = (num(lim_val(row, k, ctx)) for k in LIMK)
        if (math.isnan(a) or n >= a) and (math.isnan(b) or n <= b):
            return "OK"
        if (math.isnan(cc) or n >= cc) and (math.isnan(d) or n <= d):
            return "Accettabile"
        return "NOK"
    if kind == "fusibili":
        dv, se = row.get("dv", ""), row.get("serr", "")
        if dv in ("", None) and se in ("", None):
            return ""
        a, b = num(row.get("in_nom")), num(row.get("in_sch"))
        if (not math.isnan(a) and not math.isnan(b) and a != b) or se == "NOK":
            return "NOK"
        if dv in ("", None):
            return "Da fare"
        n = num(dv)
        if math.isnan(n):
            return norm_esito(dv)
        return "OK" if n <= ctx["rete"]["dv_ok"] else "Accettabile" if n <= ctx["rete"]["dv_att"] else "NOK"
    if kind == "motori":
        i = num(row.get("inom"))
        xs = [x for x in (num(row.get(k)) for k in ("il1", "il2", "il3")) if not math.isnan(x)]
        if math.isnan(i) or not xs:
            return ""
        mx = max(xs)
        return "OK" if mx <= i else "Accettabile" if mx <= i * 1.1 else "NOK"
    if kind == "dir":
        if row.get(c["k"]):
            return row[c["k"]]
        a = str(row.get("indirizzo") or "").replace("%", "").strip().upper()
        if not a:
            return ""
        return "IN" if a[0] in ("I", "E") else "OUT"
    if kind == "usato":
        if row.get(c["k"]):
            return row[c["k"]]
        n = str(row.get("nome") or "").strip()
        if not n:
            return ""
        return "No" if re.match(r"^(free_|spare)", n, re.I) else "Si"
    if kind == "stato":
        if not str(row.get("descr") or "").strip():
            return ""
        return "Chiusa" if row.get("data_ch") else "Aperta"
    return ""


def auto_val(sec: dict, c: dict, row: dict, ctx: dict):
    """Valore automatico di una colonna 'auto' (collaudatore, dir, usato) ignorando l'eventuale forzatura."""
    r = dict(row)
    r.pop(c["k"], None)
    if c["t"] == "coll":
        on = c.get("on") or [x["k"] for x in sec["cols"] if x.get("check") or x["t"] in ("esito", "esito2")]
        for k in on:
            col = _col(sec, k)
            v = cell_val(sec, col, r, ctx) if col else r.get(k)
            if v and v != "Da fare":
                return coll_name(c.get("role") or "el", r, ctx)
        return ""
    return calc_val(sec, c, r, ctx)


def is_auto_col(c: dict) -> bool:
    return c["t"] == "coll" or (c["t"] == "calc" and c.get("calc") in ("dir", "usato"))


def cell_val(sec: dict, c: dict, row: dict, ctx: dict):
    if c["t"] == "calc":
        return calc_val(sec, c, row, ctx)
    if c["t"] == "coll":
        return row.get(c["k"]) or auto_val(sec, c, row, ctx)
    if c["k"] in REF_KEYS and (row.get("_ref") or row.get("_pct")):
        return lim_val(row, c["k"], ctx)
    return row.get(c["k"], "")


def opzioni(c: dict, ctx: dict) -> list:
    if c["t"] == "esito":
        return list(ESITO)
    if c["t"] == "esito2":
        return list(ESITO2)
    if c["t"] == "sino":
        return ["Si", "No"]
    if c["t"] == "calc" and c.get("calc") == "usato":
        return ["Si", "No"]
    if c["t"] == "calc" and c.get("calc") == "dir":
        return ["IN", "OUT"]
    o = c.get("opts")
    if o == "@sezioni":
        return list(ctx["sec_titles"])
    if isinstance(o, list):
        return list(o)
    if isinstance(o, str):
        return [x.strip() for x in re.split(r"[;,]", o) if x.strip()]
    return []


def set_cell(sec: dict, row: dict, k: str, val, ctx: dict, mode: str = "c") -> None:
    """Scrive un valore in una riga applicando le stesse regole del modulo Excel."""
    c = _col(sec, k)
    if c is None:
        return
    if isinstance(val, str):
        val = val.strip()
    if val is None:
        val = ""
    if isinstance(val, float) and math.isnan(val):
        val = ""
    # un limite calcolato modificato a mano diventa un valore fisso
    if k in REF_KEYS and (row.get("_ref") or row.get("_pct")):
        if k == "nom" and row.get("_ref"):
            row.pop("_ref", None)
        elif k in LIMK and row.get("_pct"):
            for x in LIMK:
                row[x] = lim_val(row, x, ctx)
            if row.get("_ref"):
                row["nom"] = lim_val(row, "nom", ctx)
                row.pop("_ref", None)
            row.pop("_pct", None)
    if is_auto_col(c):
        if val == "" or str(val) == str(auto_val(sec, c, row, ctx)):
            row.pop(k, None)
        else:
            row[k] = val
        return
    if c["t"] in ("num", "mis"):
        if val == "":
            row.pop(k, None)
        else:
            n = num(val)
            row[k] = (int(n) if n.is_integer() else n) if not math.isnan(n) else val
    elif c["t"] == "date":
        v = to_iso(val)
        if v:
            row[k] = v
        else:
            row.pop(k, None)
    else:
        if val == "":
            row.pop(k, None)
        else:
            row[k] = val
    if mode != "model":
        if (c.get("check") or c["t"] in ("esito", "esito2", "mis")) and val and val != "Da fare":
            dc = next((x for x in sec["cols"] if x["t"] == "date" and x["k"] in ("data", "data_ap")), None)
            if dc and not row.get(dc["k"]):
                row[dc["k"]] = oggi()
            chi = utente_corrente()
            if chi:
                for cc in sec["cols"]:
                    if cc["t"] != "coll" or row.get(cc["k"]):
                        continue
                    on = cc.get("on") or [x["k"] for x in sec["cols"] if x.get("check") or x["t"] in ("esito", "esito2")]
                    legata = k in on or (c["t"] == "mis" and any((_col(sec, o) or {}).get("t") == "calc" for o in on))
                    if legata and not coll_name(cc.get("role") or "el", row, ctx):
                        row[cc["k"]] = chi


# ---------------------------------------------------------------- statistiche
def usato_of(sec, row, ctx) -> str:
    if not sec.get("usato"):
        return "Si"
    c = _col(sec, sec["usato"])
    return cell_val(sec, c, row, ctx) if c else "Si"


def counted(sec, row, ctx) -> bool:
    kc = _col(sec, sec.get("key")) or (sec["cols"][0] if sec["cols"] else None)
    kv = str(cell_val(sec, kc, row, ctx)).strip() if kc else ""
    return bool(kv) and usato_of(sec, row, ctx) != "No"


def row_status(sec, row, ctx) -> str:
    vs = [cell_val(sec, c, row, ctx) for c in sec["cols"] if c.get("check")]
    if "NOK" in vs:
        return "nok"
    if vs and all(v in ("OK", "N.A.") for v in vs):
        return "ok"
    if "Accettabile" in vs and all(v in DONE for v in vs):
        return "acc"
    if any(v in DONE for v in vs):
        return "parz"
    return ""


def sec_stats(sec, rows, ctx) -> dict:
    st = {"ver": 0, "done": 0, "ok": 0, "acc": 0, "nok": 0, "rows": 0}
    if sec.get("kind") == "anomalie":
        return st
    checks = [c for c in sec["cols"] if c.get("check")]
    for r in rows:
        if not counted(sec, r, ctx):
            continue
        st["rows"] += 1
        for c in checks:
            st["ver"] += 1
            v = cell_val(sec, c, r, ctx)
            if v in DONE:
                st["done"] += 1
                if v in ("OK", "N.A."):
                    st["ok"] += 1
                elif v == "Accettabile":
                    st["acc"] += 1
                else:
                    st["nok"] += 1
    return st


def anom_sec(defn):
    return next((s for s in defn["secs"] if s.get("kind") == "anomalie"), None)


def anom_stats(main, rows_by_sec, ctx) -> dict:
    out = {"tot": 0, "open": 0, "blk": 0}
    s = anom_sec(main["def"])
    if not s:
        return out
    for r in rows_by_sec.get(s["id"], []):
        if not str(r.get("descr") or "").strip():
            continue
        out["tot"] += 1
        if not r.get("data_ch"):
            out["open"] += 1
            if r.get("gravita") == "Bloccante":
                out["blk"] += 1
    return out


def all_stats(main, rows_by_sec) -> dict:
    ctx = mk_ctx(main)
    per, T = {}, {"ver": 0, "done": 0, "ok": 0, "acc": 0, "nok": 0}
    for s in main["def"]["secs"]:
        if s.get("hidden") or s.get("kind") == "anomalie":
            continue
        st = sec_stats(s, rows_by_sec.get(s["id"], []), ctx)
        per[s["id"]] = st
        for k in T:
            T[k] += st[k]
    an = anom_stats(main, rows_by_sec, ctx)
    prop = ""
    if T["ver"] > 0 or an["tot"] > 0:
        if an["blk"] > 0:
            prop = "COLLAUDO NEGATIVO"
        elif T["nok"] > 0 or an["open"] > 0 or T["done"] < T["ver"]:
            prop = "COLLAUDO CON RISERVE"
        else:
            prop = "COLLAUDO POSITIVO"
    return {"per": per, "T": T, "an": an, "prop": prop, "ctx": ctx}


def stato_collaudo(T: dict, finale: str) -> str:
    if finale:
        return "Chiuso"
    if T["done"] == 0:
        return "Da iniziare"
    if T["done"] < T["ver"]:
        return "In corso"
    return "Da chiudere"
