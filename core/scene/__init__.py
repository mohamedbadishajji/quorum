"""Scène 3D du dashboard : le calendrier des ventes et l'équipe d'agents.

Tout est dessiné par `scene.js`, sans bibliothèque ni téléchargement : la scène
marche hors ligne. Elle reçoit seulement des dates, des nombres et des noms d'agents,
jamais un nom ni une parole de client.
"""

from collections.abc import Iterable
from pathlib import Path

import streamlit as st

from core.equipe import AGENTS, EQUIPE
from core.schemas import Agent, Jour

DOSSIER = Path(__file__).parent
JOURS_AFFICHES = 35


def _texte(nom: str) -> str:
    return (DOSSIER / nom).read_text(encoding="utf-8")


_monter = st.components.v2.component(
    "scene_ventes", html=_texte("scene.html"), css=_texte("scene.css"), js=_texte("scene.js")
)


def afficher(par_jour: list[Jour], echanges: Iterable[tuple[str, str, int]]) -> None:
    """`echanges` compte les événements du journal : (émetteur, destinataire, nombre)."""
    actions = dict.fromkeys(Agent, 0)
    liens = []
    for emetteur, destinataire, nombre in echanges:
        actions[Agent(emetteur)] += nombre
        if emetteur != destinataire:
            liens.append({"de": emetteur, "vers": destinataire, "nombre": nombre})
    _monter(
        key="scene",
        data={
            "jours": [j.model_dump(mode="json") for j in par_jour[-JOURS_AFFICHES:]],
            "agents": [
                {"id": agent, "actions": actions[agent]}
                | (
                    {"nom": EQUIPE[agent].nom, "role": EQUIPE[agent].role}
                    if agent in EQUIPE
                    else {"nom": nom, "role": ""}
                )
                for agent, nom in AGENTS.items()
            ],
            "liens": liens,
        },
    )
