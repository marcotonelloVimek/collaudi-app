# Collaudi impianti

App Streamlit per creare, compilare e archiviare le schede di collaudo (FAT / SAT) degli impianti.
Riprende il **Modulo Collaudo STD v003** (Excel) con le stesse sezioni e gli stessi calcoli automatici.

## Pubblicazione su Streamlit Community Cloud con Turso

Su Streamlit Cloud il disco non è permanente: i dati vanno in un database **Turso** dedicato
(separato da quello di Timbra). Le tabelle vengono create da sole al primo avvio.

### 1. Database su Turso
Dalla dashboard di Turso (app.turso.tech) crea un nuovo database, per esempio `collaudi`,
nello stesso gruppo/regione del database di Timbra. Poi:
- copia l'**URL** (`libsql://collaudi-<account>.turso.io`);
- genera un **token** per questo database (lettura e scrittura).

Da terminale, in alternativa:
```
turso db create collaudi
turso db show collaudi --url
turso db tokens create collaudi
```

### 2. Repository GitHub
Crea un repository nuovo (può essere privato), per esempio `collaudi-app`, e carica il contenuto
di questa cartella. `.gitignore` esclude già `secrets.toml` e la cartella `dati/`.

### 3. App su Streamlit Cloud
share.streamlit.io > **Create app** > scegli il repository, branch `main`, file `app.py`.
In **Advanced settings**: Python 3.12 e, nei **Secrets**, il contenuto di
`.streamlit/secrets.toml.example` con URL e token veri:

```toml
[turso]
url = "libsql://collaudi-<account>.turso.io"
token = "..."

[accesso]
password = "..."   # facoltativa, ma consigliata: l'app non ha utenti
```

Deploy. Nella pagina *Archivio e backup* deve comparire “Archivio su Turso”.

### 4. Collegamento con Timbra

Con la sezione `[timbra]` nei Secrets, Collaudi:
- usa gli **utenti di Timbra** per l'accesso (stesse credenziali);
- propone le **commesse di Timbra** quando crei una scheda: una scheda per ogni macchina della commessa (e per FAT/SAT);
- compila il collaudatore con il nome di chi inserisce l'esito, se in copertina non è indicato;
- fa **modificare** solo admin e aree Automazione, Ufficio Tecnico, Produzione, Service; gli altri **consultano**.

