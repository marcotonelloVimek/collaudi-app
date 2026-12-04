"""Modello standard della scheda di collaudo (ricavato da Modulo_Collaudo_STD_v003)."""
from __future__ import annotations

import copy
import json
import re
import unicodedata
import uuid
from pathlib import Path

ESITO = ["OK", "Accettabile", "NOK", "N.A.", "Da fare"]
ESITO2 = ["OK", "NOK", "N.A.", "Da fare"]
DONE = {"OK", "Accettabile", "NOK", "N.A."}

LISTE = {
    "area": ["Elettrico", "Meccanico", "Software"],
    "marca": ["Siemens", "Crevis"],
    "tipologia": ["DI", "DO", "SI", "SO", "AnaIn", "AnaOut", "SafeAnaIn", "IM"],
    "stazione": ["CPU principale", "Decentrata 1", "Decentrata 2", "Decentrata 3"],
    "sens_eval": ["1oo1 evaluation", "1oo2 evaluation, equivalent",
                  "1oo2 evaluation, non-equivalent", "Safety mat evaluation"],
    "ack": ["Manuale", "Automatico"],
    "abilita": ["Attivato", "Disattivato"],
    "segnale": ["0-10V", "4-20mA", "0-20mA", "±10V", "PT100", "Termocoppia", "Altro"],
    "gravita": ["Bloccante", "Maggiore", "Minore", "Osservazione"],
    "tipo": ["FAT", "SAT", "FAT + SAT"],
    "norma": ["CE", "UL", "Altro"],
    "finale": ["COLLAUDO POSITIVO", "COLLAUDO CON RISERVE", "COLLAUDO NEGATIVO"],
}

# tipo colonna -> etichetta mostrata nell'editor della struttura
TIPI_COLONNA = {
    "t": "Testo",
    "num": "Numero",
    "mis": "Valore misurato",
    "esito": "Esito (OK / Acc. / NOK / N.A. / Da fare)",
    "esito2": "Esito semplice (OK / NOK / N.A. / Da fare)",
    "list": "Elenco a scelta",
    "sino": "Si / No",
    "date": "Data",
    "coll": "Collaudatore (automatico)",
    "calc:elettrico": "Esito da limiti Min/Max",
    "calc:fusibili": "Esito fusibili (ΔV)",
    "calc:motori": "Esito corrente motori",
    "calc:dir": "Direzione IN/OUT da indirizzo",
    "calc:usato": "Usato (Free_ / Spare = No)",
    "calc:stato": "Stato anomalia",
}
RUOLI = {"el": "Elettrico", "mec": "Meccanico", "sw": "Software", "area": "Secondo colonna Area"}


def rid() -> str:
    return uuid.uuid4().hex[:12]


def slug(s: str) -> str:
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s[:24] or "col"


def tipo_key(c: dict) -> str:
    return "calc:" + c.get("calc", "usato") if c["t"] == "calc" else c["t"]


def C(k, l, t="t", **o) -> dict:
    c = {"k": k, "l": l, "t": t}
    c.update(o)
    return c


def norm_col(c: dict) -> dict:
    if c["t"] == "calc" and not c.get("calc"):
        c["calc"] = "usato"
    if "check" not in c:
        c["check"] = c["t"] in ("esito", "esito2") or (
            c["t"] == "calc" and c.get("calc") in ("elettrico", "fusibili", "motori"))
    if "f" not in c:  # risultato di campo: si svuota quando si duplica il collaudo
        c["f"] = c["t"] in ("esito", "esito2", "mis", "date", "coll") or c["k"] in ("note", "data")
    return c


def _note():
    return C("note", "Note", f=True)


def _data():
    return C("data", "Data", "date")


def _seed():
    p = Path(__file__).with_name("seed.json")
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {"catalogo": {}, "checklist": [], "funzionali": []}


