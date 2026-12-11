"""Collaudi impianti – app Streamlit per creare, compilare e archiviare le schede di collaudo (FAT/SAT).

Avvio:  streamlit run app.py
Database: variabile d'ambiente COLLAUDI_DB oppure ./dati/collaudi.db
"""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import math
import os
from pathlib import Path

import pandas as pd
import streamlit as st

from collaudi import calcoli as K
from collaudi import da_ordini as O
from collaudi import excel as X
from collaudi import modello as M
from collaudi import report as R
from collaudi import accesso as A
from collaudi import stile as S
from collaudi.archivio import Archivio, DBError

st.set_page_config(page_title="Collaudi - Vimek", page_icon="📋", layout="wide", initial_sidebar_state="expanded")

NAVY = S.VIMEK_NAVY
S.inject_stile()

ICON = {"ok": "🟢", "acc": "🟠", "nok": "🔴", "parz": "🔵", "": "⚪", "unused": "▫️"}
STATI = ["Da iniziare", "In corso", "Da chiudere", "Chiuso"]


# =================================================================== infrastruttura
def _secret(sezione: str, chiave: str, env: str) -> str:
    """Legge un valore da .streamlit/secrets.toml (o dai Secrets di Streamlit Cloud), poi dalle variabili d'ambiente."""
    try:
        v = st.secrets[sezione][chiave]
        if v:
            return str(v)
    except Exception:  # noqa: BLE001 - nessun file secrets o chiave mancante
        pass
    return os.environ.get(env, "")


@st.cache_resource(show_spinner="Collegamento all'archivio…")
def get_db(url: str, token: str, path: str) -> Archivio:
    a = Archivio(path=path, turso_url=url or None, turso_token=token or None)
    try:
        a.completa_riepiloghi()  # statistiche per sezione, lette da Timbra
    except DBError:
        pass
    return a


@st.cache_resource(show_spinner=False)
def get_timbra(url: str, token: str):
    return A.Timbra(url, token) if url and token else None


@st.cache_data(ttl=300, show_spinner=False)
def commesse_timbra(url: str, token: str) -> list[dict]:
    t = get_timbra(url, token)
    return t.commesse() if t else []


TIMBRA_DB = (_secret("timbra", "url", "TIMBRA_DATABASE_URL"), _secret("timbra", "token", "TIMBRA_AUTH_TOKEN"))
TIMBRA_APP = _secret("timbra", "app_url", "TIMBRA_APP_URL")
# archivio dell'app Ordini (sola lettura): dati della lista utenze e degli ordini per compilare la scheda
ORDINI_DB = (_secret("ordini", "url", "ORDINI_DATABASE_URL"), _secret("ordini", "token", "ORDINI_AUTH_TOKEN"))


@st.cache_resource(show_spinner=False)
def get_ordini(url: str, token: str):
    return O.Ordini(url, token) if url else None


@st.cache_data(ttl=60, show_spinner=False)
def liste_ordini(url: str, token: str) -> list[dict]:
    o = get_ordini(url, token)
    return o.elenco() if o else []
CHIAVE = _secret("collegamento", "chiave", "COLLEGAMENTO_CHIAVE")
AREE_SCRITTURA = [a.strip() for a in _secret("permessi", "aree_scrittura", "COLLAUDI_AREE_SCRITTURA").split(",")
                  if a.strip()] or A.AREE_SCRITTURA_DEFAULT


def _form_login(titolo_campo_utente: bool):
    _, col_login, _ = st.columns([1, 1.1, 1])
    with col_login:
        S.logo_header(centrato=True)
        with st.container(border=True):
            st.subheader("🔐 Accedi a Collaudi")
            if st.session_state.pop("_sso_ko", False):
                st.warning("Il collegamento da Timbra è scaduto o non valido: accedi con le tue credenziali.")
            with st.form("login", border=False):
                u = st.text_input("Nome utente", placeholder="lo stesso di Timbra") if titolo_campo_utente else ""
                p = st.text_input("Password", type="password")
                ok = st.form_submit_button("Accedi", use_container_width=True)
            if titolo_campo_utente:
                st.caption("Usa le stesse credenziali di Timbra.")
    return ok, u, p


def controllo_accesso():
    """Login con gli utenti di Timbra (o accesso diretto da Timbra con collegamento firmato).
    Senza database di Timbra configurato: password unica facoltativa, come prima."""
    import hmac
    sst = st.session_state
    try:
        timbra = get_timbra(*TIMBRA_DB)
        tok = st.query_params.get("sso")
        if tok:
            del st.query_params["sso"]
            un = A.verifica_accesso(CHIAVE, tok) if (timbra and CHIAVE) else None
            u = timbra.utente(un) if un else None
            if u:
                sst["utente"] = A.utente_pubblico(u)
            elif not sst.get("utente"):
                sst["_sso_ko"] = True
        if sst.get("utente"):
            return
        if timbra:
            ok, un, pw = _form_login(True)
            if ok:
                u = timbra.login(un, pw)
                if u:
                    sst["utente"] = A.utente_pubblico(u)
                    st.rerun()
                st.error("Nome utente o password errati.")
            st.stop()
    except DBError as e:
        st.error(f"Non riesco a leggere gli utenti di Timbra. {e}")
        st.stop()
    pw_unica = _secret("accesso", "password", "COLLAUDI_PASSWORD")
    if not pw_unica:
        sst["utente"] = {"username": "", "name": "", "role": "admin", "area": ""}
        return
    ok, _, x = _form_login(False)
    if ok:
        if hmac.compare_digest(x.encode(), pw_unica.encode()):
            sst["utente"] = {"username": "", "name": "", "role": "admin", "area": ""}
            st.rerun()
        st.error("Password non corretta.")
    st.stop()


def esci():
    for k in ("utente", "_auth_ok"):
        st.session_state.pop(k, None)


def link_timbra() -> str:
    return TIMBRA_APP.rstrip("/") if TIMBRA_APP else ""


def testata_menu():
    """Parte alta del menu laterale, come in Timbra: logo, utente, Esci, ritorno a Timbra."""
    S.logo_header(container=st.sidebar)
    st.sidebar.markdown("---")
    u = st.session_state.get("utente") or {}
    if u.get("name"):
        ruolo = {"admin": "Amministratore", "responsabile": "Responsabile"}.get(u.get("role"), "Operatore")
        area = f" · {u['area']}" if u.get("area") and u["area"] != "All" else ""
        st.sidebar.markdown(f"**{u['name']}**  \n{ruolo}{area}" + ("  \n👁️ Sola lettura" if RO else ""))
    else:
        st.sidebar.markdown("**Collaudi impianti**  \n" + ("Archivio su Turso" if db.kind == "turso" else "Archivio locale"))
    if u.get("username") or _secret("accesso", "password", "COLLAUDI_PASSWORD"):
        st.sidebar.button("Esci", on_click=esci, key="esci_sb")
    if link_timbra():
        st.sidebar.link_button("↩ Torna a Timbra", link_timbra(), use_container_width=True)


def intestazione():
    """Riga in cima alla pagina come in Timbra: saluto a sinistra, Esci a destra."""
    u = st.session_state.get("utente") or {}
    col_saluto, col_esci = st.columns([5, 1])
    col_saluto.markdown(f"#### Ciao, {u['name']}!" if u.get("name") else "#### Collaudi impianti")
    if u.get("username") or _secret("accesso", "password", "COLLAUDI_PASSWORD"):
        col_esci.button("Esci", on_click=esci, key="logout_principale", use_container_width=True)


def percorso(sezione: str, pagina: str = ""):
    """Percorso 'Sezione › Pagina' sopra il titolo, come in Timbra (utile da telefono)."""
    st.caption(f"📍 {sezione}" + (f"  ›  {pagina}" if pagina else ""))


class _SolaLettura:
    """Archivio in sola lettura per chi non può modificare: ogni scrittura viene rifiutata."""
    _SCRITTURE = {"crea", "salva_main", "salva_righe", "sostituisci_sezione", "elimina", "salva_modello",
                  "elimina_modello", "ripristina"}

    def __init__(self, a):
        self._a = a

    def __getattr__(self, k):
        if k in self._SCRITTURE:
            def rifiuta(*_a, **_k):
                raise DBError("Hai accesso in sola lettura: le modifiche ai collaudi sono riservate alle aree "
                              + ", ".join(AREE_SCRITTURA) + ".")
            return rifiuta
        return getattr(self._a, k)


controllo_accesso()
UTENTE = st.session_state["utente"]
RO = not A.puo_scrivere(UTENTE, AREE_SCRITTURA)
K.imposta_utente(UTENTE.get("name", ""))
try:
    db = get_db(_secret("turso", "url", "TURSO_DATABASE_URL"), _secret("turso", "token", "TURSO_AUTH_TOKEN"),
                os.environ.get("COLLAUDI_DB") or str(Path(__file__).with_name("dati") / "collaudi.db"))
except DBError as e:
    st.error(f"Non riesco ad aprire l'archivio. {e}")
    st.stop()
if RO:
    db = _SolaLettura(db)
ss = st.session_state
for k, v in {"edver": {}, "applied": {}, "idx": {}, "last_ek": {}, "myhash": {}, "flash": []}.items():
    ss.setdefault(k, v)


def flash(msg: str, kind: str = "success"):
    ss.flash.append((kind, msg))


def show_flash():
    for kind, msg in ss.flash:
        getattr(st, kind)(msg)
    ss.flash = []


def nav(**params):
    st.query_params.from_dict({k: v for k, v in params.items() if v})
    st.rerun()


def all_models() -> list[dict]:
    return [M.modello_standard()] + db.modelli()


def verdict_cls(v: str) -> str:
    return {"COLLAUDO POSITIVO": "b-pos", "COLLAUDO NEGATIVO": "b-neg", "COLLAUDO CON RISERVE": "b-ris"}.get(v, "b-nd")