Nel database di Timbra Collaudi legge soltanto: crea per lui un token di sola lettura
(`turso db tokens create <db-timbra> --read-only`, o l'opzione *Read only* nella dashboard).

In Timbra vanno aggiunti `collaudi_link.py` (accanto a `Timbra.py`) e il `Timbra.py` aggiornato:
compare la voce **🧪 Collaudi** nel menu, per tutti, con lo stato di ogni commessa e i pulsanti che
aprono Collaudi già autenticati. Secrets di Timbra da aggiungere (in cima, come `TURSO_DATABASE_URL`):

```toml
COLLAUDI_DATABASE_URL = "libsql://collaudi-<account>.turso.io"
COLLAUDI_AUTH_TOKEN = "..."   # token di sola lettura del database collaudi
COLLAUDI_APP_URL = "https://<indirizzo-collaudi>.streamlit.app"
COLLEGAMENTO_CHIAVE = "..."   # identica a [collegamento] chiave di Collaudi
```

Senza `[timbra]` Collaudi funziona come prima (password unica facoltativa in `[accesso]`).

### 5. Scheda compilata dalla lista utenze (app Ordini)

Quando in **Ordini** si carica la lista utenze di una commessa, Ordini salva anche i dati tecnici calcolati
(PLC e HMI, driver con IP e motore, schede I/O con gli indirizzi, lista I/O, emergenze, tensione di rete).
Con la sezione `[ordini]` nei Secrets (URL e token di **sola lettura** del database di Ordini):
- **In automatico**: quando qualcuno che può modificare i collaudi apre l'app, per ogni lista utenze nuova
  caricata in Ordini viene creata la scheda (FAT, modello standard o quello che ha nel nome la macchina); se la
  commessa ha già una scheda per quella macchina, viene collegata e completata. Quando in Ordini la lista cambia
  o arriva materiale, le schede collegate ricevono le righe nuove e l'avanzamento del materiale, senza toccare
  gli esiti. Il controllo si fa al massimo una volta al minuto.
- *Nuova scheda → Dalla lista utenze (app Ordini)*: la scheda nasce con copertina (PLC, HMI), parametri di rete,
  motori, drive, telegrammi, schede I/O, I/O digitali e analogici, circuiti di sicurezza e una verifica del
  materiale arrivato per ogni ordine della commessa. Gli esiti restano da compilare.
- *Azioni → Aggiorna dalla lista utenze*: dopo una revisione della lista aggiunge solo le righe nuove
  (stesso indirizzo o stessa sigla = già presente), senza toccare quelle compilate.

Token di sola lettura: `turso db tokens create <db-ordini> --read-only`.

### Spostare dati già inseriti in locale
Nell'app locale: *Archivio e backup* > *Prepara backup* > *Scarica backup*.
Nell'app su Streamlit Cloud: *Archivio e backup* > carica il file `.db` > *Carica backup*.

## Uso in locale

Senza credenziali Turso l'app usa un file SQLite: `dati/collaudi.db`
(o il percorso nella variabile d'ambiente `COLLAUDI_DB`).
Per usare Turso anche in locale copia `.streamlit/secrets.toml.example` in `.streamlit/secrets.toml`,
oppure imposta `TURSO_DATABASE_URL` e `TURSO_AUTH_TOKEN`.

**Windows:** doppio clic su `avvia.bat` (prima volta: crea l'ambiente Python e installa le librerie).
**Linux:** `./avvia.sh`. L'app si apre su `http://<server>:8502`.

## Dati e backup

- *Archivio e backup* > *Prepara backup* scarica una copia completa (file SQLite `.db`), sia da Turso sia dal file locale.
- Lo stesso file si ricarica da *Carica backup*: i record con lo stesso identificativo vengono aggiornati,
  gli altri aggiunti; con *Sostituisci tutto* l'archivio viene prima svuotato.

Più persone possono compilare lo stesso collaudo insieme: ogni modifica salva solo le righe toccate,
quindi chi lavora sull'elettrico e chi lavora sugli I/O non si sovrascrivono.
Se due persone modificano **la stessa cella** nello stesso momento vince l'ultima.

## Pagine

| Pagina | Cosa fa |
|---|---|
| **Commesse** | Resoconto di tutti i collaudi: stato, avanzamento, NOK, anomalie aperte, esito. Filtri per testo, stato, tipo e anno. Da qui si apre, duplica o elimina un collaudo e si scarica il resoconto in Excel. |
| **Nuovo collaudo** | Da un modello oppure importando un Modulo v003 già compilato (copertina, parametri di rete, tutte le tabelle ed esiti). |
| **Collaudo** | Copertina, le 15 sezioni di verifica, anomalie, esito e firme, struttura della scheda, azioni. |
| **Modelli** | Lo *Standard v003* è fisso; duplicandolo si creano varianti (forno, spirale, trasporti…) con sezioni, colonne, righe predefinite, campi copertina e catalogo schede I/O propri. |

### Automatismi (come nell'Excel)

- Tensioni nominali, frequenza e limiti Min/Max del collaudo elettrico calcolati dalla norma (CE/UL) o dal valore forzato in copertina. Modificando a mano un limite, quella riga diventa fissa.
- Esito calcolato da valore misurato (elettrico), ΔV e corrente nominale (fusibili), corrente massima (motori).
- *Dir* IN/OUT dall'indirizzo e *Usato* dal nome (`Free_` / `Spare` = No, esclusi dal riepilogo).
- Collaudatore compilato in base all'area quando si inserisce un esito (si può sovrascrivere); data di oggi inserita in automatico.
- Esito proposto: anomalia bloccante aperta = **negativo**; NOK, anomalie aperte o verifiche mancanti = **con riserve**.

### In campo

- Le tabelle si modificano direttamente e **si salvano da sole**. Pallino a sinistra: 🟢 tutto OK, 🟠 accettabile, 🔴 NOK, 🔵 in corso, ⚪ da fare, ▫️ non usato.
- Filtri *Solo da completare*, *Solo NOK*, *Nascondi non usati*, ricerca.
- **Incolla da Excel / TIA Portal**: incollare le colonne copiate (Variabili PLC, Startdrive, EPLAN) e scegliere in quale colonna va ciascuna.
- **Imposta esito su più righe**: per esempio tutti gli I/O visibili a OK.
- **Apri un'anomalia** direttamente da una riga.
- **Esito e firme**: riepilogo, esito finale, considerazioni, PDF pronto da firmare ed export Excel.
- **Azioni**: duplica (FAT → SAT svuotando i risultati), importa dati da un Excel v003 nel collaudo aperto, salva come modello, elimina.

## Struttura del codice

```
packages.txt           font DejaVu per i simboli del PDF su Streamlit Cloud
app.py                 interfaccia Streamlit (pagine e navigazione)
collaudi/modello.py    modello standard v003: sezioni, colonne, righe predefinite
collaudi/calcoli.py    limiti, esiti, collaudatore, riepilogo ed esito proposto
collaudi/archivio.py   archivio: Turso (API HTTP) o file SQLite locale
collaudi/excel.py      importazione Modulo v003 ed esportazione Excel
collaudi/da_ordini.py  scheda compilata con i dati della lista utenze salvati dall'app Ordini
collaudi/report.py     report PDF (A4 orizzontale)
collaudi/seed.json     checklist, prove funzionali e catalogo schede I/O ricavati dall'Excel
```
