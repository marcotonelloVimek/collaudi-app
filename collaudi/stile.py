"""Stile grafico di Timbra (identità visiva Vimek), riusato per l'app Collaudi.

Font Titillium Web, menu laterale blu scuro con voci a pulsante (attiva in bianco),
pulsanti blu, pulsante principale verde, metriche a scheda, logo Vimek.
Il CSS è copiato da Timbra.py (_inject_stile_vimek); in fondo le poche aggiunte di Collaudi.
"""
from __future__ import annotations

import base64
from functools import lru_cache
from pathlib import Path

import streamlit as st

VIMEK_NAVY = "#052341"
VIMEK_NAVY_2 = "#0a3a63"


@lru_cache(maxsize=1)
def logo_base64() -> str:
    try:
        return base64.b64encode(Path(__file__).with_name("vimek_logo.png").read_bytes()).decode()
    except OSError:
        return ""


def inject_stile():
    st.markdown(f"""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Titillium+Web:wght@300;400;600;700;900&display=swap');
    html, body, [class*="css"] {{
        font-family: 'Titillium Web', sans-serif;
    }}
    h1, h2, h3 {{
        color: {VIMEK_NAVY};
    }}

    /* Menu laterale blu scuro, come nel template scelto */
    section[data-testid="stSidebar"] {{
        background-color: {VIMEK_NAVY};
    }}
    section[data-testid="stSidebar"] * {{
        color: #eaf1f8 !important;
    }}
    section[data-testid="stSidebar"] hr {{
        border-color: rgba(255,255,255,.15);
    }}
    section[data-testid="stSidebar"] .stButton>button {{
        background-color: rgba(255,255,255,.12);
        border: 1px solid rgba(255,255,255,.35);
    }}
    section[data-testid="stSidebar"] .stButton>button:hover {{
        background-color: rgba(255,255,255,.22);
    }}

    /* Pulsanti nell'area principale */
    .stButton>button, .stDownloadButton>button, .stFormSubmitButton>button {{
        background-color: {VIMEK_NAVY};
        color: #fff;
        border: none;
        border-radius: 8px;
        font-weight: 600;
    }}
    .stButton>button:hover, .stDownloadButton>button:hover, .stFormSubmitButton>button:hover {{
        background-color: {VIMEK_NAVY_2};
        color: #fff;
    }}

    /* Pulsante principale di un modulo (salvataggio): verde, ben distinto dagli altri */
    .stButton>button[kind="primary"], .stFormSubmitButton>button[kind="primary"] {{
        background-color: #1f9d55;
    }}
    .stButton>button[kind="primary"]:hover, .stFormSubmitButton>button[kind="primary"]:hover {{
        background-color: #17803f;
    }}

    /* Schede metriche in stile "card" */
    div[data-testid="stMetric"] {{
        background: #fff;
        border: 1px solid #eef1f4;
        border-radius: 12px;
        padding: 14px 16px;
        box-shadow: 0 1px 3px rgba(20,30,45,.08);
    }}

    /* Menu di navigazione in alto. Con st.pills lo stile è già quello giusto: qui si
       ritoccano solo dimensioni e colori. Per le versioni di Streamlit senza st.pills i
       radio orizzontali preceduti da un marcatore (.navsezioni-marker / .navpagine-marker)
       vengono resi a pulsanti arrotondati. */
    div[data-testid="stPills"] button, div[data-testid="stSegmentedControl"] button {{
        font-size: 1rem;
    }}
    div[data-testid="stPills"] button[aria-checked="true"], div[data-testid="stPills"] button[aria-pressed="true"],
    div[data-testid="stPills"] button[kind="pillsActive"] {{
        background-color: {VIMEK_NAVY} !important;
        border-color: {VIMEK_NAVY} !important;
        color: #fff !important;
    }}
    div[data-testid="stPills"] button[aria-checked="true"] *, div[data-testid="stPills"] button[aria-pressed="true"] *,
    div[data-testid="stPills"] button[kind="pillsActive"] * {{
        color: #fff !important;
    }}
    div[data-testid="stElementContainer"]:has(.navsezioni-marker), div[data-testid="stElementContainer"]:has(.navpagine-marker),
    .element-container:has(.navsezioni-marker), .element-container:has(.navpagine-marker) {{ display: none; }}
    div[data-testid="stElementContainer"]:has(.navsezioni-marker) + div[data-testid="stElementContainer"] div[role="radiogroup"],
    div[data-testid="stElementContainer"]:has(.navpagine-marker) + div[data-testid="stElementContainer"] div[role="radiogroup"],
    .element-container:has(.navsezioni-marker) + .element-container div[role="radiogroup"],
    .element-container:has(.navpagine-marker) + .element-container div[role="radiogroup"] {{
        gap: 8px;
        flex-wrap: wrap;
    }}
    div[data-testid="stElementContainer"]:has(.navsezioni-marker) + div[data-testid="stElementContainer"] div[role="radiogroup"] > label,
    div[data-testid="stElementContainer"]:has(.navpagine-marker) + div[data-testid="stElementContainer"] div[role="radiogroup"] > label,
    .element-container:has(.navsezioni-marker) + .element-container div[role="radiogroup"] > label,
    .element-container:has(.navpagine-marker) + .element-container div[role="radiogroup"] > label {{
        background: #eef3f8;
        border: 1px solid #d5dfea;
        border-radius: 999px;
        padding: 6px 14px;
        margin: 0;
        cursor: pointer;
    }}
    div[data-testid="stElementContainer"]:has(.navsezioni-marker) + div[data-testid="stElementContainer"] div[role="radiogroup"] > label > div:first-child,
    div[data-testid="stElementContainer"]:has(.navpagine-marker) + div[data-testid="stElementContainer"] div[role="radiogroup"] > label > div:first-child,
    .element-container:has(.navsezioni-marker) + .element-container div[role="radiogroup"] > label > div:first-child,
    .element-container:has(.navpagine-marker) + .element-container div[role="radiogroup"] > label > div:first-child {{
        display: none;
    }}
    div[data-testid="stElementContainer"]:has(.navsezioni-marker) + div[data-testid="stElementContainer"] div[role="radiogroup"] > label:has(input:checked),
    div[data-testid="stElementContainer"]:has(.navpagine-marker) + div[data-testid="stElementContainer"] div[role="radiogroup"] > label:has(input:checked),
    .element-container:has(.navsezioni-marker) + .element-container div[role="radiogroup"] > label:has(input:checked),
    .element-container:has(.navpagine-marker) + .element-container div[role="radiogroup"] > label:has(input:checked) {{
        background: {VIMEK_NAVY};
        border-color: {VIMEK_NAVY};
    }}
    div[data-testid="stElementContainer"]:has(.navsezioni-marker) + div[data-testid="stElementContainer"] div[role="radiogroup"] > label:has(input:checked) *,
    div[data-testid="stElementContainer"]:has(.navpagine-marker) + div[data-testid="stElementContainer"] div[role="radiogroup"] > label:has(input:checked) *,
    .element-container:has(.navsezioni-marker) + .element-container div[role="radiogroup"] > label:has(input:checked) *,
    .element-container:has(.navpagine-marker) + .element-container div[role="radiogroup"] > label:has(input:checked) * {{
        color: #fff !important;
        font-weight: 600;
    }}

    /* Menu laterale: riquadri a scomparsa come quello delle Notifiche, pagine come pulsanti con il
       testo allineato a sinistra, pagina attiva in bianco. Titoli di gruppo piccoli e maiuscoli. */
    section[data-testid="stSidebar"] div[data-testid="stVerticalBlock"] {{
        gap: .4rem;
    }}
    section[data-testid="stSidebar"] .navv-titolo {{
        display: block;
        color: #8fa8c8 !important;
        font-size: .72rem;
        font-weight: 700;
        letter-spacing: .1em;
        text-transform: uppercase;
        line-height: 1.3;
        padding: .8rem 0 .1rem .3rem;
    }}
    /* Intestazione dei riquadri: sempre sfondo scuro e testo chiaro, anche al passaggio del mouse
       (di base Streamlit la rende chiara e il testo chiaro diventa illeggibile). */
    section[data-testid="stSidebar"] [data-testid="stExpander"] summary,
    section[data-testid="stSidebar"] [data-testid="stExpander"] details[open] > summary {{
        background-color: transparent !important;
    }}
    section[data-testid="stSidebar"] [data-testid="stExpander"] summary:hover,
    section[data-testid="stSidebar"] [data-testid="stExpander"] summary:focus,
    section[data-testid="stSidebar"] [data-testid="stExpander"] summary:active {{
        background-color: rgba(255,255,255,.16) !important;
    }}
    section[data-testid="stSidebar"] [data-testid="stExpander"] summary:hover *,
    section[data-testid="stSidebar"] [data-testid="stExpander"] summary:focus *,
    section[data-testid="stSidebar"] [data-testid="stExpander"] summary:active * {{
        color: #ffffff !important;
    }}
    section[data-testid="stSidebar"] .stButton>button,
    section[data-testid="stSidebar"] .stButton>button > div,
    section[data-testid="stSidebar"] .stButton>button p {{
        justify-content: flex-start !important;
        text-align: left !important;
    }}
    section[data-testid="stSidebar"] .stButton>button > div {{
        width: 100%;
    }}
    section[data-testid="stSidebar"] [data-testid="stExpander"] .stButton>button {{
        background-color: transparent;
        border-color: transparent;
    }}
    section[data-testid="stSidebar"] [data-testid="stExpander"] .stButton>button:hover {{
        background-color: rgba(255,255,255,.14);
    }}
    section[data-testid="stSidebar"] .stButton>button[kind="primary"],
    section[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"],
    section[data-testid="stSidebar"] [data-testid="stExpander"] .stButton>button[kind="primary"] {{
        background-color: #ffffff;
        border-color: #ffffff;
    }}
    section[data-testid="stSidebar"] .stButton>button[kind="primary"] *,
    section[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] * {{
        color: {VIMEK_NAVY} !important;
        font-weight: 700;
    }}
    /* La pagina attiva resta bianca con testo blu anche al passaggio del mouse. */
    section[data-testid="stSidebar"] .stButton>button[kind="primary"]:hover,
    section[data-testid="stSidebar"] .stButton>button[kind="primary"]:focus,
    section[data-testid="stSidebar"] [data-testid="stExpander"] .stButton>button[kind="primary"]:hover,
    section[data-testid="stSidebar"] [data-testid="stExpander"] .stButton>button[kind="primary"]:focus,
    section[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"]:hover,
    section[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"]:focus {{
        background-color: #ffffff !important;
        border-color: #ffffff !important;
    }}
    /* Le altre voci: al passaggio del mouse un velo chiaro, testo sempre bianco. */
    section[data-testid="stSidebar"] .stButton>button[kind="secondary"]:hover,
    section[data-testid="stSidebar"] .stButton>button[kind="secondary"]:focus,
    section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"]:hover,
    section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"]:focus {{
        background-color: rgba(255,255,255,.2) !important;
        border-color: rgba(255,255,255,.35) !important;
    }}
    section[data-testid="stSidebar"] .stButton>button[kind="secondary"]:hover *,
    section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"]:hover * {{
        color: #ffffff !important;
    }}

    /* Telefono: margini ridotti, pulsanti e campi comodi da toccare col dito */
    @media (max-width: 640px) {{
        div[data-testid="stMainBlockContainer"], .block-container {{
            padding: 1rem .75rem 4rem .75rem !important;
        }}
        .stButton>button, .stDownloadButton>button, .stFormSubmitButton>button {{
            min-height: 3rem;
            font-size: 1.05rem;
        }}
        div[data-testid="stPills"] button {{ min-height: 2.6rem; }}
        h1 {{ font-size: 1.6rem !important; }}
        h2, h3 {{ font-size: 1.25rem !important; }}
        div[data-testid="stMetric"] {{ padding: 10px 12px; }}
        .vimek-logo-header img {{ height: 34px; }}
    }}

    .vimek-logo-header {{
        display: flex;
        align-items: center;
        gap: 12px;
        margin-bottom: 10px;
    }}
    .vimek-logo-header img {{
        height: 42px;
    }}
    .vimek-logo-header span {{
        font-weight: 800;
        letter-spacing: .06em;
        font-size: 19px;
        color: {VIMEK_NAVY};
    }}

    /* --- Aggiunte per Collaudi (stessa palette di Timbra) --- */
    .block-container {{ padding-top: 1.6rem; max-width: 100%; }}
    .plate {{ background:{VIMEK_NAVY}; color:#fff; border-radius:12px; padding:14px 20px; margin-bottom:14px;
             display:flex; flex-wrap:wrap; gap:8px 34px; align-items:flex-end; box-shadow:0 1px 3px rgba(20,30,45,.08); }}
    .plate .big {{ font-size:44px; font-weight:700; line-height:1; letter-spacing:.02em; }}
    .plate small {{ display:block; color:#8fa8c8; font-size:.72rem; font-weight:700; letter-spacing:.1em;
                   text-transform:uppercase; margin-bottom:2px; }}
    .plate b {{ font-size:17px; font-weight:600; }}
    .badge {{ display:inline-block; padding:4px 10px; border-radius:999px; font-weight:700; font-size:14px; }}
    .b-pos {{ background:#e0f2e7; color:#1b7440; }} .b-ris {{ background:#fbeed2; color:#8d5b00; }}
    .b-neg {{ background:#fbe3df; color:#b42318; }} .b-nd {{ background:#eef3f8; color:#5f6b78; }}
    .big-verdict {{ font-size:22px; padding:8px 18px; }}
    .hint {{ color:#5a6b7d; font-size:.92rem; }}
    .statline {{ color:#5a6b7d; font-size:.95rem; margin:-6px 0 8px 0; }}
    .statline b {{ color:#0d1e2f; }} .statline .nok {{ color:#b42318; }}
    .sign {{ background:#fff; border:1px solid #eef1f4; border-radius:12px; padding:10px 14px; min-height:92px;
            margin-bottom:10px; box-shadow:0 1px 3px rgba(20,30,45,.08); }}
    .sign span {{ color:#5a6b7d; font-size:12px; }}
    section[data-testid="stSidebar"] .side-commessa {{ font-size:1.6rem; font-weight:700; line-height:1.1; margin:.2rem 0 0 .3rem; }}
    section[data-testid="stSidebar"] .side-sub {{ color:#8fa8c8 !important; font-size:.85rem; margin:0 0 .2rem .3rem; }}
    section[data-testid="stSidebar"] [data-testid="stProgress"] > div > div > div {{ background-color: rgba(255,255,255,.18); }}
    section[data-testid="stSidebar"] [data-testid="stProgress"] > div > div > div > div {{ background-color: #ffffff; }}

    </style>
    """, unsafe_allow_html=True)


def logo_header(container=None, centrato=False, testo="VIMEK"):
    """Logo Vimek con la scritta a fianco, come in Timbra (nel menu laterale il testo diventa chiaro)."""
    container = container or st
    allineamento = "justify-content:center;" if centrato else ""
    img = f'<img src="data:image/png;base64,{logo_base64()}">' if logo_base64() else ""
    container.markdown(f'<div class="vimek-logo-header" style="{allineamento}">{img}<span>{testo}</span></div>',
                       unsafe_allow_html=True)


def titolo_menu(container, testo):
    """Titolo piccolo, maiuscolo, grigio-azzurro tra i gruppi del menu laterale."""
    container.markdown(f'<span class="navv-titolo">{testo}</span>', unsafe_allow_html=True)


def voce_menu(container, testo, chiave, attiva) -> bool:
    """Voce del menu laterale: pulsante allineato a sinistra, quello attivo in bianco."""
    return container.button(testo, key=f"navv_{chiave}", use_container_width=True,
                            type="primary" if attiva else "secondary")
