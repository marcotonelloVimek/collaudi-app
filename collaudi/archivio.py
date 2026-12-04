"""Archivio dei collaudi: Turso (libSQL, via HTTP) oppure un file SQLite locale.

Su Streamlit Community Cloud il disco non è permanente, quindi i dati vanno su Turso.
In locale, senza credenziali Turso, si usa il file SQLite.
"""
from __future__ import annotations

import base64
import copy
import json
import os
import sqlite3
import tempfile
import threading
import time
from pathlib import Path

from . import calcoli as K
from .modello import definizione_da_modello, rid

COLS = {
    "collaudi": ["id", "commessa", "cliente", "macchina", "tipo", "norma", "luogo", "modello", "def_json", "cop_json",
                 "rete_json", "esito_json", "stats_json", "prop", "finale", "stato", "data_inizio", "data_fine",
                 "created_at", "updated_at"],
    "righe": ["id", "collaudo_id", "sezione", "pos", "data_json", "updated_at"],
    "modelli": ["id", "nome", "descr", "model_json", "updated_at"],
}
SCHEMA = [
    """CREATE TABLE IF NOT EXISTS collaudi(
  id TEXT PRIMARY KEY,
  commessa TEXT, cliente TEXT, macchina TEXT, tipo TEXT, norma TEXT, luogo TEXT, modello TEXT,
  def_json TEXT NOT NULL, cop_json TEXT NOT NULL, rete_json TEXT NOT NULL, esito_json TEXT NOT NULL,
  stats_json TEXT, prop TEXT, finale TEXT, stato TEXT, data_inizio TEXT, data_fine TEXT,
  created_at REAL, updated_at REAL)""",
    """CREATE TABLE IF NOT EXISTS righe(
  id TEXT PRIMARY KEY, collaudo_id TEXT NOT NULL, sezione TEXT NOT NULL, pos REAL NOT NULL,
  data_json TEXT NOT NULL, updated_at REAL)""",
    "CREATE INDEX IF NOT EXISTS ix_righe ON righe(collaudo_id, sezione, pos)",
    """CREATE TABLE IF NOT EXISTS modelli(
  id TEXT PRIMARY KEY, nome TEXT, descr TEXT, model_json TEXT NOT NULL, updated_at REAL)""",
]


class DBError(RuntimeError):
    """Errore dell'archivio, con un messaggio da mostrare all'utente."""


def _j(o) -> str:
    return json.dumps(o, ensure_ascii=False, separators=(",", ":"))


# ====================================================================== motori
class _Locale:
    kind = "locale"

    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.descr = self.path

    def run(self, stmts, tx: bool = False) -> list[list[dict]]:
        c = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        c.row_factory = sqlite3.Row
        try:
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA busy_timeout=30000")
            if tx:
                c.execute("BEGIN IMMEDIATE")
            out = []
            for sql, p in stmts:
                cur = c.execute(sql, tuple(p or ()))
                out.append([dict(r) for r in cur.fetchall()] if cur.description else [])
            if tx:
                c.execute("COMMIT")
            return out
        except sqlite3.Error as e:
            if tx and c.in_transaction:
                c.execute("ROLLBACK")
            raise DBError(f"Errore del database: {e}") from e
        finally:
            c.close()


