"""Outils communs aux pages : menu, accès à la base, montants, dates, libellés et badges."""

import sqlite3
from contextlib import closing
from datetime import datetime

import streamlit as st

from core import config
from core.db import connecter, initialiser
from core.orchestrator import Orchestrateur
from core.schemas import Regle, StatutPaiement

RAFRAICHISSEMENT_S = 2
MENU = (
    ("app.py", "Accueil", ":material/home:"),
    ("pages/1_Client.py", "Client", ":material/chat:"),
    ("pages/2_Validation.py", "Validation", ":material/verified_user:"),
)

# Statut : (libellé, couleur du badge)
STATUTS = {
    StatutPaiement.EN_VALIDATION: ("En attente de validation", "orange"),
    StatutPaiement.EN_ATTENTE: ("En attente de confirmation", "orange"),
    StatutPaiement.REUSSI: ("Réussi", "green"),
    StatutPaiement.REFUSE: ("Refusé", "red"),
    StatutPaiement.BLOQUE: ("Bloqué par Security", "red"),
}
REGLES = {
    Regle.DROITS: "Action interdite",
    Regle.MONTANT: "Montant modifié",
    Regle.TENTATIVES: "Trop de tentatives",
    Regle.VALIDATION: "Validation humaine",
    Regle.NORMAL: "Paiement normal",
    Regle.INJECTION: "Manipulation",
    Regle.ERREUR: "Panne du contrôle",
}


def entete(titre: str) -> None:
    """Début de chaque page : onglet du navigateur, menu et titre.

    Le menu est écrit ici, car celui de Streamlit appellerait l'accueil « app ». Avec
    `st.navigation`, une page ouverte par son adresse perdrait ses noms et ses réglages.
    """
    # Un emoji, et pas une icône Material : le navigateur irait la chercher sur internet.
    st.set_page_config(page_title=titre, page_icon="🎓", layout="wide")
    with st.sidebar:
        for page, nom, icone in MENU:
            st.page_link(page, label=nom, icon=icone)
    st.title(titre)


def orchestrateur() -> Orchestrateur:
    """Une connexion par exécution de page, car SQLite refuse de changer de thread.

    Crée aussi la base au premier lancement.
    """
    conn = connecter(config.CHEMIN_DB)
    initialiser(conn)
    return Orchestrateur(conn)


def lire(sql: str, *valeurs) -> list[sqlite3.Row]:
    """Lit la base pour l'affichage, en lecture seule.

    Sans la passerelle : elle journalise chaque lecture, et une page rafraîchie
    toutes les 2 secondes remplirait un journal qui ne s'efface pas.
    """
    with closing(connecter(config.CHEMIN_DB, lecture_seule=True)) as conn:
        return conn.execute(sql, valeurs).fetchall()


def lire_ligne(sql: str, *valeurs) -> sqlite3.Row | None:
    return next(iter(lire(sql, *valeurs)), None)


def dt(millimes: int) -> str:
    """900_000 donne « 900 DT »."""
    dinars, reste = divmod(millimes, 1000)
    decimales = f",{reste:03d}" if reste else ""
    return f"{dinars:,}".replace(",", "\u202f") + f"{decimales} DT"


def date_heure(iso: str) -> str:
    return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M")


def badge_source(source: str | None) -> None:
    """Dit honnêtement quand une réponse ne vient pas du modèle principal."""
    if source == "secours":
        st.badge("mode secours", icon=":material/sync_problem:", color="orange")
    elif source == "enregistre":
        st.badge("réponse enregistrée", icon=":material/save:", color="gray")


def badge_statut(statut: str) -> None:
    libelle, couleur = STATUTS[statut]
    st.badge(libelle, color=couleur)
