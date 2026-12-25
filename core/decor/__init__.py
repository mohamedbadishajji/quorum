"""Décor de l'application : barre du haut, titres en 3D et récit de l'accueil.

Tout est écrit ici, sans bibliothèque ni téléchargement : le décor marche hors ligne.
Sans WebGL ou sans JavaScript, les pages restent lisibles et utilisables.
"""

from pathlib import Path

import streamlit as st

DOSSIER = Path(__file__).parent


def _texte(*noms: str) -> str:
    return "\n".join((DOSSIER / nom).read_text(encoding="utf-8") for nom in noms)


_barre = st.components.v2.component(
    "barre", html=_texte("barre.html"), css=_texte("barre.css"), js=_texte("barre.js")
)
_enseigne = st.components.v2.component(
    "enseigne",
    html=_texte("enseigne.html"),
    css=_texte("lettres.css", "enseigne.css"),
    js=_texte("monde.js", "lettres.js", "enseigne.js"),
)
_accueil = st.components.v2.component(
    "accueil",
    html=_texte("accueil.html"),
    css=_texte("lettres.css", "accueil.css"),
    js=_texte("monde.js", "lettres.js", "accueil.js"),
)


def styler_la_page() -> None:
    st.html(f"<style>{_texte('page.css')}</style>")


def bouton_jour_nuit() -> None:
    """Interrupteur du thème. Son script anime aussi les changements de page et les cartes."""
    _barre(key="jour_nuit", width="content")


def enseigne(titre: str, resume: str, agents: list[str]) -> None:
    """Titre animé d'une page, devant les agents qui y travaillent, en 3D."""
    with st.container(key="enseigne"):
        _enseigne(key="titre", data={"titre": titre, "resume": resume, "agents": agents})


def accueil(recit: dict) -> None:
    """Le récit d'une vente, que le défilement fait avancer."""
    with st.container(key="accueil"):
        _accueil(key="recit", data=recit)