def esc(s) -> str:
    return (str(s if s is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def pct(a, b):
    return round(a / b * 100) if b else None


def file_base(cop: dict) -> str:
    import re
    return re.sub(r"[^\w\-]+", "_", "_".join(x for x in ["Collaudo", cop.get("commessa"), cop.get("cliente"),
                                                           cop.get("tipo")] if x))


def rows_hash(rows: list) -> str:
    return hashlib.md5(json.dumps(rows, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def clear_results(defn: dict, rows: dict) -> dict:
    out = {}
    for s in defn["secs"]:
        if s.get("kind") == "anomalie":
            out[s["id"]] = []
            continue
        fk = [c["k"] for c in s["cols"] if c.get("f") or c.get("check")]
        out[s["id"]] = []
        for r in rows.get(s["id"], []):
            x = copy.deepcopy(r)
            for k in fk:
                x.pop(k, None)
            out[s["id"]].append(x)
    return out


# =================================================================== pagina: commesse
def page_commesse():
    st.subheader("📊 Commesse")
    st.markdown('<div class="hint">Resoconto di tutti i collaudi. Seleziona una commessa per aprirla e compilarla.</div>',
                unsafe_allow_html=True)
    if ORDINI_DB[0] and not RO:
        b1, b2 = st.columns([4, 1.4])
        b1.caption("Le schede si creano e si compilano da sole con le liste utenze caricate in Ordini "
                   "(controllo automatico ogni minuto).")
        if b2.button("🔄 Controlla subito Ordini", use_container_width=True, key="sync_ora"):
            getattr(liste_ordini, "clear", lambda: None)()  # rilegge subito le liste di Ordini
            sincronizza_ordini(forza=True)
            if not ss.flash:
                flash("Nessuna novità in Ordini: le schede sono già allineate.", "info")
            st.rerun()
    show_flash()
    L = db.elenco()
    qc = st.query_params.get("commessa") or ""
    if qc:
        L = [d for d in L if K.norm_t(d["commessa"]) == K.norm_t(qc)
             or (O.cifre(qc) and O.cifre(d["commessa"]) == O.cifre(qc))]  # 079626 = C079626
        b = st.columns([4, 1.6, 1.4])
        b[0].info(f"Schede di collaudo della commessa **{qc}**: {len(L)}")
        if not RO and b[1].button("➕ Nuova scheda per questa commessa", use_container_width=True):
            nav(p="nuovo", commessa=qc)
        if b[2].button("Tutte le commesse", use_container_width=True):
            nav()
    if not L:
        if not qc:
            st.info("Non ci sono ancora collaudi." + ("" if RO else
                    " Crea il primo dal modello standard o importa una scheda Excel già compilata."))
            if not RO and st.button("Nuovo collaudo", type="primary"):
                nav(p="nuovo")
        return

    tot = len(L)
    chiusi = sum(1 for d in L if d["stato"] == "Chiuso")
    con_nok = sum(1 for d in L if (d["stats"] or {}).get("nok"))
    aperte = sum((d["stats"] or {}).get("open", 0) for d in L)
    m = st.columns(5)
    m[0].metric("Collaudi", tot)
    m[1].metric("Aperti", tot - chiusi)
    m[2].metric("Chiusi", chiusi)
    m[3].metric("Con NOK", con_nok)
    m[4].metric("Anomalie aperte", aperte)

    anni = sorted({str(d.get("data_inizio") or "")[:4] or dt.datetime.fromtimestamp(d["created_at"]).strftime("%Y")
                   for d in L}, reverse=True)
    f = st.columns([3, 2, 2, 1.3])
    q = f[0].text_input("Cerca", placeholder="Commessa, cliente, macchina, luogo", label_visibility="collapsed")
    fst = f[1].multiselect("Stato", STATI, placeholder="Tutti gli stati", label_visibility="collapsed")
    ftp = f[2].multiselect("Tipo", M.LISTE["tipo"], placeholder="FAT e SAT", label_visibility="collapsed")
    fan = f[3].selectbox("Anno", ["Tutti gli anni"] + anni, label_visibility="collapsed")

    def keep(d):
        if q and K.norm_t(q) not in K.norm_t(" ".join(str(d.get(k) or "") for k in
                                                      ("commessa", "cliente", "macchina", "luogo", "tipo"))):
            return False
        if fst and d["stato"] not in fst:
            return False
        if ftp and d["tipo"] not in ftp:
            return False
        if fan != "Tutti gli anni":
            y = str(d.get("data_inizio") or "")[:4] or dt.datetime.fromtimestamp(d["created_at"]).strftime("%Y")
            if y != fan:
                return False
        return True

    V = sorted([d for d in L if keep(d)], key=lambda d: d.get("updated_at") or 0, reverse=True)
    df = pd.DataFrame([{
        "Commessa": d["commessa"], "Cliente": d["cliente"], "Macchina": d["macchina"], "Tipo": d["tipo"],
        "Luogo": d["luogo"], "Stato": d["stato"],
        "Completamento": pct((d["stats"] or {}).get("done", 0), (d["stats"] or {}).get("ver", 0)) or 0,
        "NOK": (d["stats"] or {}).get("nok", 0), "Anomalie aperte": (d["stats"] or {}).get("open", 0),
        "Esito": d["finale"] or (("Proposto: " + d["prop"].replace("COLLAUDO ", "").lower()) if d["prop"] else ""),
        "Inizio": K.fmt_data(d.get("data_inizio")),
        "Ultima modifica": dt.datetime.fromtimestamp(d["updated_at"]) if d.get("updated_at") else None,
    } for d in V])
    cfg = {
        "Completamento": st.column_config.ProgressColumn("Completamento", min_value=0, max_value=100, format="%d%%"),
        "Ultima modifica": st.column_config.DatetimeColumn("Ultima modifica", format="DD/MM/YYYY HH:mm"),
        "NOK": st.column_config.NumberColumn("NOK", width="small"),
    }
    sel_idx = None
    if df.empty:
        st.warning("Nessun collaudo corrisponde ai filtri.")
    else:
        try:
            ev = st.dataframe(df, hide_index=True, use_container_width=True, column_config=cfg,
                              on_select="rerun", selection_mode="single-row", key="tbl_commesse",
                              height=min(620, 38 + 35 * len(df)))
            rows_sel = ev.selection.rows if ev and hasattr(ev, "selection") else []
            sel_idx = rows_sel[0] if rows_sel else None
        except TypeError:  # Streamlit vecchio: niente selezione dalla tabella
            st.dataframe(df, hide_index=True, use_container_width=True, column_config=cfg)

    if V:
        labels = [f"{d['commessa'] or '—'} · {d['cliente'] or ''} · {d['macchina'] or ''} · {d['tipo'] or ''}" for d in V]
        c = st.columns([4, 1.2, 1.2, 1.4])
        i = c[0].selectbox("Commessa selezionata", range(len(V)), index=sel_idx or 0,
                           format_func=lambda i: labels[i], label_visibility="collapsed")
        d = V[i]
        if c[1].button("Apri collaudo", type="primary", use_container_width=True):
            nav(c=d["id"], s="cop")
        if RO:
            c[2].caption("Sola lettura")
        else:
            with c[2].popover("Duplica", use_container_width=True):
                dlg_duplica(d["id"])
            with c[3].popover("Elimina", use_container_width=True):
                st.write(f"Eliminare definitivamente il collaudo **{d['commessa']} – {d['macchina']} – {d['tipo']}** "
                         "con tutti i suoi dati?")
                if st.checkbox("Sì, eliminalo", key=f"del_{d['id']}"):
                    if st.button("Elimina collaudo", type="primary"):
                        db.elimina(d["id"])
                        flash(f"Collaudo {d['commessa']} eliminato.")
                        nav()

    st.download_button("Scarica il resoconto in Excel", X.esporta_elenco(V),
                       file_name=f"Resoconto_collaudi_{dt.date.today():%Y%m%d}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def dlg_duplica(cid: str):
    got = db.carica(cid)
    if not got:
        return
    main, rows = got
    cop = main["cop"]
    st.write("Crea una copia con la stessa struttura e le stesse righe (I/O, drive, schede…). Utile per passare dal FAT al SAT.")
    tipi = M.LISTE["tipo"]
    nt = "SAT" if cop.get("tipo") == "FAT" else (cop.get("tipo") or "FAT")
    with st.form(f"dup_{cid}"):
        tipo = st.selectbox("Tipo collaudo della copia", tipi, index=tipi.index(nt) if nt in tipi else 0)
        luogo = st.text_input("Luogo collaudo", value="" if cop.get("tipo") == "FAT" else cop.get("luogo", ""))
        svuota = st.checkbox("Svuota i risultati (esiti, misure, date, note di campo) e le anomalie", value=True)
        if st.form_submit_button("Duplica", type="primary"):
            new_rows = clear_results(main["def"], rows) if svuota else rows
            cop2 = dict(cop, tipo=tipo, luogo=luogo.strip(), data_inizio="", data_fine="")
            new = db.crea({"name": main.get("modello", ""), "secs": []}, cop2, new_rows, main.get("rete"), defn=main["def"])
            flash("Copia creata.")
            nav(c=new, s="cop")


# =================================================================== pagina: nuovo
def page_nuovo():
    st.subheader("➕ Nuova scheda di collaudo")
    show_flash()
    if RO:
        st.info("Hai accesso in sola lettura: le schede di collaudo le creano le aree " + ", ".join(AREE_SCRITTURA) + ".")
        return
    models = all_models()
    t0, t1, t2 = st.tabs(["Dalla lista utenze (app Ordini)", "Da un modello", "Da una scheda Excel v003 già compilata"])
    with t0:
        nuovo_da_ordini(models)
    with t1:
        try:
            ct = commesse_timbra(*TIMBRA_DB)
        except DBError as e:
            ct = []
            st.warning(f"Non riesco a leggere le commesse di Timbra: {e}")
        sel = None
        if ct:
            pre = st.query_params.get("commessa") or ""
            opz = [None] + list(range(len(ct)))
            idx = next((i + 1 for i, x in enumerate(ct) if K.norm_t(x["nome"]) == K.norm_t(pre)), 0)
            k = st.selectbox("Commessa di Timbra", opz, index=idx, key="nuovo_ct",
                             format_func=lambda i: "Altra commessa (scrivila a mano)" if i is None else
                             " · ".join(x for x in [ct[i]["nome"], ct[i]["cliente"], ct[i]["tipologia"]] if x))
            sel = ct[k] if k is not None else None
            if sel:
                n = sum(1 for d in db.elenco() if K.norm_t(d["commessa"]) == K.norm_t(sel["nome"]))
                st.caption(f"Questa commessa ha già {n} schede di collaudo. Crea una scheda per ogni macchina "
                           "(e per FAT e SAT, se servono separate)." if n else
                           "Prima scheda per questa commessa. Crea una scheda per ogni macchina dell'impianto.")
        ksuf = sel["nome"] if sel else "manuale"
        with st.form("nuovo"):
            mi = st.selectbox("Modello di partenza", range(len(models)), format_func=lambda i: models[i]["name"])
            c = st.columns(3)
            commessa = c[0].text_input("Commessa *", value=sel["nome"] if sel else "", disabled=bool(sel), key=f"nc_{ksuf}")
            cliente = c[1].text_input("Cliente", value=sel["cliente"] if sel else "", key=f"ncl_{ksuf}")
            macchina = c[2].text_input("Macchina *", value=sel["tipologia"] if sel else "", key=f"nm_{ksuf}",
                                       placeholder="Forno, Spirale 1, Trasporti…",
                                       help="Ogni macchina della commessa ha la sua scheda di collaudo.")
            c = st.columns(4)
            tipo = c[0].selectbox("Tipo collaudo", M.LISTE["tipo"])
            norma = c[1].selectbox("Norma di riferimento", M.LISTE["norma"])
            luogo = c[2].text_input("Luogo collaudo")
            inizio = c[3].date_input("Data inizio", value=None, format="DD/MM/YYYY")
            st.markdown('<div class="hint">PLC, HMI, collaudatori e il resto della copertina si compilano dopo.</div>',
                        unsafe_allow_html=True)
            if st.form_submit_button("Crea scheda di collaudo", type="primary"):
                commessa = sel["nome"] if sel else commessa
                if not commessa.strip():
                    st.error("Indica il numero di commessa.")
                elif not macchina.strip():
                    st.error("Indica la macchina: ogni macchina della commessa ha la sua scheda.")
                else:
                    if db.esiste_commessa(commessa.strip(), tipo, macchina.strip()):
                        flash(f"Attenzione: esisteva già una scheda {tipo} per {macchina} della commessa {commessa}.",
                              "warning")
                    cid = db.crea(models[mi], {"commessa": commessa.strip(), "cliente": cliente.strip(),
                                               "macchina": macchina.strip(), "tipo": tipo, "norma": norma,
                                               "luogo": luogo.strip(), "data_inizio": K.to_iso(inizio)})
                    try:  # se in Ordini c'è la lista utenze di questa commessa, la scheda nasce già compilata
                        lista = lista_per({"commessa": commessa, "macchina": macchina},
                                          liste_ordini(*ORDINI_DB)) if ORDINI_DB[0] else None
                        if lista:
                            main_n, rows_n = db.carica(cid)
                            n = applica_ordini(cid, main_n, rows_n, lista)
                            flash(f"Scheda compilata con i dati di Ordini ({n} righe dalla lista utenze).")
                    except DBError as e:
                        flash(f"Scheda creata, ma non riesco a leggere i dati di Ordini: {e}", "warning")
                    nav(c=cid, s="cop")
    with t2:
        st.write("Carica un Modulo Collaudo STD v003: vengono letti copertina, parametri di rete e tutte le tabelle "
                 "(I/O, schede, drive, telegrammi…), compresi gli esiti già inseriti.")
        mi2 = st.selectbox("Struttura da usare", range(len(models)), format_func=lambda i: models[i]["name"], key="imp_m")
        up = st.file_uploader("File Excel", type=["xlsx", "xlsm"], key="imp_file")
        if up and st.button("Importa", type="primary"):
            try:
                model = models[mi2]
                cop, rete, rows, n, found = X.importa_v003(up.getvalue(), model)
            except Exception as e:  # noqa: BLE001
                st.error(f"Il file non è leggibile come modulo v003: {e}")
                return
            if not found and not cop:
                st.error("Nel file non ho trovato fogli del modulo v003 (00_Copertina, 01_Checklist, …).")
                return
            cid = db.crea(model, cop, rows, rete)
            flash(f"Importate {n} righe da {up.name} ({len(found)} fogli riconosciuti).")
            nav(c=cid, s="cop")


def _etichetta_lista(x: dict) -> str:
    return " · ".join(str(v) for v in (f"#{x['ordine_id']}", x.get("commessa"), x.get("impianto"), x.get("macchine"),
                                        x.get("lista"), f"aggiornata {x.get('aggiornato_il', '')}") if v)


def nuovo_da_ordini(models: list[dict]):
    """Scheda già compilata con i dati che Ordini ha calcolato dalla lista utenze (I/O, driver, schede, PLC/HMI)."""
    if not ORDINI_DB[0]:
        st.info("Per compilare la scheda dalla lista utenze collega l'archivio dell'app Ordini: nei Secrets di "
                "Collaudi aggiungi la sezione `[ordini]` con `url` e `token` (sola lettura) del database di Ordini.")
        return
    try:
        liste = liste_ordini(*ORDINI_DB)
    except DBError as e:
        st.error(f"Non riesco a leggere l'archivio di Ordini: {e}")
        return
    if not liste:
        st.info("In Ordini non ci sono ancora liste utenze caricate. Carica la lista utenze della commessa in "
                "**Ordini → Ordine da lista utenze**: i dati per la scheda si salvano da soli.")
        return
    st.write("Scegli la lista utenze caricata in Ordini: la scheda nasce con copertina (PLC, HMI), parametri di "
             "rete, motori, drive, schede I/O, I/O digitali e analogici, circuiti di sicurezza, telegrammi e la "
             "verifica del materiale arrivato. Gli **esiti** restano da compilare.")
    pre = O.cifre(st.query_params.get("commessa") or "")
    vis = [x for x in liste if not pre or O.cifre(x["commessa"]) == pre] or liste
    k = st.selectbox("Lista utenze", range(len(vis)), format_func=lambda i: _etichetta_lista(vis[i]), key="no_lista")
    scelta = vis[k]
    try:
        o = get_ordini(*ORDINI_DB)
        dati = o.dati(scelta["ordine_id"])
        materiale = o.materiale(scelta["commessa"])
    except DBError as e:
        st.error(f"Non riesco a leggere i dati della lista: {e}")
        return
    try:
        ct = commesse_timbra(*TIMBRA_DB)
    except DBError:
        ct = []
    tim = next((x for x in ct if O.cifre(x["nome"]) == O.cifre(dati.get("commessa"))), None)
    rete = dati.get("rete") or {}
    ul = (rete.get("v_tri") or 0) >= 440 and (rete.get("freq") or 0) == 60
    ksuf = scelta["ordine_id"]
    with st.form(f"nuovo_ordini_{ksuf}"):
        mi = st.selectbox("Modello di partenza", range(len(models)), format_func=lambda i: models[i]["name"],
                          key=f"no_m_{ksuf}")
        c = st.columns(3)
        commessa = c[0].text_input("Commessa *", value=tim["nome"] if tim else dati.get("commessa", ""),
                                   key=f"no_c_{ksuf}")
        cliente = c[1].text_input("Cliente", value=(tim or {}).get("cliente") or dati.get("impianto", ""),
                                  key=f"no_cl_{ksuf}")
        macchina = c[2].text_input("Macchina *", value=", ".join(dati.get("macchine") or [])
                                   or (tim or {}).get("tipologia", ""), key=f"no_mac_{ksuf}")
        c = st.columns(4)
        tipo = c[0].selectbox("Tipo collaudo", M.LISTE["tipo"], key=f"no_t_{ksuf}")
        norme = M.LISTE["norma"]
        norma = c[1].selectbox("Norma di riferimento", norme, index=norme.index("UL") if ul and "UL" in norme else 0,
                               key=f"no_n_{ksuf}", help="Proposta dalla tensione delle utenze (480 V 60 Hz = UL)")
        luogo = c[2].text_input("Luogo collaudo", key=f"no_l_{ksuf}")
        inizio = c[3].date_input("Data inizio", value=None, format="DD/MM/YYYY", key=f"no_d_{ksuf}")
        model = models[mi]
        cop_o, rete_o, righe, conta = O.costruisci(model, dati, materiale)
        titoli = {s["id"]: s["title"] for s in model["secs"]}
        st.markdown('<div class="hint">Verranno compilate: ' + " · ".join(
            f"{esc(titoli.get(sid, sid))} <b>{n}</b>" for sid, n in conta.items()) +
            (f" · rete {rete_o.get('v_tri', '')} V {rete_o.get('freq', '')} Hz" if rete_o else "") + "</div>",
            unsafe_allow_html=True)
        if st.form_submit_button("Crea scheda di collaudo compilata", type="primary"):
            if not commessa.strip() or not macchina.strip():
                st.error("Indica commessa e macchina.")
            else:
                if db.esiste_commessa(commessa.strip(), tipo, macchina.strip()):
                    flash(f"Attenzione: esisteva già una scheda {tipo} per {macchina} della commessa {commessa}.",
                          "warning")
                cop = {"commessa": commessa.strip(), "cliente": cliente.strip(), "macchina": macchina.strip(),
                       "tipo": tipo, "norma": norma, "luogo": luogo.strip(), "data_inizio": K.to_iso(inizio),
                       "_ordini_id": scelta["ordine_id"], "_ordini_agg": scelta.get("aggiornato_il", ""), **cop_o}
                rows = {s["id"]: copy.deepcopy(s.get("rows", [])) + righe.get(s["id"], []) for s in model["secs"]}
                cid = db.crea(model, cop, rows, rete_o)
                flash(f"Scheda compilata dalla lista utenze di Ordini: {sum(conta.values())} righe.")
                nav(c=cid, s="cop")


def _modello_per(models: list[dict], macchina: str) -> dict:
    """Un modello che nel nome ha la macchina (es. «Spirale»), altrimenti lo standard."""
    m = K.norm_t(macchina)
    return next((x for x in models if not x.get("builtin") and m and (m in K.norm_t(x["name"])
                 or K.norm_t(x["name"]).replace("modello", "").strip() in m)), models[0])


def _stessa_macchina(a: str, b: str) -> bool:
    a, b = K.norm_t(a), K.norm_t(b)
    return bool(a and b and (a == b or a in b or b in a))


def lista_per(cop: dict, liste: list[dict]) -> dict | None:
    """La lista utenze di Ordini che corrisponde a una scheda: quella collegata, altrimenti stessa commessa e
    macchina, altrimenti l'unica lista della commessa."""
    if cop.get("_ordini_id"):
        x = next((x for x in liste if x["ordine_id"] == cop["_ordini_id"]), None)
        if x:
            return x
    stesse = [x for x in liste if O.cifre(x["commessa"]) == O.cifre(cop.get("commessa")) and x.get("stato") != "Annullato"]
    return next((x for x in stesse if _stessa_macchina(x.get("macchine"), cop.get("macchina"))), None) or \
        (stesse[0] if len(stesse) == 1 else None)


def applica_ordini(cid: str, main: dict, rows: dict, lista: dict, materiale: list | None = None) -> int:
    """Compila una scheda già creata con i dati di Ordini: aggiunge le righe che mancano (gli esiti non si toccano),
    aggiorna la nota del materiale arrivato, completa copertina e rete se vuote, e la collega alla lista."""
    o = get_ordini(*ORDINI_DB)
    materiale = o.materiale(lista["commessa"]) if materiale is None else materiale
    cop = main["cop"]
    cop_o, rete_o, nuove, _ = O.costruisci(main["def"], o.dati(lista["ordine_id"]), materiale)
    da_agg, n = O.unisci(main["def"], rows, nuove)
    for sid, rs in da_agg.items():
        mx = db.max_pos(cid, sid)
        db.salva_righe(cid, sid, [(mx + 1 + i, dict(r, _id=M.rid())) for i, r in enumerate(rs)], [])
        ss.edver[f"{cid}|{sid}"] = ss.edver.get(f"{cid}|{sid}", 0) + 1
    note = {r.get("descr"): r.get("note") for r in nuove.get("checklist", []) if r.get("cat") == "Materiale"}
    pos = {r["_id"]: i for i, r in enumerate(rows.get("checklist", []))}
    cambiate = [(pos[r["_id"]], dict(r, note=note[r.get("descr")])) for r in rows.get("checklist", [])
                if r.get("cat") == "Materiale" and r.get("descr") in note and r.get("note") != note[r.get("descr")]]
    if cambiate:
        db.salva_righe(cid, "checklist", cambiate, [])
        ss.edver[f"{cid}|checklist"] = ss.edver.get(f"{cid}|checklist", 0) + 1
    cop.update({k: v for k, v in cop_o.items() if not cop.get(k)}, _ordini_id=lista["ordine_id"],
               _ordini_agg=lista.get("aggiornato_il", ""), _ordini_mat=json.dumps(materiale, sort_keys=True))
    main["rete"] = dict(rete_o, **{k: v for k, v in (main.get("rete") or {}).items() if v})
    db.salva_main(cid, main)
    return n


def sincronizza_ordini(forza: bool = False) -> None:
    """Schede di collaudo create e compilate da sole con le liste utenze caricate in Ordini.
    - scheda della commessa già presente (anche creata a mano e vuota): la collega e la compila;
    - nessuna scheda per quella lista: la crea (FAT, modello standard o quello con il nome della macchina);
    - lista o arrivi cambiati in Ordini: aggiunge alle schede collegate solo le righe nuove (esiti intatti).
    Gira al massimo una volta al minuto per sessione e solo per chi può modificare i collaudi."""
    import time
    if RO or not ORDINI_DB[0] or (not forza and time.time() - ss.get("_sync_ordini", 0) < 60):
        return
    ss["_sync_ordini"] = time.time()
    try:
        liste = [x for x in liste_ordini(*ORDINI_DB) if x.get("stato") != "Annullato"]
        if not liste:
            return
        o = get_ordini(*ORDINI_DB)
        try:
            ct = commesse_timbra(*TIMBRA_DB)
        except DBError:
            ct = []
        schede = db.elenco()
        create, aggiornate, usate = [], [], set()
        # 1) schede esistenti: collego e compilo quelle che corrispondono a una lista
        for d in schede:
            if not any(O.cifre(x["commessa"]) == O.cifre(d["commessa"]) for x in liste):
                continue
            main, rows = db.carica(d["id"])
            lista = lista_per(main["cop"], liste)
            if not lista:
                continue
            usate.add(lista["ordine_id"])
            materiale = o.materiale(lista["commessa"])
            cop = main["cop"]
            if cop.get("_ordini_id") == lista["ordine_id"] and cop.get("_ordini_agg", "") >= lista.get(
                    "aggiornato_il", "") and cop.get("_ordini_mat") == json.dumps(materiale, sort_keys=True):
                continue  # già allineata
            n = applica_ordini(d["id"], main, rows, lista, materiale)
            if n:
                aggiornate.append(f"{cop.get('commessa')} · {cop.get('macchina')} (+{n} righe)")
        # 2) liste senza scheda: la creo
        models = all_models()
        for lista in liste:
            if lista["ordine_id"] in usate:
                continue
            cif = O.cifre(lista["commessa"])
            if any(O.cifre(d["commessa"]) == cif for d in schede) and not lista.get("macchine"):
                continue  # la commessa ha altre schede e la lista non dice la macchina: non indovino
            dati = o.dati(lista["ordine_id"])
            tim = next((x for x in ct if O.cifre(x["nome"]) == cif), None)
            macchina = ", ".join(dati.get("macchine") or []) or (tim or {}).get("tipologia") or "Impianto"
            model = _modello_per(models, macchina)
            materiale = o.materiale(lista["commessa"])
            cop_o, rete_o, righe, _ = O.costruisci(model, dati, materiale)
            rete = dati.get("rete") or {}
            ul = (rete.get("v_tri") or 0) >= 440 and (rete.get("freq") or 0) == 60
            cop = {"commessa": (tim or {}).get("nome") or dati.get("commessa", ""),
                   "cliente": (tim or {}).get("cliente") or dati.get("impianto", ""), "macchina": macchina,
                   "tipo": "FAT", "norma": "UL" if ul else "CE", "_ordini_id": lista["ordine_id"],
                   "_ordini_agg": lista.get("aggiornato_il", ""), "_ordini_mat": json.dumps(materiale, sort_keys=True),
                   **cop_o}
            rows = {s["id"]: copy.deepcopy(s.get("rows", [])) + righe.get(s["id"], []) for s in model["secs"]}
            db.crea(model, cop, rows, rete_o)
            create.append(f"{cop['commessa']} · {macchina}")
        if create:
            flash("📋 Schede di collaudo create e compilate dalla lista utenze di Ordini: " + ", ".join(create) + ".")
        if aggiornate:
            flash("🔄 Schede compilate con i dati di Ordini: " + ", ".join(aggiornate) + ".", "info")
    except DBError as e:
        flash(f"Non riesco a sincronizzare le schede con Ordini: {e}", "warning")


def banner_ordini(cid: str, main: dict, rows: dict):
    """In copertina: stato del collegamento con Ordini e pulsante per compilare subito."""
    if not ORDINI_DB[0]:
        if not RO:
            st.caption("ℹ️ Collaudi non è collegato all'app Ordini: la scheda non si compila da sola. "
                       "Aggiungi `[ordini]` url e token nei Secrets.")
        return
    try:
        liste = liste_ordini(*ORDINI_DB)
    except DBError as e:
        st.warning(f"Non riesco a leggere l'archivio di Ordini: {e}")
        return
    lista = lista_per(main["cop"], liste)
    if not lista:
        st.caption(f"ℹ️ In Ordini non c'è una lista utenze per la commessa {main['cop'].get('commessa', '')}"
                   + (" e la macchina " + main["cop"]["macchina"] if main["cop"].get("macchina") else "")
                   + ": caricala in *Ordini → Ordine da lista utenze* e la scheda si compila da sola.")
        return
    c1, c2 = st.columns([4, 1.3])
    c1.info(f"📦 Dati da Ordini: lista utenze {_etichetta_lista(lista)}"
            + ("" if main["cop"].get("_ordini_id") == lista["ordine_id"] else " — **non ancora usata in questa scheda**"))
    if not RO and c2.button("Compila con i dati di Ordini", type="primary", use_container_width=True,
                            key=f"bo_{cid}"):
        n = applica_ordini(cid, main, rows, lista)
        flash(f"Aggiunte {n} righe dai dati di Ordini." if n else "La scheda aveva già tutti i dati di Ordini.")
        st.rerun()


def aggiorna_da_ordini(cid: str, main: dict, rows: dict):
    st.markdown("**Compila / aggiorna dalla lista utenze (app Ordini)**")
    banner_ordini(cid, main, rows)


# =================================================================== collaudo
def page_collaudo(cid: str, sec_id: str):
    got = db.carica(cid)
    if not got:
        flash("Collaudo non trovato.", "error")
        nav()
    main, rows = got
    defn = main["def"]
    st_all = K.all_stats(main, rows)
    cop = main["cop"]

    # ---- barra laterale: sezioni (menu a pulsanti come in Timbra)
    testata_menu()
    sb = st.sidebar
    if S.voce_menu(sb, "← Elenco commesse", "back", False):
        nav()
    T = st_all["T"]
    sb.markdown(f'<div class="side-commessa">{esc(cop.get("commessa") or "Senza commessa")}</div>'
                f'<div class="side-sub">{esc(" · ".join(x for x in [cop.get("cliente"), cop.get("macchina"), cop.get("tipo")] if x))}</div>',
                unsafe_allow_html=True)
    sb.progress((T["done"] / T["ver"]) if T["ver"] else 0.0,
                text=f"{pct(T['done'], T['ver']) or 0}% · {T['done']} di {T['ver']} verifiche")
    voci = [("Preparazione", "cop", "00 · Copertina")]
    for s_ in defn["secs"]:
        if s_.get("hidden"):
            continue
        if s_.get("kind") == "anomalie":
            an = st_all["an"]
            extra = f"  🔴 {an['open']} aperte" if an["open"] else (f"  · {an['tot']}" if an["tot"] else "")
            voci.append(("Chiusura", s_["id"], f"{s_.get('code', '')} · {s_['title']}{extra}"))
        else:
            x = st_all["per"][s_["id"]]
            extra = f"  🔴 {x['nok']} NOK" if x["nok"] else (f"  · {pct(x['done'], x['ver'])}%" if x["ver"] else "")
            voci.append(("Verifiche", s_["id"], f"{s_.get('code', '')} · {s_['title']}{extra}"))
    voci += [("Chiusura", "esito", "✅ Esito e firme"), ("Impostazioni", "struct", "⚙️ Struttura scheda"),
             ("Impostazioni", "azioni", "🛠️ Azioni ed esportazioni")]
    if sec_id not in [v[1] for v in voci]:
        sec_id = "cop"
    gruppo = None
    for g, k, l in voci:
        if g != gruppo:
            S.titolo_menu(sb, g)
            gruppo = g
        if S.voce_menu(sb, l, f"{cid}_{k}", k == sec_id) and k != sec_id:
            nav(c=cid, s=k)

    # ---- intestazione
    intestazione()
    prop = st_all["prop"]
    fin = (main.get("esito") or {}).get("finale", "")
    v = fin or prop
    etichette = {"cop": "Copertina", "esito": "Esito e firme", "struct": "Struttura scheda", "azioni": "Azioni"}
    sec_nome = etichette.get(sec_id) or next((x["title"] for x in defn["secs"] if x["id"] == sec_id), "")
    percorso(f"🧪 Commessa {cop.get('commessa') or '—'} · {cop.get('macchina') or 'macchina'}", sec_nome)
    m = st.columns([1.1, 1.4, 1.4, 1, 1.8])
    m[0].metric("Commessa", cop.get("commessa") or "—")
    m[1].metric("Cliente", cop.get("cliente") or "—")
    m[2].metric("Macchina", cop.get("macchina") or "—")
    m[3].metric("Collaudo", cop.get("tipo") or "—")
    m[4].metric("Esito finale" if fin else "Esito proposto",
                (v.replace("COLLAUDO ", "").capitalize() if v else "Da iniziare"),
                delta=f"{pct(st_all['T']['done'], st_all['T']['ver']) or 0}% eseguito", delta_color="off")
    show_flash()

    if sec_id == "cop":
        banner_ordini(cid, main, rows)
        page_copertina(cid, main)
    elif sec_id == "esito":
        page_esito(cid, main, rows, st_all)
    elif sec_id == "struct":
        page_struttura_collaudo(cid, main, rows)
    elif sec_id == "azioni":
        page_azioni(cid, main, rows)
    else:
        sec = next(s for s in defn["secs"] if s["id"] == sec_id)
        page_sezione(cid, main, rows, sec)


# ------------------------------------------------------------------- copertina
def page_copertina(cid, main):
    cop, rete = main["cop"], main.get("rete") or {}
    ver = int((main.get("updated_at") or 0) * 1000)
    rv = K.rete_vals(cop, rete)
    with st.form(f"cop_{cid}"):
        vals, rete_new = {}, {}
        groups = main["def"]["cop"]
        order = [groups[0], "rete"] + groups[1:] if groups else ["rete"]
        cols = st.columns(3)
        for gi, g in enumerate(order):
            with cols[gi % 3].container(border=True):
                if g == "rete":
                    st.markdown("**Parametri di rete**")
                    st.caption("Lascia vuoto “Forzato” per usare il valore della norma.")
                    for k, l in K.RETE_PARAM:
                        rete_new[k] = st.text_input(f"{l} · da norma {K.fmt_num(rv['prop'][k])}",
                                                    value=str(rete.get(k, "")), key=f"rt_{cid}_{k}_{ver}",
                                                    placeholder="Forzato (vuoto = da norma)")
                        st.caption(f"In uso: **{K.fmt_num(rv[k])}**")
                    continue
                st.markdown(f"**{esc(g['title'])}**")
                for f in g["fields"]:
                    key = f"cp_{cid}_{f['k']}_{ver}"
                    cur = cop.get(f["k"], "")
                    if f["t"] == "list":
                        o = [""] + [x for x in (f.get("opts") or [])]
                        if cur and cur not in o:
                            o.append(cur)
                        vals[f["k"]] = st.selectbox(f["l"], o, index=o.index(cur) if cur in o else 0, key=key)
                    elif f["t"] == "date":
                        d0 = None
                        try:
                            d0 = dt.date.fromisoformat(cur) if cur else None
                        except ValueError:
                            pass
                        vals[f["k"]] = K.to_iso(st.date_input(f["l"], value=d0, format="DD/MM/YYYY", key=key))
                    else:
                        vals[f["k"]] = st.text_input(f["l"], value=cur, key=key)
                if g.get("id") == "coll":
                    st.caption("Il nome compare da solo nelle righe in cui si inserisce un esito, in base all’area.")
        if st.form_submit_button("Salva copertina", type="primary", disabled=RO):
            main["cop"].update({k: (v.strip() if isinstance(v, str) else v) for k, v in vals.items()})
            main["rete"] = {k: v.strip() for k, v in rete_new.items() if v.strip()}
            bad = [l for k, l in K.RETE_PARAM if k in main["rete"] and not K.isnum(main["rete"][k])]
            if bad:
                st.error("Valori non numerici in: " + ", ".join(bad))
            else:
                db.salva_main(cid, main)
                flash("Copertina salvata.")
                st.rerun()


# ------------------------------------------------------------------- sezione (editor tabellare)
def is_select(c):
    return c["t"] in ("esito", "esito2", "list", "sino") or (c["t"] == "calc" and c.get("calc") in ("dir", "usato"))


def is_readonly(c):
    return c["t"] == "calc" and c.get("calc") not in ("dir", "usato")


def build_df(sec, rows, ctx):
    recs = []
    for r in rows:
        if sec.get("kind") == "anomalie":
            stt = K.calc_val(sec, {"calc": "stato", "k": "stato", "t": "calc"}, r, ctx)
            icon = "" if not stt else ("🟢" if stt == "Chiusa" else "🔴" if r.get("gravita") == "Bloccante" else "🟠")
        elif sec.get("usato") and K.usato_of(sec, r, ctx) == "No":
            icon = ICON["unused"]
        else:
            icon = ICON[K.row_status(sec, r, ctx)]
        d = {"_id": r["_id"], "●": icon}
        for c in sec["cols"]:
            v = K.cell_val(sec, c, r, ctx)
            if c["t"] == "date":
                d[c["k"]] = v or None
            elif is_select(c):
                d[c["k"]] = str(v) if v not in ("", None) else None
            else:
                d[c["k"]] = K.fmt_num(v) if isinstance(v, (int, float)) else ("" if v is None else str(v))
        recs.append(d)
    df = pd.DataFrame(recs, columns=["_id", "●"] + [c["k"] for c in sec["cols"]]).set_index("_id")
    for c in sec["cols"]:
        if c["t"] == "date":
            df[c["k"]] = pd.to_datetime(df[c["k"]], errors="coerce", format="%Y-%m-%d")
        else:
            df[c["k"]] = df[c["k"]].astype(object)
    return df


def col_config(sec, rows, ctx):
    cfg = {"●": st.column_config.TextColumn(" ", disabled=True, width="small")}
    for c in sec["cols"]:
        lab = c["l"]
        if is_select(c):
            o = K.opzioni(c, ctx)
            seen = {str(K.cell_val(sec, c, r, ctx)) for r in rows} - {""} - set(o)
            cfg[c["k"]] = st.column_config.SelectboxColumn(lab, options=o + sorted(seen),
                                                           width="small" if c["t"] in ("sino", "calc") else "medium")
        elif c["t"] == "date":
            cfg[c["k"]] = st.column_config.DateColumn(lab, format="DD/MM/YYYY", width="small")
        elif is_readonly(c):
            cfg[c["k"]] = st.column_config.TextColumn(lab, disabled=True, width="small")
        else:
            wide = c["k"] in ("descr", "punto", "controllo", "note", "utenza", "sensore", "elemento", "azione", "nome")
            hint = "Valore misurato: scrivi il numero (virgola o punto) oppure OK / NOK" if c["t"] == "mis" else None
            cfg[c["k"]] = st.column_config.TextColumn(lab, width="large" if wide else "medium" if c["t"] == "t" else "small",
                                                      help=hint)
    return cfg


def filtra(sec, rows, ctx, f):
    q = K.norm_t(f.get("q"))
    out = []
    for r in rows:
        if f.get("unused") and sec.get("usato") and K.usato_of(sec, r, ctx) == "No":
            continue
        if f.get("todo"):
            vs = [K.cell_val(sec, c, r, ctx) for c in sec["cols"] if c.get("check")]
            if (vs and all(v in M.DONE for v in vs)) or not K.counted(sec, r, ctx):
                continue
        if f.get("nok") and not any(c.get("check") and K.cell_val(sec, c, r, ctx) == "NOK" for c in sec["cols"]):
            continue
        if f.get("open") and not (str(r.get("descr") or "").strip() and not r.get("data_ch")):
            continue
        if q and q not in K.norm_t(" ".join(str(K.cell_val(sec, c, r, ctx)) for c in sec["cols"])):
            continue
        out.append(r)
    return out


def _from_state(c, v):
    if v is None:
        return ""
    try:
        if pd.isna(v):
            return ""
    except (TypeError, ValueError):
        pass
    if c["t"] == "date":
        return K.to_iso(str(v)[:10])
    return v


def applica_modifiche(cid, sec, rows, ctx, sk) -> bool:
    """Legge le modifiche fatte nell'editor (stato della sessione) e le salva riga per riga.
    Restituisce True se la struttura della tabella è cambiata (righe aggiunte o eliminate)."""
    ek = ss.last_ek.get(sk)
    if not ek or ek not in ss or ek not in ss.idx:
        return False
    state = ss[ek] or {}
    applied = ss.applied.get(ek) or {"edited_rows": {}, "added_rows": [], "deleted_rows": []}
    ids = ss.idx[ek]
    by_id = {r["_id"]: r for r in rows}
    cols = {c["k"]: c for c in sec["cols"]}
    edited = state.get("edited_rows", {}) or {}
    # se l'editor si è azzerato da solo, dimentica le modifiche già applicate
    if any(str(p) not in {str(x) for x in edited} for p in applied["edited_rows"]):
        applied = {"edited_rows": {}, "added_rows": [], "deleted_rows": []}
    changed, structural = {}, False
    for pos, ch in edited.items():
        p = int(pos)
        if p >= len(ids) or ids[p] not in by_id:
            continue
        row = by_id[ids[p]]
        old = applied["edited_rows"].get(str(p), applied["edited_rows"].get(p, {}))
        news = {k: v for k, v in ch.items() if k in cols and not is_readonly(cols[k]) and old.get(k, "__nuovo__") != v}
        if not news:
            continue
        before = json.dumps(row, sort_keys=True, default=str)
        # prima le colonne normali, poi quelle automatiche (dir/usato/collaudatore)
        for k in sorted(news, key=lambda k: K.is_auto_col(cols[k])):
            K.set_cell(sec, row, k, _from_state(cols[k], news[k]), ctx)
        if sec.get("kind") == "anomalie" and row.get("descr"):
            row.setdefault("n", 1 + max([int(K.num(x.get("n"))) for x in rows if K.isnum(x.get("n"))] or [0]))
            row.setdefault("data_ap", K.oggi())
        if json.dumps(row, sort_keys=True, default=str) != before:
            changed[row["_id"]] = row
    added = state.get("added_rows", []) or []
    new_rows = []
    for i, a in enumerate(added):
        if i < len(applied["added_rows"]):
            continue
        vals = {k: v for k, v in (a or {}).items() if k in cols and not is_readonly(cols[k]) and v not in (None, "")}
        if not vals:
            continue
        r = {"_id": M.rid()}
        for k in sorted(vals, key=lambda k: K.is_auto_col(cols[k])):
            K.set_cell(sec, r, k, _from_state(cols[k], vals[k]), ctx)
        if sec.get("kind") == "anomalie" and r.get("descr"):
            r.setdefault("n", 1 + max([int(K.num(x.get("n"))) for x in rows if K.isnum(x.get("n"))] or [0]))
            r.setdefault("data_ap", K.oggi())
        new_rows.append(r)
    deleted = [ids[p] for p in (state.get("deleted_rows") or []) if p not in applied["deleted_rows"] and p < len(ids)]
    if changed or new_rows or deleted:
        pos_of = {r["_id"]: i for i, r in enumerate(rows)}
        up = [(pos_of[i], r) for i, r in changed.items() if i not in deleted]
        mx = db.max_pos(cid, sec["id"])
        up += [(mx + 1 + i, r) for i, r in enumerate(new_rows)]
        db.salva_righe(cid, sec["id"], up, deleted)
        rows[:] = [r for r in rows if r["_id"] not in deleted] + new_rows
        structural = bool(new_rows or deleted)
    ss.applied[ek] = copy.deepcopy({"edited_rows": {str(k): v for k, v in edited.items()},
                                    "added_rows": list(added), "deleted_rows": list(state.get("deleted_rows") or [])})
    return structural


def page_sezione(cid, main, rows_all, sec):
    ctx = K.mk_ctx(main)
    rows = rows_all.setdefault(sec["id"], [])
    sk = f"{cid}|{sec['id']}"
    loaded_hash = rows_hash(rows)
    ext_change = sk in ss.myhash and ss.myhash[sk] != loaded_hash
    structural = False if RO else applica_modifiche(cid, sec, rows, ctx, sk)
    if structural or ext_change:
        ss.edver[sk] = ss.edver.get(sk, 0) + 1
    isA = sec.get("kind") == "anomalie"

    st.subheader(f"{sec.get('code', '')} · {sec['title']}")
    if isA:
        an = K.anom_stats(main, rows_all, ctx)
        st.markdown(f'<div class="statline">Totali <b>{an["tot"]}</b> &nbsp; Aperte <b class="nok">{an["open"]}</b> &nbsp; '
                    f'Bloccanti aperte <b class="nok">{an["blk"]}</b></div>', unsafe_allow_html=True)
    else:
        x = K.sec_stats(sec, rows, ctx)
        st.markdown(f'<div class="statline">Verifiche <b>{x["ver"]}</b> &nbsp; Eseguite <b>{x["done"]}</b> &nbsp; '
                    f'OK/N.A. <b>{x["ok"]}</b> &nbsp; Accettabili <b>{x["acc"]}</b> &nbsp; NOK <b class="nok">{x["nok"]}</b>'
                    f' &nbsp; 🟢 tutto OK · 🟠 accettabile · 🔴 NOK · 🔵 in corso · ⚪ da fare</div>', unsafe_allow_html=True)

    fc = st.columns([3, 1.4, 1.2, 1.4, 1.6])
    f = {"q": fc[0].text_input("Cerca", key=f"q_{sk}", placeholder="Cerca nella sezione", label_visibility="collapsed")}
    if isA:
        f["open"] = fc[1].checkbox("Solo aperte", key=f"fo_{sk}")
    else:
        f["todo"] = fc[1].checkbox("Solo da completare", key=f"ft_{sk}")
        f["nok"] = fc[2].checkbox("Solo NOK", key=f"fn_{sk}")
    if sec.get("usato"):
        f["unused"] = fc[3].checkbox("Nascondi non usati", key=f"fu_{sk}")
    vis = filtra(sec, rows, ctx, f)
    fc[4].markdown(f'<div class="hint" style="padding-top:.5rem">{len(vis)} di {len(rows)} righe</div>', unsafe_allow_html=True)

    df = build_df(sec, vis, ctx)
    fh = hashlib.md5(json.dumps(f, sort_keys=True).encode()).hexdigest()[:8]
    ek = f"ed_{sk}_{fh}_{ss.edver.get(sk, 0)}"
    if ek != ss.last_ek.get(sk):
        ss.applied.pop(ss.last_ek.get(sk), None)
        ss.idx.pop(ss.last_ek.get(sk), None)
        ss.applied[ek] = {"edited_rows": {}, "added_rows": [], "deleted_rows": []}
    ss.last_ek[sk] = ek
    ss.idx[ek] = list(df.index)
    ss.myhash[sk] = rows_hash(rows)

    if not rows:
        st.info("Sezione vuota. " + ("Registra qui ogni NOK o problema: è la lista delle riserve." if isA else
                "Incolla le righe copiate da TIA Portal, Startdrive o EPLAN qui sotto, oppure aggiungile nella tabella "
                "con il + in fondo. Se la sezione non serve per questo impianto, nascondila da Struttura scheda."))
    st.data_editor(df, key=ek, column_config=col_config(sec, rows, ctx), hide_index=True,
                   num_rows="fixed" if RO else "dynamic", disabled=RO,
                   use_container_width=True, height=min(720, 40 + 35 * (len(df) + 1)),
                   column_order=["●"] + [c["k"] for c in sec["cols"]])
    st.markdown('<div class="hint">Le modifiche si salvano da sole. Per eliminare righe selezionale a sinistra e premi Canc; '
                'per aggiungerne usa la riga vuota in fondo.</div>', unsafe_allow_html=True)

    if RO:
        return
    c1, c2, c3 = st.columns(3)
    with c1.expander("Incolla da Excel / TIA Portal"):
        incolla(cid, sec, rows, ctx, sk)
    if not isA:
        checks = [c for c in sec["cols"] if (c.get("check") or c["t"] in ("esito", "esito2")) and c["t"] != "calc"]
        if checks:
            with c2.expander("Imposta esito su più righe"):
                bulk(cid, sec, vis, ctx, checks, sk)
        with c3.expander("Apri un’anomalia"):
            nuova_anomalia(cid, main, rows_all, sec, ctx)


def incolla(cid, sec, rows, ctx, sk):
    st.caption("Copia le celle da Excel, TIA Portal (Variabili PLC > Esporta), Startdrive o EPLAN e incollale qui.")
    txt = st.text_area("Testo da incollare", key=f"pt_{sk}", height=120, label_visibility="collapsed",
                       placeholder="Incolla qui (Ctrl+V)")
    lines = [l.split("\t") for l in txt.replace("\r", "").split("\n") if l.strip()]
    if not lines:
        return
    editable = [c for c in sec["cols"] if not is_readonly(c)]
    hdr = lines[0]
    HN = {"name", "nome", "address", "indirizzo", "logical address", "indirizzo logico", "comment", "commento",
          "data type", "tipo di dati", "path", "percorso", "tabella", "sigla", "descrizione"}
    looks = not str(hdr[0]).strip().startswith("%") and (
        any(K.norm_t(h) in HN for h in hdr) or any(K.norm_t(c["l"]) == K.norm_t(h) for c in editable for h in hdr))
    has_hdr = st.checkbox("La prima riga è un’intestazione", value=looks, key=f"ph_{sk}")
    data = lines[1:] if has_hdr else lines
    syn = {"name": "nome", "address": "indirizzo", "logical address": "indirizzo", "indirizzo logico": "indirizzo",
           "comment": "descr", "commento": "descr"}
    skip = {"path", "percorso", "tabella", "data type", "tipo di dati", "retain"}
    opts = [""] + [c["k"] for c in editable]
    lab = {"": "(ignora)", **{c["k"]: c["l"] for c in editable}}
    nc = max(len(l) for l in lines)
    fields = [c for c in editable if not c.get("f") and c["t"] != "calc"]
    mapping = []
    cols = st.columns(min(nc, 4))
    for i in range(nc):
        guess = ""
        h = K.norm_t(hdr[i]) if has_hdr and i < len(hdr) else ""
        if h:
            m = next((c["k"] for c in editable if K.norm_t(c["l"]) == h), None) or \
                next((c["k"] for c in editable if c["k"] == syn.get(h)), None)
            guess = m or ("" if h in skip else "")
        elif i < len(fields):
            guess = fields[i]["k"]
        title = f"Colonna {i + 1}" + (f": {hdr[i]}" if has_hdr and i < len(hdr) else "")
        mapping.append(cols[i % len(cols)].selectbox(title, opts, index=opts.index(guess) if guess in opts else 0,
                                                     format_func=lambda k: lab[k], key=f"pm_{sk}_{i}_{has_hdr}"))
    st.caption(f"{len(data)} righe da aggiungere.")
    if st.button("Aggiungi righe", type="primary", key=f"pb_{sk}"):
        mx = db.max_pos(cid, sec["id"])
        new = []
        for line in data:
            r = {"_id": M.rid()}
            for i, v in enumerate(line):
                if i < len(mapping) and mapping[i] and str(v).strip():
                    K.set_cell(sec, r, mapping[i], v, ctx, "model")
            if len(r) > 1:
                new.append(r)
        db.salva_righe(cid, sec["id"], [(mx + 1 + i, r) for i, r in enumerate(new)], [])
        ss.edver[sk] = ss.edver.get(sk, 0) + 1
        ss.pop(f"pt_{sk}", None)
        flash(f"{len(new)} righe aggiunte.")
        st.rerun()


def bulk(cid, sec, vis, ctx, checks, sk):
    st.caption(f"Si applica alle {len(vis)} righe visibili con i filtri attuali.")
    k = st.selectbox("Colonna", [c["k"] for c in checks] + (["*"] if len(checks) > 1 else []),
                     format_func=lambda k: "Tutte le verifiche" if k == "*" else next(c["l"] for c in checks if c["k"] == k),
                     key=f"bk_{sk}")
    opts = M.ESITO if any(c["t"] == "esito" for c in checks) else M.ESITO2
    v = st.selectbox("Esito", opts + ["(svuota)"], key=f"bv_{sk}")
    solo_vuote = st.checkbox("Solo celle ancora vuote", value=True, key=f"bo_{sk}")
    if st.button("Applica", key=f"bb_{sk}", disabled=not vis):
        ks = [c["k"] for c in checks] if k == "*" else [k]
        val = "" if v == "(svuota)" else v
        up = []
        for i, r in enumerate(vis):
            if not K.counted(sec, r, ctx):
                continue
            before = json.dumps(r, sort_keys=True, default=str)
            for kk in ks:
                c = next(c for c in checks if c["k"] == kk)
                if c["t"] == "esito2" and val == "Accettabile":
                    continue
                if solo_vuote and r.get(kk):
                    continue
                K.set_cell(sec, r, kk, val, ctx)
            if json.dumps(r, sort_keys=True, default=str) != before:
                up.append(r)
        allrows = db.carica(cid)[1].get(sec["id"], [])
        pos = {r["_id"]: i for i, r in enumerate(allrows)}
        db.salva_righe(cid, sec["id"], [(pos.get(r["_id"], i), r) for i, r in enumerate(up)], [])
        ss.edver[sk] = ss.edver.get(sk, 0) + 1
        flash(f"Esito impostato su {len(up)} righe.")
        st.rerun()


def nuova_anomalia(cid, main, rows_all, sec, ctx):
    asec = K.anom_sec(main["def"])
    if not asec:
        st.caption("Questa scheda non ha una sezione anomalie.")
        return
    rows = rows_all.get(sec["id"], [])
    keyc = next((c for c in sec["cols"] if c["k"] == sec.get("key")), sec["cols"][0])

    def ref(r):
        return " – ".join(dict.fromkeys(str(x) for x in [r.get("indirizzo"), r.get("sigla"), K.cell_val(sec, keyc, r, ctx)] if x))

    nok = [r for r in rows if K.row_status(sec, r, ctx) == "nok"]
    others = [r for r in rows if r not in nok and K.counted(sec, r, ctx)]
    cand = nok + others
    with st.form(f"an_{cid}_{sec['id']}", clear_on_submit=True):
        i = st.selectbox("Riga di riferimento", [-1] + list(range(len(cand))),
                         format_func=lambda i: "(nessuna)" if i < 0 else ("🔴 " if cand[i] in nok else "") + ref(cand[i]))
        c = st.columns(2)
        grav = c[0].selectbox("Gravità", M.LISTE["gravita"], index=2)
        resp = c[1].text_input("Responsabile")
        descr = st.text_area("Descrizione", height=80)
        az = st.text_input("Azione correttiva")
        if st.form_submit_button("Registra anomalia", type="primary"):
            if not descr.strip():
                st.error("Scrivi la descrizione.")
                return
            arows = rows_all.get(asec["id"], [])
            n = 1 + max([int(K.num(x.get("n"))) for x in arows if K.isnum(x.get("n"))] or [0])
            r = {"_id": M.rid(), "n": n, "data_ap": K.oggi(), "sezione": sec["title"],
                 "rif": ref(cand[i]) if i >= 0 else "", "descr": descr.strip(), "gravita": grav,
                 "resp": resp.strip(), "azione": az.strip()}
            db.salva_righe(cid, asec["id"], [(db.max_pos(cid, asec["id"]) + 1, r)], [])
            ss.edver[f"{cid}|{asec['id']}"] = ss.edver.get(f"{cid}|{asec['id']}", 0) + 1
            flash(f"Anomalia n. {n} registrata.")
            st.rerun()


# ------------------------------------------------------------------- esito
def page_esito(cid, main, rows, sa):
    st.subheader("Esito e firme")
    T, an = sa["T"], sa["an"]
    data = []
    for s in main["def"]["secs"]:
        if s.get("hidden") or s.get("kind") == "anomalie":
            continue
        x = sa["per"][s["id"]]
        data.append({"Sezione": s["title"], "Verifiche": x["ver"], "Eseguite": x["done"], "OK / N.A.": x["ok"],
                     "Accettabili": x["acc"], "NOK": x["nok"], "Completamento": pct(x["done"], x["ver"])})
    data.append({"Sezione": "TOTALE", "Verifiche": T["ver"], "Eseguite": T["done"], "OK / N.A.": T["ok"],
                 "Accettabili": T["acc"], "NOK": T["nok"], "Completamento": pct(T["done"], T["ver"])})
    st.dataframe(pd.DataFrame(data), hide_index=True, use_container_width=True,
                 column_config={"Completamento": st.column_config.ProgressColumn("Completamento", min_value=0,
                                                                                max_value=100, format="%d%%")},
                 height=38 + 35 * len(data))
    st.markdown(f"Anomalie: **{an['tot']}** totali, **{an['open']}** aperte, **{an['blk']}** bloccanti aperte.")
    st.markdown(f'Esito proposto: <span class="badge big-verdict {verdict_cls(sa["prop"])}">'
                f'{esc(sa["prop"] or "Nessuna verifica eseguita")}</span>', unsafe_allow_html=True)
    st.caption("Regola: anomalia bloccante aperta = negativo; NOK, anomalie aperte o verifiche mancanti = con riserve.")
    es = main.get("esito") or {}
    with st.form(f"esito_{cid}"):
        o = [""] + M.LISTE["finale"]
        fin = st.selectbox("Esito finale (lo decide il responsabile)", o,
                           index=o.index(es.get("finale", "")) if es.get("finale", "") in o else 0)
        note = st.text_area("Considerazioni finali", value=es.get("note", ""), height=120)
        if st.form_submit_button("Salva esito", type="primary", disabled=RO):
            main["esito"] = {"finale": fin, "note": note.strip()}
            if fin and not main["cop"].get("data_fine"):
                main["cop"]["data_fine"] = K.oggi()
            db.salva_main(cid, main)
            flash("Esito salvato." + (" Il collaudo risulta chiuso." if fin else ""))
            st.rerun()

    cop = main["cop"]
    st.markdown("#### Safety")
    st.table(pd.DataFrame([["Serial number CPU", cop.get("f_sn", "")], ["Collective F-Signature", cop.get("f_sig", "")],
                           ["Collective F-SW Signature", cop.get("f_sw", "")], ["Collective F-HW Signature", cop.get("f_hw", "")]],
                          columns=["Parametro", "Valore"]).set_index("Parametro"))
    st.markdown("#### Accettazione tecnica")
    firme = [("Responsabile FAT", "resp_fat"), ("Responsabile SAT", "resp_sat"), ("Collaudatore parte meccanica", "coll_mec"),
             ("Collaudatore parte elettrica", "coll_el"), ("Collaudatore software", "coll_sw"), ("Accettazione cliente", "ref_cliente")]
    cols = st.columns(3)
    for i, (l, k) in enumerate(firme):
        cols[i % 3].markdown(f'<div class="sign"><span>{l}</span><br><b>{esc(cop.get(k, ""))}</b><br><br>'
                             f'<span>Firma ____________________</span></div>', unsafe_allow_html=True)
    st.markdown("#### Esporta")
    esporta_bottoni(main, rows)


def esporta_bottoni(main, rows):
    c = st.columns(3)
    base = file_base(main["cop"])
    if c[0].button("Prepara PDF e Excel", type="primary", use_container_width=True):
        ss[f"pdf_{main['id']}"] = R.genera_pdf(main, rows)
        ss[f"xlsx_{main['id']}"] = X.esporta_collaudo(main, rows)
    if f"pdf_{main['id']}" in ss:
        c[1].download_button("Scarica PDF", ss[f"pdf_{main['id']}"], file_name=base + ".pdf", mime="application/pdf",
                             use_container_width=True)
        c[2].download_button("Scarica Excel", ss[f"xlsx_{main['id']}"], file_name=base + ".xlsx",
                             mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             use_container_width=True)
        st.caption("I file contengono lo stato del collaudo al momento in cui hai premuto “Prepara”.")


# ------------------------------------------------------------------- azioni
def page_azioni(cid, main, rows):
    st.subheader("Azioni ed esportazioni")
    esporta_bottoni(main, rows)
    if RO:
        return
    st.divider()
    with st.container(border=True):
        aggiorna_da_ordini(cid, main, rows)
    a, b = st.columns(2)
    with a.container(border=True):
        st.markdown("**Duplica il collaudo** (per esempio dal FAT al SAT)")
        dlg_duplica(cid)
    with b.container(border=True):
        st.markdown("**Importa dati da un Excel v003** in questo collaudo")
        st.caption("Le righe con la stessa chiave (nome, sigla, indirizzo…) vengono aggiornate, le altre aggiunte.")
        up = st.file_uploader("File Excel", type=["xlsx", "xlsm"], key=f"impc_{cid}")
        if up and st.button("Importa nel collaudo"):
            model = {"cop": main["def"]["cop"], "secs": main["def"]["secs"]}
            cop, rete, nrows, n, found = X.importa_v003(up.getvalue(), model, rows, K.mk_ctx(main))
            main["cop"].update(cop)
            main["rete"] = dict(main.get("rete") or {}, **rete)
            db.salva_main(cid, main)
            for sid, rs in nrows.items():
                db.sostituisci_sezione(cid, sid, rs)
            for s in main["def"]["secs"]:
                ss.edver[f"{cid}|{s['id']}"] = ss.edver.get(f"{cid}|{s['id']}", 0) + 1
            flash(f"Importate {n} righe da {up.name}.")
            st.rerun()
    a, b = st.columns(2)
    with a.container(border=True):
        st.markdown("**Salva come modello**")
        st.caption("Crea un modello con la struttura e le righe di questo collaudo, senza risultati di campo.")
        nome = st.text_input("Nome del modello", value=f"Modello da {main['cop'].get('commessa', 'collaudo')}", key=f"c2m_{cid}")
        if st.button("Crea modello"):
            cr = clear_results(main["def"], rows)
            m = {"id": M.rid(), "name": nome.strip() or "Modello", "desc": f"Creato dal collaudo {main['cop'].get('commessa', '')}.",
                 "cop": copy.deepcopy(main["def"]["cop"]), "catalog": copy.deepcopy(main["def"].get("catalog") or {}),
                 "secs": [dict(copy.deepcopy(s), rows=cr.get(s["id"], [])) for s in main["def"]["secs"]]}
            db.salva_modello(m)
            flash(f"Modello “{m['name']}” creato: lo trovi in Modelli.")
            st.rerun()
    with b.container(border=True):
        st.markdown("**Elimina il collaudo**")
        if st.checkbox("Confermo: elimina definitivamente questo collaudo e tutti i suoi dati", key=f"cdel_{cid}"):
            if st.button("Elimina collaudo", type="primary"):
                db.elimina(cid)
                flash("Collaudo eliminato.")
                nav()


# =================================================================== struttura (collaudo e modelli)
TIPI_LBL = M.TIPI_COLONNA
TIPI_INV = {v: k for k, v in TIPI_LBL.items()}
RUOLI_INV = {v: k for k, v in M.RUOLI.items()}


def editor_sezioni(defn: dict, key: str, rows_for_delete: dict | None = None) -> bool:
    """Elenco sezioni: titolo, codice, foglio Excel, nascosta, ordine."""
    df = pd.DataFrame([{"id": s["id"], "Ordine": i + 1, "Codice": s.get("code", ""), "Titolo": s["title"],
                        "Foglio Excel": s.get("sheet", ""), "Nascosta": bool(s.get("hidden"))}
                       for i, s in enumerate(defn["secs"])]).set_index("id")
    with st.form(f"secs_{key}"):
        ed = st.data_editor(df, hide_index=True, use_container_width=True, num_rows="fixed", key=f"secsed_{key}",
                            column_config={"Ordine": st.column_config.NumberColumn(min_value=1, step=1, width="small"),
                                           "Nascosta": st.column_config.CheckboxColumn(width="small")})
        if st.form_submit_button("Salva sezioni", type="primary"):
            for sid, r in ed.iterrows():
                s = next(x for x in defn["secs"] if x["id"] == sid)
                s["code"], s["title"], s["sheet"] = str(r["Codice"] or ""), str(r["Titolo"] or s["title"]), str(r["Foglio Excel"] or "")
                s["hidden"] = bool(r["Nascosta"])
                s["_ord"] = float(r["Ordine"]) if pd.notna(r["Ordine"]) else 999
            defn["secs"].sort(key=lambda s: s.pop("_ord", 999))
            return True
    c = st.columns(2)
    with c[0].popover("Aggiungi sezione"):
        t = st.text_input("Titolo", key=f"ns_{key}")
        if st.button("Aggiungi", key=f"nsb_{key}") and t.strip():
            sid = "s" + M.rid()[:8]
            s = {"id": sid, "code": str(len([x for x in defn["secs"] if x.get("kind") != "anomalie"]) + 1).zfill(2),
                 "title": t.strip(), "sheet": "", "key": "descr", "rows": [],
                 "cols": [M.norm_col(c) for c in [M.C("descr", "Descrizione"), M.C("esito", "Esito", "esito"),
                                                   M.C("coll", "Collaudatore", "coll", role="el"),
                                                   M.C("data", "Data", "date"), M.C("note", "Note", f=True)]]}
            ai = next((i for i, x in enumerate(defn["secs"]) if x.get("kind") == "anomalie"), len(defn["secs"]))
            defn["secs"].insert(ai, s)
            ss[f"selsec_{key}"] = sid
            return True
    with c[1].popover("Elimina sezione"):
        cand = [s for s in defn["secs"] if s.get("kind") != "anomalie"]
        i = st.selectbox("Sezione", range(len(cand)), format_func=lambda i: cand[i]["title"], key=f"ds_{key}")
        n = len((rows_for_delete or {}).get(cand[i]["id"], [])) if rows_for_delete is not None else len(cand[i].get("rows", []))
        st.caption(f"Contiene {n} righe, che verranno eliminate." if n else "La sezione è vuota.")
        if st.checkbox("Confermo l’eliminazione", key=f"dsc_{key}") and st.button("Elimina", key=f"dsb_{key}"):
            defn["secs"] = [s for s in defn["secs"] if s["id"] != cand[i]["id"]]
            ss[f"delsec_{key}"] = cand[i]["id"]
            return True
    return False


def editor_colonne(sec: dict, key: str) -> bool:
    df = pd.DataFrame([{"k": c["k"], "Etichetta": c["l"], "Tipo": TIPI_LBL.get(M.tipo_key(c), "Testo"),
                        "Opzioni (separate da virgola)": ", ".join(c["opts"]) if isinstance(c.get("opts"), list) else (c.get("opts") or ""),
                        "Collaudatore": M.RUOLI.get(c.get("role", ""), "") if c["t"] == "coll" else None,
                        "Conta nel riepilogo": bool(c.get("check")), "Risultato di campo": bool(c.get("f"))}
                       for c in sec["cols"]])
    st.caption("“Conta nel riepilogo”: la colonna è una verifica e finisce nelle percentuali e nell’esito. "
               "“Risultato di campo”: viene svuotata quando si duplica il collaudo. Per l’ordine, trascina non è possibile: "
               "elimina e riaggiungi oppure usa l’ordine delle righe.")
    with st.form(f"cols_{key}"):
        ed = st.data_editor(df, hide_index=True, use_container_width=True, num_rows="dynamic", key=f"colsed_{key}",
                            column_order=["Etichetta", "Tipo", "Opzioni (separate da virgola)", "Collaudatore",
                                          "Conta nel riepilogo", "Risultato di campo"],
                            column_config={"Tipo": st.column_config.SelectboxColumn(options=list(TIPI_LBL.values()), required=True),
                                           "Collaudatore": st.column_config.SelectboxColumn(options=list(M.RUOLI.values())),
                                           "Conta nel riepilogo": st.column_config.CheckboxColumn(),
                                           "Risultato di campo": st.column_config.CheckboxColumn()})
        keys = [c["k"] for c in sec["cols"]]
        kc = st.selectbox("Colonna che identifica la riga (serve per riepilogo e importazione)", keys,
                          index=keys.index(sec.get("key")) if sec.get("key") in keys else 0,
                          format_func=lambda k: next(c["l"] for c in sec["cols"] if c["k"] == k))
        uopts = [""] + [c["k"] for c in sec["cols"] if c.get("calc") == "usato" or c["t"] == "sino"]
        uc = st.selectbox("Colonna “Usato” (le righe con No non contano)", uopts,
                          index=uopts.index(sec.get("usato", "")) if sec.get("usato", "") in uopts else 0,
                          format_func=lambda k: "Nessuna" if not k else next(c["l"] for c in sec["cols"] if c["k"] == k))
        if st.form_submit_button("Salva colonne", type="primary"):
            old = {c["k"]: c for c in sec["cols"]}
            used, new = set(), []
            for _, r in ed.iterrows():
                lab = str(r.get("Etichetta") or "").strip()
                if not lab:
                    continue
                k = r.get("k") if isinstance(r.get("k"), str) and r.get("k") in old else None
                if not k:
                    k = M.slug(lab)
                    base, i = k, 2
                    while k in used or k in old:
                        k = f"{base}{i}"
                        i += 1
                used.add(k)
                c = copy.deepcopy(old.get(k, {"k": k}))
                c["l"] = lab
                tk = TIPI_INV.get(r.get("Tipo"), "t")
                if tk.startswith("calc:"):
                    c["t"], c["calc"] = "calc", tk[5:]
                else:
                    c["t"] = tk
                    c.pop("calc", None)
                if c["t"] == "list":
                    ov = str(r.get("Opzioni (separate da virgola)") or "").strip()
                    c["opts"] = ov if ov.startswith("@") else [x.strip() for x in ov.split(",") if x.strip()]
                else:
                    c.pop("opts", None)
                if c["t"] == "coll":
                    c["role"] = RUOLI_INV.get(r.get("Collaudatore"), c.get("role", "el"))
                c["check"] = bool(r.get("Conta nel riepilogo"))
                c["f"] = bool(r.get("Risultato di campo"))
                new.append(c)
            if not new:
                st.error("La sezione deve avere almeno una colonna.")
                return False
            sec["cols"] = new
            ks = [c["k"] for c in new]
            sec["key"] = kc if kc in ks else ks[0]
            if uc and uc in ks:
                sec["usato"] = uc
            else:
                sec.pop("usato", None)
            return True
    return False


def editor_copertina(defn: dict, key: str) -> bool:
    recs = []
    for g in defn["cop"]:
        for f in g["fields"]:
            recs.append({"k": f["k"], "Gruppo": g["title"], "Etichetta": f["l"],
                         "Tipo": {"t": "Testo", "list": "Elenco", "date": "Data"}.get(f["t"], "Testo"),
                         "Opzioni (separate da virgola)": ", ".join(f.get("opts") or [])})
    st.caption("Commessa, cliente, macchina, tipo, norma, collaudatori, safety e responsabili sono usati in automatico "
               "dalle altre pagine: rinominali pure, ma non eliminarli.")
    with st.form(f"cop_{key}"):
        ed = st.data_editor(pd.DataFrame(recs), hide_index=True, use_container_width=True, num_rows="dynamic",
                            key=f"coped_{key}", column_order=["Gruppo", "Etichetta", "Tipo", "Opzioni (separate da virgola)"],
                            column_config={"Tipo": st.column_config.SelectboxColumn(options=["Testo", "Elenco", "Data"], required=True)})
        if st.form_submit_button("Salva campi copertina", type="primary"):
            old_g = {g["title"]: g for g in defn["cop"]}
            groups, used = {}, set()
            for _, r in ed.iterrows():
                lab = str(r.get("Etichetta") or "").strip()
                gt = str(r.get("Gruppo") or "Altro").strip() or "Altro"
                if not lab:
                    continue
                k = r.get("k") if isinstance(r.get("k"), str) and r.get("k") else "f_" + M.slug(lab)
                base, i = k, 2
                while k in used:
                    k = f"{base}{i}"
                    i += 1
                used.add(k)
                t = {"Testo": "t", "Elenco": "list", "Data": "date"}.get(r.get("Tipo"), "t")
                f = {"k": k, "l": lab, "t": t}
                if t == "list":
                    f["opts"] = [x.strip() for x in str(r.get("Opzioni (separate da virgola)") or "").split(",") if x.strip()]
                if gt not in groups:
                    og = old_g.get(gt, {})
                    groups[gt] = {"id": og.get("id", M.rid()), "title": gt, "xl": og.get("xl", gt.upper()), "fields": []}
                groups[gt]["fields"].append(f)
            defn["cop"] = list(groups.values())
            return True
    return False


def editor_catalogo(defn: dict, key: str) -> bool:
    cat = defn.get("catalog") or {}
    st.caption("Codici proposti per le schede I/O. Una riga per tipologia: TIPOLOGIA: codice, codice, …")
    with st.form(f"cat_{key}"):
        t = st.text_area("Catalogo", value="\n".join(f"{k}: {', '.join(v)}" for k, v in cat.items()), height=260,
                         label_visibility="collapsed")
        if st.form_submit_button("Salva catalogo", type="primary"):
            o = {}
            for line in t.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    o[k.strip()] = [x.strip() for x in v.split(",") if x.strip()]
            defn["catalog"] = o
            return True
    return False


def page_struttura_collaudo(cid, main, rows):
    st.subheader("Struttura scheda")
    if RO:
        st.info("Hai accesso in sola lettura: la struttura della scheda la modificano le aree " + ", ".join(AREE_SCRITTURA) + ".")
        return
    st.caption("Le modifiche valgono solo per questo collaudo. Per cambiare i collaudi futuri modifica il modello.")
    defn = main["def"]
    key = f"c_{cid}_{int((main.get('updated_at') or 0) * 1000)}"
    t1, t2, t3, t4 = st.tabs(["Sezioni", "Colonne di una sezione", "Campi copertina", "Catalogo schede I/O"])
    with t1:
        if editor_sezioni(defn, key, rows):
            gone = ss.pop(f"delsec_{key}", None)
            if gone:
                db.sostituisci_sezione(cid, gone, [])
            for s in defn["secs"]:
                s.pop("rows", None)
            db.salva_main(cid, main)
            flash("Sezioni aggiornate.")
            st.rerun()
    with t2:
        secs = defn["secs"]
        ids = [s["id"] for s in secs]
        cur = ss.get(f"selsec_{key}")
        sid = st.selectbox("Sezione", ids, index=ids.index(cur) if cur in ids else 0,
                           format_func=lambda i: next(s["title"] for s in secs if s["id"] == i), key=f"selsec_c_{cid}")
        sec = next(s for s in secs if s["id"] == sid)
        if editor_colonne(sec, f"{key}_{sid}"):
            db.salva_main(cid, main)
            ss.edver[f"{cid}|{sid}"] = ss.edver.get(f"{cid}|{sid}", 0) + 1
            flash("Colonne aggiornate.")
            st.rerun()
    with t3:
        if editor_copertina(defn, key):
            db.salva_main(cid, main)
            flash("Campi della copertina aggiornati.")
            st.rerun()
    with t4:
        if editor_catalogo(defn, key):
            db.salva_main(cid, main)
            flash("Catalogo aggiornato.")
            st.rerun()


# =================================================================== modelli
def page_modelli():
    st.subheader("🧩 Modelli")
    st.markdown('<div class="hint">Un modello è la scheda vuota da cui parte ogni collaudo: sezioni, colonne, righe '
                'predefinite e campi della copertina. Lo standard v003 non si modifica: duplicalo per creare varianti '
                '(forno, spirale, trasporti…).</div>', unsafe_allow_html=True)
    show_flash()
    for m in all_models():
        with st.container(border=True):
            c = st.columns([5, 1, 1, 1])
            c[0].markdown(f"**{esc(m['name'])}**  \n<span class='hint'>{esc(m.get('desc', ''))} "
                          f"{len(m['secs'])} sezioni.</span>", unsafe_allow_html=True)
            if RO:
                continue
            if c[1].button("Duplica", key=f"md_{m['id']}", use_container_width=True):
                n = copy.deepcopy(m)
                n.update(id=M.rid(), name=m["name"] + " (copia)",
                         desc="Variante del modello standard." if m.get("builtin") else m.get("desc", ""))
                n.pop("builtin", None)
                db.salva_modello(n)
                nav(p="modello", m=n["id"])
            if not m.get("builtin"):
                if c[2].button("Modifica", key=f"me_{m['id']}", use_container_width=True):
                    nav(p="modello", m=m["id"])
                with c[3].popover("Elimina", use_container_width=True):
                    st.write("I collaudi già creati da questo modello non cambiano.")
                    if st.button("Elimina modello", key=f"mx_{m['id']}", type="primary"):
                        db.elimina_modello(m["id"])
                        flash("Modello eliminato.")
                        st.rerun()


def page_modello(mid: str):
    if RO:
        nav(p="modelli")
    m = next((x for x in db.modelli() if x["id"] == mid), None)
    if not m:
        flash("Modello non trovato.", "error")
        nav(p="modelli")
    if st.button("← Modelli"):
        nav(p="modelli")
    st.subheader(f"🧩 Modello: {m['name']}")
    show_flash()
    key = f"m_{mid}_{ss.get('mver_' + mid, 0)}"

    def salva(msg):
        db.salva_modello(m)
        ss["mver_" + mid] = ss.get("mver_" + mid, 0) + 1
        flash(msg)
        st.rerun()

    with st.form(f"mhead_{key}"):
        c = st.columns([2, 4])
        nome = c[0].text_input("Nome del modello", value=m["name"])
        desc = c[1].text_input("Descrizione", value=m.get("desc", ""))
        if st.form_submit_button("Salva nome e descrizione"):
            m["name"], m["desc"] = nome.strip() or m["name"], desc.strip()
            salva("Modello aggiornato.")
    t1, t2, t3, t4 = st.tabs(["Sezioni", "Colonne e righe predefinite", "Campi copertina", "Catalogo schede I/O"])
    with t1:
        if editor_sezioni(m, key):
            ss.pop(f"delsec_{key}", None)
            salva("Sezioni aggiornate.")
    with t2:
        ids = [s["id"] for s in m["secs"]]
        cur = ss.get(f"selsec_{key}")
        sid = st.selectbox("Sezione", ids, index=ids.index(cur) if cur in ids else 0,
                           format_func=lambda i: next(s["title"] for s in m["secs"] if s["id"] == i), key=f"selsec_m_{mid}")
        sec = next(s for s in m["secs"] if s["id"] == sid)
        st.markdown("##### Colonne")
        if editor_colonne(sec, f"{key}_{sid}"):
            salva("Colonne aggiornate.")
        st.markdown("##### Righe predefinite")
        st.caption("Queste righe vengono copiate in ogni nuovo collaudo creato da questo modello.")
        ctx = K.ctx_vuoto({"secs": m["secs"], "cop": m["cop"], "catalog": m.get("catalog") or {}})
        rows = sec.setdefault("rows", [])
        df = build_df(sec, rows, ctx).drop(columns=["●"])
        cfg = col_config(sec, rows, ctx)
        cfg.pop("●", None)
        with st.form(f"mrows_{key}_{sid}"):
            ed = st.data_editor(df, hide_index=True, use_container_width=True, num_rows="dynamic", column_config=cfg,
                                key=f"mrowsed_{key}_{sid}", height=min(560, 40 + 35 * (len(df) + 1)))
            if st.form_submit_button("Salva righe predefinite", type="primary"):
                by_id = {r["_id"]: r for r in rows}
                out = []
                for idx, rec in ed.iterrows():
                    r = by_id.get(idx) if isinstance(idx, str) else None
                    r = r if r is not None else {"_id": M.rid()}
                    for c in sec["cols"]:
                        if is_readonly(c):
                            continue
                        nv = _from_state(c, rec.get(c["k"]))
                        if isinstance(nv, pd.Timestamp):
                            nv = nv.date().isoformat()
                        cur_v = K.cell_val(sec, c, r, ctx)
                        if c["t"] == "date":
                            cur_v = cur_v or ""
                        if str(nv) != (K.fmt_num(cur_v) if isinstance(cur_v, (int, float)) else str(cur_v)):
                            K.set_cell(sec, r, c["k"], nv, ctx, "model")
                    if len(r) > 1:
                        out.append(r)
                sec["rows"] = out
                salva("Righe predefinite aggiornate.")
        with st.expander("Incolla righe da Excel"):
            txt = st.text_area("Righe copiate da Excel (colonne nello stesso ordine della tabella)", key=f"mpt_{key}_{sid}")
            if st.button("Aggiungi", key=f"mpb_{key}_{sid}") and txt.strip():
                editable = [c for c in sec["cols"] if not is_readonly(c)]
                for line in txt.replace("\r", "").split("\n"):
                    if not line.strip():
                        continue
                    r = {"_id": M.rid()}
                    for c, v in zip(editable, line.split("\t")):
                        if v.strip():
                            K.set_cell(sec, r, c["k"], v, ctx, "model")
                    rows.append(r)
                salva("Righe aggiunte.")
    with t3:
        if editor_copertina(m, key):
            salva("Campi della copertina aggiornati.")
    with t4:
        if editor_catalogo(m, key):
            salva("Catalogo aggiornato.")


# =================================================================== impostazioni
def page_archivio():
    st.subheader("💾 Archivio e backup")
    show_flash()
    if db.kind == "turso":
        st.success(f"Archivio su Turso: `{db.descr}`")
    else:
        st.info(f"Archivio locale: `{db.descr}`. Su Streamlit Cloud questo file si perde a ogni riavvio: "
                "configura [turso] url e token nei Secrets.")
    st.markdown("#### Collegamento con Ordini")
    if not ORDINI_DB[0]:
        st.warning("Non collegato: manca la sezione `[ordini]` (url e token) nei Secrets, quindi le schede non si "
                   "compilano dalla lista utenze.")
    else:
        try:
            n = len(liste_ordini(*ORDINI_DB))
            st.success(f"Collegato all'archivio di Ordini: {n} liste utenze con i dati per le schede."
                       if n else "Collegato, ma in Ordini non ci sono ancora liste utenze con i dati per le schede: "
                       "ricarica la lista in *Ordine da lista utenze* con la versione aggiornata di Ordini.")
        except DBError as e:
            st.error(f"Collegamento con Ordini non riuscito: {e}")
    st.markdown("#### Backup")
    st.caption("Copia completa di collaudi, righe e modelli in un file SQLite (.db), da conservare o da ricaricare qui.")
    if st.button("Prepara backup"):
        ss["_backup"] = db.backup_bytes()
    if ss.get("_backup"):
        st.download_button("Scarica backup", ss["_backup"], file_name=f"collaudi_backup_{dt.date.today():%Y%m%d}.db",
                           mime="application/octet-stream")
    if RO:
        return
    st.markdown("#### Ripristino / importazione")
    st.caption("Carica un backup .db di questa app (per esempio per spostare i collaudi fatti in locale su Turso). "
               "I record con lo stesso identificativo vengono aggiornati, gli altri aggiunti.")
    up = st.file_uploader("Backup .db", type=["db", "sqlite"], key="restore")
    svuota = st.checkbox("Sostituisci tutto: cancella prima collaudi e modelli presenti nell'archivio")
    conferma = st.checkbox("Confermo il ripristino") if svuota else True
    if up and st.button("Carica backup", type="primary", disabled=not conferma):
        n = db.ripristina(up.getvalue(), svuota=svuota)
        flash(f"Backup caricato: {n['collaudi']} collaudi, {n['righe']} righe, {n['modelli']} modelli.")
        st.rerun()


# =================================================================== router
def main():
    qp = st.query_params
    sincronizza_ordini()
    cid = qp.get("c")
    if cid:
        page_collaudo(cid, qp.get("s") or "cop")
        return
    testata_menu()
    intestazione()
    pages = {"commesse": "📊 Commesse", "nuovo": "➕ Nuova scheda", "modelli": "🧩 Modelli", "archivio": "💾 Archivio e backup"}
    if RO:
        pages.pop("nuovo")
    p = qp.get("p") or "commesse"
    cur = "modelli" if p == "modello" else p if p in pages else "commesse"
    S.titolo_menu(st.sidebar, "Collaudi")
    for k, l in pages.items():
        if S.voce_menu(st.sidebar, l, k, k == cur) and k != cur:
            nav(p=k)
    if p == "nuovo":
        page_nuovo()
    elif p == "modelli":
        page_modelli()
    elif p == "modello":
        page_modello(qp.get("m") or "")
    elif p == "archivio":
        page_archivio()
    else:
        page_commesse()


try:
    main()
except DBError as e:
    st.error(f"Errore dell'archivio: {e}")
    if st.button("Riprova"):
        st.rerun()