class _Turso:
    """Client minimo per l'API HTTP di Turso (Hrana v2, /v2/pipeline). Solo dipendenza: requests."""
    kind = "turso"

    def __init__(self, url: str, token: str, timeout: float = 30):
        import requests
        u = url.strip()
        for a, b in (("libsql://", "https://"), ("wss://", "https://"), ("ws://", "http://")):
            if u.startswith(a):
                u = b + u[len(a):]
        if not u.startswith(("http://", "https://")):
            u = "https://" + u
        self.base = u.rstrip("/")
        self.descr = self.base.replace("https://", "")
        self._rq = requests
        self._headers = {"Authorization": f"Bearer {token.strip()}", "Content-Type": "application/json"}
        self._tl = threading.local()  # una sessione HTTP per thread (Streamlit serve ogni utente in un thread)
        self.timeout = timeout

    @property
    def s(self):
        if getattr(self._tl, "s", None) is None:
            self._tl.s = self._rq.Session()
            self._tl.s.headers.update(self._headers)
        return self._tl.s

    @staticmethod
    def _arg(v):
        if v is None:
            return {"type": "null"}
        if isinstance(v, bool):
            return {"type": "integer", "value": str(int(v))}
        if isinstance(v, int):
            return {"type": "integer", "value": str(v)}
        if isinstance(v, float):
            return {"type": "float", "value": v}
        if isinstance(v, (bytes, bytearray)):
            return {"type": "blob", "base64": base64.b64encode(bytes(v)).decode()}
        return {"type": "text", "value": str(v)}

    @staticmethod
    def _val(v):
        t = v.get("type")
        if t == "null":
            return None
        if t == "integer":
            return int(v["value"])
        if t == "float":
            return float(v["value"])
        if t == "blob":
            return base64.b64decode(v.get("base64", ""))
        return v.get("value")

    def _rows(self, res) -> list[dict]:
        if not res:
            return []
        cols = [c.get("name") for c in res.get("cols", [])]
        return [dict(zip(cols, (self._val(x) for x in r))) for r in res.get("rows", [])]

    def _post(self, body, retry: bool):
        for att in range(2 if retry else 1):
            try:
                r = self.s.post(self.base + "/v2/pipeline", data=_j(body), timeout=self.timeout)
            except (self._rq.ConnectionError, self._rq.Timeout) as e:
                if retry and att == 0:
                    time.sleep(0.6)
                    continue
                raise DBError(f"Turso non raggiungibile ({self.descr}): {e}") from e
            if r.status_code in (401, 403):
                raise DBError("Turso ha rifiutato il token: controlla [turso] token nei Secrets dell'app.")
            if r.status_code == 404:
                raise DBError(f"Database Turso non trovato: controlla [turso] url ({self.descr}).")
            if r.status_code >= 500 and retry and att == 0:
                time.sleep(0.6)
                continue
            if r.status_code != 200:
                raise DBError(f"Turso ha risposto {r.status_code}: {r.text[:300]}")
            return r.json()
        raise DBError("Turso non ha risposto.")

    def run(self, stmts, tx: bool = False) -> list[list[dict]]:
        st_ = [{"sql": sql, "args": [self._arg(a) for a in (p or ())]} for sql, p in stmts]
        if not st_:
            return []
        if not tx:
            sola_lettura = all(s["sql"].lstrip().upper().startswith(("SELECT", "CREATE")) for s in st_)
            data = self._post({"requests": [{"type": "execute", "stmt": s} for s in st_] + [{"type": "close"}]},
                              retry=sola_lettura)
            out = []
            for res in data.get("results", [])[:len(st_)]:
                if res.get("type") != "ok":
                    raise DBError("Errore Turso: " + str((res.get("error") or {}).get("message", res)))
                out.append(self._rows(res["response"].get("result")))
            return out
        # transazione: BEGIN, istruzioni (ognuna solo se la precedente è riuscita), COMMIT, ROLLBACK se qualcosa fallisce
        steps = [{"stmt": {"sql": "BEGIN"}}]
        for i, s in enumerate(st_):
            steps.append({"stmt": s, "condition": {"type": "ok", "step": i}})
        n = len(steps)
        steps.append({"stmt": {"sql": "COMMIT"}, "condition": {"type": "ok", "step": n - 1}})
        steps.append({"stmt": {"sql": "ROLLBACK"}, "condition": {"type": "not", "cond": {"type": "ok", "step": n}}})
        data = self._post({"requests": [{"type": "batch", "batch": {"steps": steps}}, {"type": "close"}]}, retry=False)
        res = data.get("results", [{}])[0]
        if res.get("type") != "ok":
            raise DBError("Errore Turso: " + str((res.get("error") or {}).get("message", res)))
        br = res["response"]["result"]
        errs = [e for e in br.get("step_errors", []) if e]
        if errs:
            raise DBError("Salvataggio annullato, nessuna modifica scritta: " + str(errs[0].get("message", errs[0])))
        return [self._rows(r) for r in br.get("step_results", [])[1:n]]


