"""Décor de l'application : barre du haut, titres en 3D, voix et récit de l'accueil.

Tout est écrit ici, sans bibliothèque ni téléchargement : le décor marche hors ligne.
Sans WebGL ou sans JavaScript, les pages restent lisibles et utilisables.
"""

from pathlib import Path

import streamlit as st

from core.equipe import paroles
from core.schemas import Agent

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
    css=_texte("lettres.css", "voix.css", "accueil.css"),
    js=_texte("monde.js", "lettres.js", "voix.js", "accueil.js"),
)
_voix = st.components.v2.component(
    "voix",
    html='<div class="place"></div>',
    css=_texte("voix.css"),
    js=_texte("voix.js", "ecouter.js"),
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


def ecouter(agent: Agent, texte: str, cle: str) -> None:
    """Bouton qui fait lire `texte` par l'agent. Rien ne se lit sans un clic."""
    _voix(key=f"voix_{cle}", data=paroles(agent, texte), width="content")


def accueil(recit: dict) -> str | None:
    """Le récit d'une vente, que le défilement fait avancer.

    Renvoie le nom d'une page quand la personne clique sur un lien absent de la barre du haut.
    """
    with st.container(key="accueil"):
        return _accueil(key="recit", data=recit, on_page_change=lambda: None).page