def _righe_elettrico():
    def pct(ref, p, **o):
        o.update(_ref=ref, _pct=p)
        return o

    el = [
        pct("V_TRI", [5, 5, 10, 10], gruppo="Alimentazione principale", punto="L1-L2", um="Vac", note="Tester tra L1-L2 sul sezionatore generale."),
        pct("V_TRI", [5, 5, 10, 10], gruppo="Alimentazione principale", punto="L2-L3", um="Vac", note="Tester tra L2-L3 sul sezionatore generale."),
        pct("V_TRI", [5, 5, 10, 10], gruppo="Alimentazione principale", punto="L3-L1", um="Vac", note="Tester tra L3-L1 sul sezionatore generale."),
        pct("V_LN", [5, 5, 10, 10], gruppo="Alimentazione principale", punto="L1-N", um="Vac", note="Tester tra fase e neutro."),
        pct("FREQ", [1, 1, 5, 5], gruppo="Alimentazione principale", punto="Frequenza rete", um="Hz", note="Tester in modalità Hz, puntali su due fasi."),
        dict(gruppo="Alimentazione principale", punto="Senso ciclico fasi", um="-", nom="Destro", note='Indicatore sequenza fasi. Scrivere OK / NOK in "Misurato".'),
        dict(gruppo="Messa a terra (EN 60204-1 §18.2)", punto="Continuità PE quadro", um="Ω", nom="≤ 0,1", minok=0, maxok=0.1, minacc=0, maxacc=0.5, note="Quadro spento. Ohmetro tra barra PE e carcassa quadro."),
        dict(gruppo="Messa a terra (EN 60204-1 §18.2)", punto="Continuità PE - carpenteria", um="Ω", nom="≤ 0,1", minok=0, maxok=0.1, minacc=0, maxacc=0.5, note="Quadro spento. Ohmetro tra barra PE e un punto non verniciato della macchina."),
        dict(gruppo="Messa a terra (EN 60204-1 §18.2)", punto="Collegamento schermature", um="-", nom="Presente", note='Verifica visiva. Scrivere OK / NOK in "Misurato".'),
        dict(gruppo="Prove EN 60204-1", punto="Resistenza di isolamento (500 Vdc)", um="MΩ", nom="≥ 1", minok=1, minacc=1, note="§18.3 - Megaohmetro tra circuiti di potenza e PE, componenti elettronici scollegati."),
        dict(gruppo="Prove EN 60204-1", punto="Tensioni residue dopo 5 s", um="V", nom="≤ 60", minok=0, maxok=60, minacc=0, maxacc=60, note="§18.5 - Misurare su parti accessibili 5 s dopo l'apertura del sezionatore."),
        dict(gruppo="Prove EN 60204-1", punto="Prova di tensione", um="-", nom="Superata", note='§18.4 - Se applicabile. Scrivere OK / NOK / N.A. in "Misurato".'),
        dict(gruppo="Linee 24 Vdc", punto="24 Vdc a vuoto", um="Vdc", nom=24, minok=24.5, maxok=25.5, minacc=24.5, maxacc=25.5, note="Regolare il trimmer dell'alimentatore tra 24,5 e 25,5 V."),
        dict(gruppo="Linee 24 Vdc", punto="24 Vdc sotto carico", um="Vdc", nom="≥ 22,5", minok=22.5, maxok=28.8, minacc=22.5, maxacc=28.8, note="Misurare all'utenza più lontana con macchina in marcia."),
    ]
    for p in ["Alimentazione PLC", "Alimentazione HMI", "Alimentazione I/O", "Circuito sicurezza"]:
        el.append(pct(None, [5, 5, 10, 10], gruppo="Alimentatori e tensioni ausiliarie", punto=p, um="Vdc", nom=24, note="Tester ai morsetti di alimentazione dell'utenza."))
    el += [
        pct("V_AUX", [10, 10, 10, 10], gruppo="Alimentatori e tensioni ausiliarie", punto="Ventilazione quadro", um="Vac", note="Tester ai morsetti del ventilatore."),
        pct("V_AUX", [5, 5, 10, 10], gruppo="Linee ausiliarie", punto="L-N a vuoto", um="Vac", note="Tester a valle del trasformatore/interruttore ausiliari."),
        pct("V_AUX", [5, 5, 10, 10], gruppo="Linee ausiliarie", punto="L-N sotto carico", um="Vac", note="Come sopra, con utenze ausiliarie accese."),
    ]
    for p in ["L1-L2", "L2-L3", "L3-L1"]:
        el.append(pct("V_TRI", [3, 3, 10, 10], gruppo="Linee trifase", punto=p + " a vuoto", um="Vac", note="A valle dell'interruttore di linea, utenze ferme."))
    for p in ["L1-L2", "L2-L3", "L3-L1"]:
        el.append(pct("V_TRI", [5, 3, 10, 10], gruppo="Linee trifase", punto=p + " sotto carico", um="Vac", note="Come sopra, con utenze in marcia (caduta max 5%)."))
    for r in el:
        if r.get("_ref") is None:
            r.pop("_ref", None)
    return el