# ====================================================================== archivio
class Archivio:
    def __init__(self, path: str | Path | None = None, turso_url: str | None = None, turso_token: str | None = None):
        if turso_url:
            if not turso_token:
                raise DBError("Manca il token di Turso.")
            self.b = _Turso(turso_url, turso_token)
        else:
            self.b = _Locale(path or "dati/collaudi.db")
        self.kind, self.descr = self.b.kind, self.b.descr
        self.path = self.descr
        self._lock = threading.RLock()
        self.b.run([(s, ()) for s in SCHEMA])

    def _q(self, sql, p=()):
        return self.b.run([(sql, p)])[0]

    def _tx(self, stmts):
        with self._lock:
            return self.b.run(stmts, tx=True)

    # ------------------------------------------------------------ collaudi
    def elenco(self) -> list[dict]:
        rows = self._q("SELECT id,commessa,cliente,macchina,tipo,norma,luogo,modello,stats_json,prop,finale,"
                       "stato,data_inizio,data_fine,created_at,updated_at FROM collaudi")
        for d in rows:
            d["stats"] = json.loads(d.pop("stats_json") or "{}")
            for k in ("commessa", "cliente", "macchina", "tipo", "norma", "luogo", "prop", "finale", "stato",
                      "data_inizio", "data_fine"):
                d[k] = d.get(k) or ""
            d["created_at"] = d.get("created_at") or 0
        return rows

    def esiste_commessa(self, commessa: str, tipo: str, macchina: str = "") -> bool:
        return bool(self._q("SELECT 1 AS x FROM collaudi WHERE commessa=? AND tipo=? AND lower(trim(macchina))=lower(?)",
                            (commessa, tipo, macchina.strip())))

    def _riepilogo_stmt(self, cid, main, rows):
        st = K.all_stats(main, rows)
        cop = main["cop"]
        fin = (main.get("esito") or {}).get("finale", "")
        per = [dict(st["per"][s["id"]], code=s.get("code", ""), title=s["title"]) for s in main["def"]["secs"]
               if s["id"] in st["per"]]
        stats = dict(st["T"], open=st["an"]["open"], blk=st["an"]["blk"], anom=st["an"]["tot"], per=per)
        return ("UPDATE collaudi SET commessa=?,cliente=?,macchina=?,tipo=?,norma=?,luogo=?,stats_json=?,prop=?,"
                "finale=?,stato=?,data_inizio=?,data_fine=? WHERE id=?",
                (cop.get("commessa", ""), cop.get("cliente", ""), cop.get("macchina", ""), cop.get("tipo", ""),
                 cop.get("norma", ""), cop.get("luogo", ""), _j(stats), st["prop"], fin,
                 K.stato_collaudo(st["T"], fin), cop.get("data_inizio", ""), cop.get("data_fine", ""), cid))

    def crea(self, model: dict, cop: dict, rows_override: dict | None = None, rete: dict | None = None,
             defn: dict | None = None) -> str:
        cid = rid()
        defn = copy.deepcopy(defn) if defn else definizione_da_modello(model)
        main = {"def": defn, "cop": dict(cop), "rete": dict(rete or {}), "esito": {"finale": "", "note": ""},
                "modello": model.get("name", "")}
        rows = {}
        for s in defn["secs"]:
            src = (rows_override or {}).get(s["id"])
            if src is None:
                src = next((m.get("rows", []) for m in model["secs"] if m["id"] == s["id"]), [])
            rows[s["id"]] = [dict(copy.deepcopy(r), _id=rid()) for r in src]
        now = time.time()
        stmts = [("INSERT INTO collaudi(id,def_json,cop_json,rete_json,esito_json,modello,created_at,updated_at)"
                  " VALUES(?,?,?,?,?,?,?,?)",
                  (cid, _j(main["def"]), _j(main["cop"]), _j(main["rete"]), _j(main["esito"]), main["modello"], now, now))]
        for sid, rs in rows.items():
            for i, r in enumerate(rs):
                d = {k: v for k, v in r.items() if k != "_id"}
                stmts.append(("INSERT INTO righe(id,collaudo_id,sezione,pos,data_json,updated_at) VALUES(?,?,?,?,?,?)",
                              (r["_id"], cid, sid, float(i), _j(d), now)))
        stmts.append(self._riepilogo_stmt(cid, main, rows))
        self._tx(stmts)
        return cid

    def carica(self, cid: str):
        r, righe = self.b.run([("SELECT * FROM collaudi WHERE id=?", (cid,)),
                               ("SELECT id,sezione,data_json FROM righe WHERE collaudo_id=? ORDER BY sezione,pos,rowid",
                                (cid,))])
        if not r:
            return None
        r = r[0]
        main = {"id": cid, "def": json.loads(r["def_json"]), "cop": json.loads(r["cop_json"]),
                "rete": json.loads(r["rete_json"]), "esito": json.loads(r["esito_json"]),
                "modello": r.get("modello") or "", "created_at": r.get("created_at"), "updated_at": r.get("updated_at")}
        rows: dict[str, list] = {s["id"]: [] for s in main["def"]["secs"]}
        for x in righe:
            d = json.loads(x["data_json"])
            d["_id"] = x["id"]
            rows.setdefault(x["sezione"], []).append(d)
        return main, rows

    def aggiorna_riepilogo(self, cid: str) -> None:
        got = self.carica(cid)
        if got:
            self._tx([self._riepilogo_stmt(cid, *got)])

    def salva_main(self, cid: str, main: dict) -> None:
        self._tx([("UPDATE collaudi SET def_json=?,cop_json=?,rete_json=?,esito_json=?,updated_at=? WHERE id=?",
                   (_j(main["def"]), _j(main["cop"]), _j(main.get("rete") or {}), _j(main.get("esito") or {}),
                    time.time(), cid))])
        self.aggiorna_riepilogo(cid)

    def salva_righe(self, cid: str, sezione: str, upsert: list[tuple[float, dict]], delete: list[str]) -> None:
        """Salva solo le righe toccate: due persone possono compilare righe diverse nello stesso momento."""
        now = time.time()
        stmts = [("DELETE FROM righe WHERE id=? AND collaudo_id=?", (x, cid)) for x in delete]
        for pos, r in upsert:
            d = {k: v for k, v in r.items() if k != "_id"}
            stmts.append(("INSERT INTO righe(id,collaudo_id,sezione,pos,data_json,updated_at) VALUES(?,?,?,?,?,?)"
                          " ON CONFLICT(id) DO UPDATE SET data_json=excluded.data_json, pos=excluded.pos,"
                          " updated_at=excluded.updated_at", (r["_id"], cid, sezione, float(pos), _j(d), now)))
        if not stmts:
            return
        stmts.append(("UPDATE collaudi SET updated_at=? WHERE id=?", (now, cid)))
        self._tx(stmts)
        self.aggiorna_riepilogo(cid)

    def completa_riepiloghi(self) -> int:
        """Ricalcola i riepiloghi salvati prima che contenessero le statistiche per sezione (lette da Timbra)."""
        n = 0
        for d in self.elenco():
            if "per" not in (d.get("stats") or {}):
                self.aggiorna_riepilogo(d["id"])
                n += 1
        return n

    def max_pos(self, cid: str, sezione: str) -> float:
        r = self._q("SELECT MAX(pos) AS m FROM righe WHERE collaudo_id=? AND sezione=?", (cid, sezione))
        return float(r[0]["m"]) if r and r[0]["m"] is not None else -1.0

    def sostituisci_sezione(self, cid: str, sezione: str, rows: list[dict]) -> None:
        now = time.time()
        stmts = [("DELETE FROM righe WHERE collaudo_id=? AND sezione=?", (cid, sezione))]
        for i, r in enumerate(rows):
            d = {k: v for k, v in r.items() if k != "_id"}
            stmts.append(("INSERT INTO righe(id,collaudo_id,sezione,pos,data_json,updated_at) VALUES(?,?,?,?,?,?)",
                          (r.get("_id") or rid(), cid, sezione, float(i), _j(d), now)))
        self._tx(stmts)
        self.aggiorna_riepilogo(cid)

    def elimina(self, cid: str) -> None:
        self._tx([("DELETE FROM righe WHERE collaudo_id=?", (cid,)), ("DELETE FROM collaudi WHERE id=?", (cid,))])

    # ------------------------------------------------------------ modelli
    def modelli(self) -> list[dict]:
        out = []
        for r in self._q("SELECT id,model_json FROM modelli ORDER BY nome"):
            m = json.loads(r["model_json"])
            m["id"] = r["id"]
            out.append(m)
        return out

    def salva_modello(self, m: dict) -> None:
        d = copy.deepcopy(m)
        d.pop("builtin", None)
        self._tx([("INSERT INTO modelli(id,nome,descr,model_json,updated_at) VALUES(?,?,?,?,?)"
                   " ON CONFLICT(id) DO UPDATE SET nome=excluded.nome, descr=excluded.descr,"
                   " model_json=excluded.model_json, updated_at=excluded.updated_at",
                   (d["id"], d.get("name", ""), d.get("desc", ""), _j(d), time.time()))])

    def elimina_modello(self, mid: str) -> None:
        self._tx([("DELETE FROM modelli WHERE id=?", (mid,))])

    # ------------------------------------------------------------ backup e ripristino
    def backup_bytes(self) -> bytes:
        """Copia completa dell'archivio come file SQLite (.db), da Turso o dal file locale."""
        dati = {t: self._q(f"SELECT {', '.join(c)} FROM {t}") for t, c in COLS.items()}
        fd, tmp = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            c = sqlite3.connect(tmp)
            for s in SCHEMA:
                c.execute(s)
            for t, rows in dati.items():
                cols = COLS[t]
                c.executemany(f"INSERT INTO {t}({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                              [tuple(r.get(k) for k in cols) for r in rows])
            c.commit()
            c.close()
            return Path(tmp).read_bytes()
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass

    def ripristina(self, data: bytes, svuota: bool = False) -> dict:
        """Carica un backup .db. Con svuota=False aggiunge e aggiorna per id; con svuota=True sostituisce tutto."""
        fd, tmp = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            Path(tmp).write_bytes(data)
            src = sqlite3.connect(tmp)
            src.row_factory = sqlite3.Row
            dati = {}
            try:
                for t, cols in COLS.items():
                    have = {r[1] for r in src.execute(f"PRAGMA table_info({t})")}
                    use = [k for k in cols if k in have]
                    dati[t] = (use, [tuple(r) for r in src.execute(f"SELECT {', '.join(use)} FROM {t}")]) if use else ([], [])
            except sqlite3.DatabaseError as e:
                raise DBError(f"Il file non è un backup valido: {e}") from e
            finally:
                src.close()
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
        if not dati["collaudi"][1] and not dati["modelli"][1]:
            raise DBError("Il backup non contiene collaudi né modelli.")
        stmts = [(f"DELETE FROM {t}", ()) for t in ("righe", "collaudi", "modelli")] if svuota else []
        for t in ("collaudi", "modelli", "righe"):
            use, rows = dati[t]
            sql = f"INSERT OR REPLACE INTO {t}({','.join(use)}) VALUES({','.join('?' * len(use))})"
            stmts += [(sql, r) for r in rows]
        # a blocchi, per non mandare a Turso richieste troppo grandi
        for i in range(0, len(stmts), 400):
            self._tx(stmts[i:i + 400])
        return {t: len(v[1]) for t, v in dati.items()}
