"""Collegamento con Timbra: utenti, commesse, accesso diretto e permessi.

- Collaudi legge (in sola lettura) il database Turso di Timbra: utenti per il login e anagrafica commesse.
- L'accesso diretto da Timbra usa un collegamento firmato con una chiave condivisa tra le due app
  (HMAC-SHA256, valido pochi minuti): chi è già entrato in Timbra non ridigita la password.
- Scrivono solo admin e le aree abilitate; tutti gli altri leggono.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import time

from .archivio import DBError, _Turso

AREE_SCRITTURA_DEFAULT = ["Automazione", "Ufficio Tecnico", "Produzione", "Service"]
PBKDF2_ITERAZIONI = 200_000  # stesso valore di Timbra (PASSWORD_HASH_ITERATIONS)
VALIDITA_LINK_S = 600


def _norm(s) -> str:
    return " ".join(str(s or "").strip().lower().split())


# ------------------------------------------------------------------ password (stesso formato di Timbra)
def verifica_password(password: str, salvata: str) -> bool:
    if not salvata:
        return False
    if "$" not in salvata:  # password in chiaro di vecchie versioni di Timbra
        return hmac.compare_digest(password.encode(), salvata.encode())
    salt, hash_hex = salvata.split("$", 1)
    try:
        atteso = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), PBKDF2_ITERAZIONI)
    except ValueError:
        return False
    return hmac.compare_digest(atteso.hex(), hash_hex)


# ------------------------------------------------------------------ collegamento firmato
def firma_accesso(chiave: str, username: str, ts: int | None = None) -> str:
    ts = int(ts if ts is not None else time.time())
    dati = f"{username}|{ts}".encode()
    sig = hmac.new(chiave.encode(), dati, hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(dati).decode().rstrip("=") + "." + sig


def verifica_accesso(chiave: str, token: str, max_eta: int = VALIDITA_LINK_S) -> str | None:
    """Restituisce lo username se il collegamento è valido e non scaduto, altrimenti None."""
    try:
        b64, sig = token.rsplit(".", 1)
        dati = base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4))
        atteso = hmac.new(chiave.encode(), dati, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(atteso, sig):
            return None
        username, ts = dati.decode().rsplit("|", 1)
        if abs(time.time() - int(ts)) > max_eta:
            return None
        return username
    except Exception:  # noqa: BLE001 - qualsiasi token malformato è semplicemente non valido
        return None


# ------------------------------------------------------------------ permessi
def puo_scrivere(utente: dict | None, aree: list[str] | None = None) -> bool:
    if not utente:
        return False
    if _norm(utente.get("role")) == "admin":
        return True
    abilitate = {_norm(a) for a in (aree or AREE_SCRITTURA_DEFAULT)}
    return _norm(utente.get("area")) in abilitate


# ------------------------------------------------------------------ database di Timbra (sola lettura)
class Timbra:
    def __init__(self, url: str, token: str):
        self.b = _Turso(url, token)

    def utente(self, username: str) -> dict | None:
        r = self.b.run([("SELECT username, nome, password, role, area FROM utenti WHERE username=?",
                         (username.strip(),))])[0]
        return r[0] if r else None

    def login(self, username: str, password: str) -> dict | None:
        u = self.utente(username)
        if u and verifica_password(password, u.get("password") or ""):
            return u
        return None

    def commesse(self) -> list[dict]:
        """Anagrafica commesse di Timbra (le colonne mancanti nelle versioni vecchie restano vuote)."""
        rows = self.b.run([("SELECT * FROM commesse ORDER BY nome", ())])[0]
        out = []
        for r in rows:
            out.append({"nome": str(r.get("nome") or ""), "cliente": r.get("cliente") or "",
                        "descrizione": r.get("descrizione") or "", "tipologia": r.get("tipologia_impianto") or "",
                        "impianto": r.get("nome_impianto") or "", "indirizzo": r.get("indirizzo_impianto") or "",
                        "paese": r.get("paese") or "", "stato": r.get("stato") or ""})
        return [c for c in out if c["nome"]]


def utente_pubblico(u: dict) -> dict:
    """Dati dell'utente da tenere in sessione (mai la password)."""
    return {"username": u.get("username", ""), "name": (u.get("nome") or u.get("username") or "").strip(),
            "role": u.get("role") or "", "area": u.get("area") or ""}


__all__ = ["AREE_SCRITTURA_DEFAULT", "DBError", "Timbra", "firma_accesso", "verifica_accesso", "verifica_password",
           "puo_scrivere", "utente_pubblico"]
