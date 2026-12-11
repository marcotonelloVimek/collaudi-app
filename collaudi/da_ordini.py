"""Scheda di collaudo compilata da sola con i dati dell'app Ordini (lista utenze e ordini della commessa).

Ordini, quando crea l'ordine dalla lista utenze, salva nel suo archivio i dati tecnici calcolati (tabella
dati_tecnici): PLC/HMI, driver con IP e motore, schede I/O con gli indirizzi, lista I/O, utenze. Qui li leggo
(in sola lettura) e li trasformo nelle righe delle sezioni della scheda: copertina, motori, drive, schede I/O,
I/O digitali, analogici, circuiti di sicurezza, telegrammi e una verifica del materiale arrivato.
Gli esiti restano vuoti: si compilano in campo.
"""
from __future__ import annotations

import json
import re

from . import calcoli as K
from .archivio import DBError, _Locale, _Turso


def cifre(s) -> str:
    """079626 e C079626 sono la stessa commessa."""
    return re.sub(r"\D", "", str(s or "")).lstrip("0")


class Ordini:
    """Archivio dell'app Ordini, letto in sola lettura (Turso, oppure file SQLite per le prove in locale)."""

    def __init__(self, url: str, token: str = ""):
        self.b = _Turso(url, token) if url.startswith(("libsql://", "https://", "http://", "wss://")) else _Locale(url)

    def _q(self, sql: str, p=()):
        return self.b.run([(sql, p)])[0]

    def elenco(self) -> list[dict]:
        """Liste utenze caricate in Ordini (una per ordine creato dalla lista), più recenti prima."""
        try:
            return self._q("SELECT d.ordine_id, d.commessa, d.impianto, d.macchine, d.lista, d.aggiornato_il, "
                           "o.stato FROM dati_tecnici d LEFT JOIN ordini o ON o.id = d.ordine_id "
                           "ORDER BY d.aggiornato_il DESC")
        except DBError as e:
            if "no such table" in str(e).lower():  # Ordini non ancora aggiornato
                return []
            raise

    def dati(self, ordine_id: int) -> dict:
        r = self._q("SELECT dati_json FROM dati_tecnici WHERE ordine_id=?", (int(ordine_id),))
        return json.loads(r[0]["dati_json"]) if r else {}

    def materiale(self, commessa: str) -> list[dict]:
        """Ordini della commessa (non annullati) con quanti pezzi sono arrivati."""
        try:
            righe = self._q("SELECT o.id, o.commessa, o.stato, r.quantita, COALESCE(r.qta_arrivata, 0) AS arrivati "
                            "FROM ordini o JOIN righe_ordine r ON r.ordine_id = o.id")
        except DBError:  # archivio di Ordini senza arrivi per riga
            righe = self._q("SELECT o.id, o.commessa, o.stato, r.quantita, 0 AS arrivati "
                            "FROM ordini o JOIN righe_ordine r ON r.ordine_id = o.id")
        out: dict[int, dict] = {}
        for r in righe:
            if cifre(r["commessa"]) != cifre(commessa) or r["stato"] == "Annullato":
                continue
            o = out.setdefault(int(r["id"]), {"id": int(r["id"]), "stato": r["stato"], "pezzi": 0, "arrivati": 0})
            q = int(r["quantita"] or 0)
            o["pezzi"] += q
            o["arrivati"] += min(int(r["arrivati"] or 0), q)
        return sorted(out.values(), key=lambda o: o["id"])


# ---------------------------------------------------------------- conversione nelle righe della scheda
def _fmt(v) -> str:
    if v in (None, ""):
        return ""
    return K.fmt_num(v) if isinstance(v, (int, float)) else str(v)


def _riga(sec: dict, ctx: dict, **valori) -> dict:
    """Riga della sezione scritta con le stesse regole dell'editor (solo le colonne che la sezione ha)."""
    r: dict = {}
    chiavi = {c["k"] for c in sec["cols"]}
    for k, v in valori.items():
        if k in chiavi and _fmt(v):
            K.set_cell(sec, r, k, _fmt(v), ctx, "model")
    return r


def _segnale(t: str, tipo: str) -> str:
    t = (t or "").lower()
    if tipo == "RTD" or "pt100" in t:
        return "PT100"
    for s in ("4-20mA", "0-20mA", "0-10V"):
        if s.lower() in t.replace(" ", ""):
            return s
    if "termocoppia" in t:
        return "Termocoppia"
    return ""


