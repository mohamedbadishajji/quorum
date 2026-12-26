"""Décor de l'application : barre du haut, titres en 3D, voix, récit de l'accueil et comptes.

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
    js=_texte("monde.js", "lettres.js", "voix.js", "cercle.js", "accueil.js"),
)
_portail = st.components.v2.component(
    "portail",
    html=_texte("portail.html"),
    css=_texte("lettres.css", "portail.css"),
    js=_texte("monde.js", "lettres.js", "cercle.js", "portail.js"),
)
_pile = st.components.v2.component(
    "pile",
    html=_texte("pile.html"),
    css=_texte("lettres.css", "pile.css"),
    js=_texte("monde.js", "lettres.js", "pile.js"),
)
_pieces = st.components.v2.component(
    "pieces", html="<ol></ol>", css=_texte("pieces.css"), js=_texte("pieces.js")
)
_badge = st.components.v2.component(
    "badge", html=_texte("badge.html"), css=_texte("badge.css"), js=_texte("badge.js")
)
_code = st.components.v2.component(
    "code", html=_texte("code.html"), css=_texte("code.css"), js=_texte("code.js")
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


def portail(
    scene: str,
    titre: str,
    resume: str,
    visites: list[Agent],
    refus: int = 0,
    regles: dict | None = None,
    ouvert: bool = False,
) -> None:
    """Page de compte : le titre, devant une scène 3D qui réagit au formulaire et au défilement.

    `scene` vaut « porte » (Aegis garde l'entrée), « quorum » (chaque caractère tapé fait
    entrer un agent) ou « coffre » (le code tourne le cercle, et `ouvert` l'allume).
    `visites` : les agents que la caméra va voir pendant le défilement.
    La scène ne reçoit jamais ce que la personne écrit.
    """
    with st.container(key="portail"):
        _portail(
            key="scene",
            data={
                "scene": scene, "titre": titre, "resume": resume, "visites": visites,
                "refus": refus, "regles": regles, "ouvert": ouvert,
            },
        )  # fmt: skip


def pile(titre: str, intro: str, cartes: list[dict], retour: str, ton: str = "") -> None:
    """Cartes qui s'empilent en 3D au défilement. `retour` : bouton vers le formulaire.

    La deuxième ligne de chaque carte est verte, ou orange si `ton` vaut « limite ».
    """
    with st.container(key="pile"):
        _pile(key="cartes", data={"titre": titre, "intro": intro, "cartes": cartes, "retour": retour, "ton": ton})


def pieces(parts: list[dict], cle: str) -> None:
    """Les échéances d'un achat, en pièces de monnaie."""
    _pieces(key=f"pieces_{cle}", data={"parts": parts})


def badge(nom: str, role: str, depuis: str, agent: Agent) -> None:
    """Badge d'accès de la personne connectée, suspendu et incliné vers la souris."""
    _badge(key="badge", data={"nom": nom, "role": role, "depuis": depuis, "agent": agent})


def code(valeur: str) -> None:
    """Code de secours, sur une plaque dont les volets se retournent un par un."""
    _code(key="code", data={"code": valeur})


def accueil(recit: dict) -> str | None:
    """Le récit d'une vente, que le défilement fait avancer.

    Renvoie le nom d'une page quand la personne clique sur un lien absent de la barre du haut.
    """
    with st.container(key="accueil"):
        return _accueil(key="recit", data=recit, on_page_change=lambda: None).page