def modello_standard() -> dict:
    sd = _seed()
    L = LISTE

    def sec(id_, code, title, sheet, key, cols, **o):
        s = {"id": id_, "code": code, "title": title, "sheet": sheet, "key": key,
             "cols": [norm_col(c) for c in cols], "rows": []}
        s.update(o)
        return s

    secs = [
        sec("checklist", "01", "Checklist preliminare", "01_Checklist", "descr",
            [C("area", "Area", "list", opts=L["area"]), C("cat", "Categoria"), C("descr", "Descrizione"),
             C("esito", "Esito", "esito"), C("coll", "Collaudatore", "coll", role="area"), _data(), _note()],
            rows=copy.deepcopy(sd["checklist"])),
        sec("elettrico", "02", "Collaudo elettrico", "02_Elettrico", "punto",
            [C("gruppo", "Gruppo"), C("punto", "Punto di misura"), C("um", "UM"), C("nom", "Nominale"),
             C("minok", "Min OK", "num"), C("maxok", "Max OK", "num"), C("minacc", "Min Acc", "num"), C("maxacc", "Max Acc", "num"),
             C("mis", "Misurato", "mis"), C("esito", "Esito", "calc", calc="elettrico"),
             C("coll", "Collaudatore", "coll", role="el"), _data(), C("note", "Metodo / Note", f=False)],
            rows=_righe_elettrico()),
        sec("fusibili", "03", "Fusibili e portafusibili", "03_Fusibili", "sigla",
            [C("sigla", "Sigla"), C("utenza", "Utenza protetta"), C("tipo", "Tipo fusibile"),
             C("in_nom", "In nominale A", "num"), C("in_sch", "In schema A", "num"),
             C("serr", "Serraggio", "esito2", check=False), C("dv", "ΔV mV", "mis"),
             C("esito", "Esito", "calc", calc="fusibili"), C("coll", "Collaudatore", "coll", role="el", on=["esito", "serr"]),
             _data(), _note()]),
        sec("motori", "04", "Motori", "04_Motori", "sigla",
            [C("sigla", "Sigla"), C("descr", "Descrizione"), C("prot", "Protezione"), C("codice", "Codice motore"),
             C("vnom", "V nom", "num"), C("inom", "I nom A", "num"), C("tar", "Taratura termica A", "num"),
             C("il1", "I L1 A", "mis"), C("il2", "I L2 A", "mis"), C("il3", "I L3 A", "mis"),
             C("esito_i", "Esito corrente", "calc", calc="motori"), C("senso", "Senso rotazione", "esito2"),
             C("fb", "Feedback PLC", "esito2"), C("coll", "Collaudatore", "coll", role="el"), _data(), _note()]),
        sec("drive", "05", "Inverter / drive", "05_Drive", "sigla",
            [C("sigla", "Sigla"), C("descr", "Descrizione"), C("modello", "Modello / codice"), C("fw", "Firmware"),
             C("valim", "V alim", "num"), C("pinv", "P inverter kW", "num"), C("codmot", "Codice motore"),
             C("vmot", "V mot", "num"), C("hz", "Hz", "num"), C("rpm", "rpm", "num"), C("cosphi", "cos φ", "num"),
             C("imot", "I mot A", "num"), C("pmot", "P mot kW", "num"), C("acc", "Acc s", "num"), C("dec", "Dec s", "num"),
             C("verso", "Verso rotazione", "esito2"), C("ident", "Identif. motore", "esito2"),
             C("safety", "Test accett. safety", "esito2"), C("coll", "Collaudatore", "coll", role="sw"), _data(), _note()]),
        sec("schede", "06", "Schede I/O", "06_Schede_IO", "sigla",
            [C("stazione", "Stazione", "list", opts=L["stazione"]), C("sigla", "Sigla"),
             C("marca", "Marca", "list", opts=L["marca"]), C("tipologia", "Tipologia", "list", opts=L["tipologia"]),
             C("codice", "Codice produttore", catalog="tipologia"), C("range", "Range indirizzi"),
             C("g24", "Nuovo gruppo potenziale 24V", "sino"), C("esito", "Esito", "esito2"),
             C("coll", "Collaudatore", "coll", role="sw"), _note()]),
        sec("safetyin", "07", "Safety - ingressi (F-DI)", "07_Safety_IN", "scheda",
            [C("stazione", "Stazione", "list", opts=L["stazione"]), C("scheda", "Scheda"), C("canale", "Canale"),
             C("indirizzo", "Indirizzo"), C("sensore", "Sensore / zona protetta"),
             C("eval", "Sensor evaluation", "list", opts=L["sens_eval"]), C("supply", "Sensor supply"),
             C("discr", "Discrepancy ms", "num"), C("tpulse", "Test pulse", "sino"),
             C("ack", "Acknowledge", "list", opts=L["ack"]), C("esito", "Esito", "esito2"),
             C("coll", "Collaudatore", "coll", role="sw"), _data(), _note()]),
        sec("safetyout", "08", "Safety - uscite (F-DQ)", "08_Safety_OUT", "scheda",
            [C("stazione", "Stazione", "list", opts=L["stazione"]), C("scheda", "Scheda"), C("canale", "Canale"),
             C("indirizzo", "Indirizzo"), C("attivato", "Attivato", "sino"), C("readback", "Max readback ms", "num"),
             C("wire", "Wire break", "sino"), C("dark", "Dark test", "sino"), C("light", "Light test", "sino"),
             C("utenza", "Utenza comandata"), C("esito", "Esito", "esito2"),
             C("coll", "Collaudatore", "coll", role="sw"), _data(), _note()]),
        sec("sicin", "09", "Circuiti sicurezza - dispositivi", "09_Sicurezze_IN", "indirizzo",
            [C("indirizzo", "Indirizzo"), C("sigla", "Sigla"), C("descr", "Descrizione"), C("pos", "Posizione"),
             C("zona", "Zona controllata"), C("arresto", "Arresto potenza zone"),
             C("hmi", "Segnalazione HMI", "esito2"), C("hw", "Verifica HW", "esito2"), C("sw", "Verifica SW", "esito2"),
             C("coll", "Collaudatore", "coll", role="sw"), _data(), _note()]),
        sec("sicout", "10", "Circuiti sicurezza - sganci", "10_Sicurezze_OUT", "indirizzo",
            [C("indirizzo", "Indirizzo"), C("sigla", "Sigla"), C("elemento", "Elemento comandato"),
             C("zona", "Zona controllata"), C("ind_fb", "Indirizzo feedback"),
             C("timp", "Test impulsi", "list", opts=L["abilita"]), C("discr", "Discrepanza ms", "num"),
             C("sgancio", "Verifica sgancio", "esito2"), C("coll", "Collaudatore", "coll", role="sw"), _data(), _note()]),
        sec("io", "11", "I/O digitali", "11_IO_Digitali", "nome",
            [C("indirizzo", "Indirizzo"), C("dir", "Dir", "calc", calc="dir"), C("nome", "Nome"),
             C("descr", "Descrizione"), C("zona", "Zona"), C("usato", "Usato", "calc", calc="usato"),
             C("hw", "Verifica HW", "esito2"), C("sw", "Verifica SW", "esito2"),
             C("coll_hw", "Collaudatore HW", "coll", role="el", on=["hw"]),
             C("coll_sw", "Collaudatore SW", "coll", role="sw", on=["sw"]), _data(), _note()],
            usato="usato"),
        sec("ai", "12", "Ingressi analogici", "12_Analogici_IN", "nome",
            [C("indirizzo", "Indirizzo"), C("nome", "Nome"), C("descr", "Descrizione"),
             C("segnale", "Tipo segnale", "list", opts=L["segnale"]), C("scala", "Campo scala"),
             C("usato", "Usato", "calc", calc="usato"), C("rottura", "Rottura cavo", "esito"),
             C("corto", "Corto circuito", "esito"), C("lin", "Linearità", "esito"), C("hmi", "Valore HMI", "esito"),
             C("coll_hw", "Collaudatore HW", "coll", role="el", on=["rottura", "corto"]),
             C("coll_sw", "Collaudatore SW", "coll", role="sw", on=["lin", "hmi"]), _data(), _note()],
            usato="usato"),
        sec("ao", "13", "Uscite analogiche", "13_Analogici_OUT", "nome",
            [C("indirizzo", "Indirizzo"), C("nome", "Nome"), C("descr", "Descrizione"),
             C("segnale", "Tipo segnale", "list", opts=L["segnale"]), C("usato", "Usato", "calc", calc="usato"),
             C("corsa", "Tempo corsa", "esito"), C("ist", "Isteresi", "esito"), C("blocco", "Blocco attuatore", "esito"),
             C("zero", "Zero", "esito"), C("coll_hw", "Collaudatore HW", "coll", role="el"),
             C("coll_sw", "Collaudatore SW", "coll", role="sw"), _data(), _note()],
            usato="usato"),
        sec("tel", "14", "Telegrammi inverter (PROFINET)", "14_Telegrammi", "drive",
            [C("drive", "Drive"), C("tel", "Telegramma"), C("ind_in", "Indirizzo IN"), C("es_in", "Esito IN", "esito2"),
             C("ind_out", "Indirizzo OUT"), C("es_out", "Esito OUT", "esito2"),
             C("coll", "Collaudatore", "coll", role="sw"), _data(), _note()]),
        sec("funz", "15", "Prove funzionali e prestazioni", "15_Funzionali", "controllo",
            [C("area", "Area", "list", opts=L["area"]), C("gruppo", "Gruppo"), C("controllo", "Controllo"),
             C("rich", "Valore richiesto"), C("ril", "Valore rilevato", "mis"), C("esito", "Esito", "esito"),
             C("coll", "Collaudatore", "coll", role="area"), _data(), _note()],
            rows=copy.deepcopy(sd["funzionali"])),
        sec("anomalie", "16", "Anomalie / punch list", "16_Anomalie", "descr",
            [C("n", "N.", "num"), C("data_ap", "Data apertura", "date"), C("sezione", "Sezione", "list", opts="@sezioni"),
             C("rif", "Riferimento"), C("descr", "Descrizione", f=True), C("gravita", "Gravità", "list", opts=L["gravita"], f=True),
             C("resp", "Responsabile", f=True), C("azione", "Azione correttiva", f=True),
             C("data_ch", "Data chiusura", "date"), C("stato", "Stato", "calc", calc="stato")],
            kind="anomalie"),
    ]
    for s in secs:
        s["rows"] = [dict(_id=rid(), **r) for r in s["rows"]]

    cop = [
        {"id": "commessa", "title": "Dati commessa", "xl": "DATI COMMESSA", "fields": [
            C("commessa", "Commessa"), C("cliente", "Cliente"), C("macchina", "Tipologia macchina"),
            C("luogo", "Luogo collaudo"), C("tipo", "Tipo collaudo", "list", opts=L["tipo"]),
            C("norma", "Norma di riferimento", "list", opts=L["norma"]),
            C("data_inizio", "Data inizio collaudo", "date"), C("data_fine", "Data fine collaudo", "date")]},
        {"id": "coll", "title": "Collaudatori", "xl": "COLLAUDATORI", "fields": [
            C("coll_el", "Collaudatore elettrico"), C("coll_mec", "Collaudatore meccanico"), C("coll_sw", "Collaudatore software")]},
        {"id": "plc", "title": "PLC", "xl": "PLC", "fields": [
            C("plc_nome", "Nome"), C("plc_marca", "Marca"), C("plc_modello", "Modello"), C("plc_codice", "Codice produttore"),
            C("plc_fw", "Versione firmware"), C("plc_ip", "Indirizzo IP"), C("plc_mask", "Subnet mask")]},
        {"id": "hmi", "title": "HMI", "xl": "HMI", "fields": [
            C("hmi_nome", "Nome"), C("hmi_marca", "Marca"), C("hmi_modello", "Modello"), C("hmi_codice", "Codice produttore"),
            C("hmi_fw", "Versione firmware"), C("hmi_ip", "Indirizzo IP"), C("hmi_mask", "Subnet mask")]},
        {"id": "tele", "title": "Teleassistenza", "xl": "TELEASSISTENZA", "fields": [
            C("tele_nome", "Nome"), C("tele_marca", "Marca"), C("tele_modello", "Modello"), C("tele_sn", "S/N"),
            C("tele_fw", "Versione firmware"), C("tele_vpn", "Chiave attivazione VPN")]},
        {"id": "telenet", "title": "Teleassistenza - rete", "xl": "TELEASSISTENZA - RETE", "fields": [
            C("ip_lan", "Indirizzo IP - LAN"), C("mask_lan", "Subnet mask - LAN"), C("ip_wan", "Indirizzo IP - WAN"),
            C("mask_wan", "Subnet mask - WAN"), C("mac_lan", "MAC LAN"), C("mac_wan", "MAC WAN"), C("mac_wifi", "MAC WiFi")]},
        {"id": "safety", "title": "Safety (TIA Portal - Safety Administration)", "xl": "SAFETY", "fields": [
            C("f_sn", "Serial number CPU"), C("f_sig", "Collective F-Signature"),
            C("f_sw", "Collective F-SW Signature"), C("f_hw", "Collective F-HW Signature")]},
        {"id": "part", "title": "Partecipanti al collaudo", "xl": "PARTECIPANTI AL COLLAUDO", "fields": [
            C("resp_prog", "Responsabile progetto"), C("prog_mecc", "Progettista meccanico"),
            C("forn_quadro", "Fornitore quadro elettrico"), C("svil_sw", "Sviluppatore SW"),
            C("resp_fat", "Responsabile FAT"), C("resp_sat", "Responsabile SAT"), C("ref_cliente", "Referente cliente")]},
    ]
    return {"id": "std", "name": "Standard v003", "builtin": True,
            "desc": "Ricavato dal modulo Excel Modulo_Collaudo_STD_v003: 15 sezioni, anomalie ed esito.",
            "catalog": sd["catalogo"], "cop": cop, "secs": secs}


def definizione_da_modello(model: dict) -> dict:
    """Struttura (senza righe) che viene copiata dentro ogni collaudo."""
    secs = []
    for s in model["secs"]:
        x = copy.deepcopy(s)
        x.pop("rows", None)
        secs.append(x)
    return {"cop": copy.deepcopy(model["cop"]), "secs": secs, "catalog": copy.deepcopy(model.get("catalog") or {})}