def costruisci(defn: dict, dati: dict, materiale: list[dict] | None = None) -> tuple[dict, dict, dict, dict]:
    """Da dati tecnici di Ordini a (copertina, parametri di rete, righe per sezione, righe per sezione contate).
    defn: struttura della scheda (modello o definizione del collaudo, con 'secs' e 'cop')."""
    secs = {s["id"]: s for s in defn["secs"]}
    cop = {}
    for k_out, part in (("plc", dati.get("plc") or {}), ("hmi", dati.get("hmi") or {})):
        cop.update({f"{k_out}_marca": part.get("marca", ""), f"{k_out}_modello": part.get("modello", ""),
                    f"{k_out}_codice": part.get("codice", "")})
    cop = {k: v for k, v in cop.items() if v}
    rete = {k: _fmt(v) for k, v in (dati.get("rete") or {}).items() if k in ("v_tri", "freq") and v}
    ctx = K.mk_ctx({"def": defn, "cop": cop, "rete": rete})
    ut = dati.get("utenze") or {}
    pos = {u.get("codice"): u.get("posizione", "") for v in ut.values() for u in v}
    rows: dict[str, list] = {}

    def add(sid: str, **valori):
        if sid in secs:
            r = _riga(secs[sid], ctx, **valori)
            if r:
                rows.setdefault(sid, []).append(r)

    # --- motori: comando diretto, su inverter, brushless
    for u in ut.get("comandi", []):
        add("motori", sigla=u.get("codice"), descr=u.get("descrizione"), prot="Salvamotore",
            codice=u.get("cod_motore"), vnom=_num(u.get("tensione")))
    for d in dati.get("driver", []):
        add("motori", sigla=d["sigla"], descr=d["descrizione"],
            prot="Azionamento" if d.get("tipo") == "brushless" else "Inverter",
            codice=d.get("motore"), vnom=d.get("tensione"))

    # --- drive e telegrammi
    for d in dati.get("driver", []):
        add("drive", sigla=d["sigla"], descr=d["descrizione"],
            modello=" · ".join(x for x in (d.get("codice"), d.get("modello")) if x),
            valim=d.get("tensione"), pinv=d.get("taglia_kw"), codmot=d.get("motore"), hz=d.get("frequenza"),
            pmot=d.get("potenza_kw"),
            note=" · ".join(x for x in (f"IP {d['ip']}" if d.get("ip") else "",
                                        f"Safety {d['safety']}" if d.get("safety") else "") if x))
        add("tel", drive=f"{d['sigla']} - {d['descrizione']}".strip(" -"),
            note=f"IP {d['ip']}" if d.get("ip") else "")

    # --- schede I/O
    for s in dati.get("schede", []):
        add("schede", stazione="CPU principale", sigla=s.get("sigla"), marca=s.get("marca"),
            tipologia=s.get("tipologia"), codice=s.get("codice"),
            range=f"{s['da']} – {s['a']}" if s.get("da") else "", g24="Si" if s.get("nuovo_gruppo") else "No",
            note=s.get("modello"))

    # --- lista I/O
    emergenze = {u.get("codice") for u in ut.get("emergenze", [])}
    for c in dati.get("io", []):
        descr = " · ".join(x for x in (c.get("tipologica"), c.get("note")) if x and x != "libero")
        if c["tipo"] in ("DI", "DQ"):
            add("io", indirizzo=c.get("indirizzo"), nome=c.get("nome"), descr=descr, zona=c.get("safety"))
        elif c["tipo"] in ("AI", "RTD"):
            add("ai", indirizzo=c.get("indirizzo"), nome=c.get("nome"), descr=descr,
                segnale=_segnale(c.get("tipologica"), c["tipo"]))
        elif c["tipo"] == "AQ":
            add("ao", indirizzo=c.get("indirizzo"), nome=c.get("nome"), descr=descr,
                segnale=_segnale(c.get("tipologica"), c["tipo"]))
        # circuiti di sicurezza: emergenze della lista utenze e segnali standard con zona safety
        if c["tipo"] == "DI" and (c.get("gruppo") in emergenze or c.get("safety")):
            add("sicin", indirizzo=c.get("indirizzo"), sigla=c.get("gruppo") if c.get("gruppo") in emergenze else "",
                descr=c.get("nome"), pos=pos.get(c.get("gruppo"), ""), zona=c.get("safety"))

    # --- materiale: una verifica per ordine della commessa (gli esiti restano da fare)
    for o in materiale or []:
        add("checklist", area="Elettrico", cat="Materiale",
            descr=f"Materiale dell'ordine #{o['id']} arrivato in sede e controllato",
            note=f"Da Ordini: arrivati {o['arrivati']} di {o['pezzi']} pezzi ({o['stato']})")

    conta = {sid: len(v) for sid, v in rows.items()}
    return cop, rete, rows, conta


def _num(v):
    r = re.search(r"(\d+(?:[.,]\d+)?)", str(v or ""))
    return float(r.group(1).replace(",", ".")) if r else None


def _chiave(sec: dict, r: dict) -> str:
    """Per riconoscere una riga già presente: indirizzo se la sezione lo ha, altrimenti la colonna chiave."""
    ks = [c["k"] for c in sec["cols"]]
    if "indirizzo" in ks and r.get("indirizzo"):
        return "ind:" + K.norm_t(r["indirizzo"])
    k = sec.get("key") or ks[0]
    return f"{k}:" + K.norm_t(r.get(k) or r.get("descr") or "")


def unisci(defn: dict, attuali: dict, nuove: dict) -> tuple[dict, int]:
    """Aggiunge alle sezioni solo le righe che non ci sono già (gli esiti inseriti non si toccano)."""
    out, n = {}, 0
    secs = {s["id"]: s for s in defn["secs"]}
    for sid, righe in nuove.items():
        if sid not in secs:
            continue
        presenti = {_chiave(secs[sid], r) for r in attuali.get(sid, [])}
        da_aggiungere = []
        for r in righe:
            k = _chiave(secs[sid], r)
            if k not in presenti:
                presenti.add(k)
                da_aggiungere.append(r)
        if da_aggiungere:
            out[sid] = da_aggiungere
            n += len(da_aggiungere)
    return out, n
