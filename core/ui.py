"""Outils communs aux pages : barre du haut, base, montants, dates, libellés et badges."""

import re
import sqlite3
from contextlib import closing
from datetime import datetime

import streamlit as st

from core import config, decor
from core.db import connecter, initialiser
from core.orchestrator import Orchestrateur
from core.schemas import Agent, Interet, Objection, Regle, Sentiment, StatutPaiement

NOM = "Quorum"
RAFRAICHISSEMENT_S = 2
MENU = (
    ("app.py", "Accueil", ":material/home:"),
    ("pages/1_Client.py", "Client", ":material/chat:"),
    ("pages/2_Validation.py", "Validation", ":material/verified_user:"),
    ("pages/3_Dashboard.py", "Dashboard", ":material/monitoring:"),
)

# Statut : (libellé, couleur du badge)
STATUTS = {
    StatutPaiement.EN_VALIDATION: ("En attente de validation", "orange"),
    StatutPaiement.EN_ATTENTE: ("En attente de confirmation", "orange"),
    StatutPaiement.REUSSI: ("Réussi", "green"),
    StatutPaiement.REFUSE: ("Refusé", "red"),
    StatutPaiement.BLOQUE: ("Bloqué par la sécurité", "red"),
}
STATUTS_RECOMMANDATION = {
    "a_valider": ("En attente de validation", "orange"),
    "proposee": ("Conseil à étudier", "blue"),
    "acceptee": ("Script appliqué", "green"),
    "refusee": ("Refusé par un humain", "red"),
    "bloquee": ("Bloqué par la sécurité", "red"),
}
CHAMPS_RECOMMANDATION = (
    ("Constat", "constat"),
    ("Proposition", "proposition"),
    ("Indicateur utilisé", "indicateur_justificatif"),
)
REGLES = {
    Regle.DROITS: "Action interdite",
    Regle.MONTANT: "Montant modifié",
    Regle.TENTATIVES: "Trop de tentatives",
    Regle.VALIDATION: "Validation humaine",
    Regle.NORMAL: "Paiement normal",
    Regle.INJECTION: "Manipulation",
    Regle.ERREUR: "Panne du contrôle",
}
INTERETS = {Interet.FORT: "Fort", Interet.MOYEN: "Moyen", Interet.FAIBLE: "Faible"}
OBJECTIONS = {
    Objection.PRIX: "Prix",
    Objection.TEMPS: "Temps",
    Objection.NIVEAU: "Niveau",
    Objection.CONFIANCE: "Confiance",
    Objection.UTILITE: "Utilité",
    Objection.AUTRE: "Autre",
}
SENTIMENTS = {
    Sentiment.POSITIF: "Positif",
    Sentiment.NEUTRE: "Neutre",
    Sentiment.NEGATIF: "Négatif",
}
# Type d'un événement du journal : libellé
ACTIONS = {
    "creer_conversation": "Conversation ouverte",
    "changer_etape": "Étape changée",
    "ecrire_message": "Message écrit",
    "lire_catalogue": "Catalogue lu",
    "lire_script": "Script lu",
    "lire_script_actif": "Script actif lu",
    "lire_conversation": "Conversation lue",
    "ecrire_analyse": "Analyse enregistrée",
    "reponse_sales": "Réponse d'Ora",
    "demander_paiement": "Paiement demandé",
    "compter_tentatives": "Tentatives comptées",
    "decision": "Décision d'Aegis",
    "creer_autorisation": "Autorisation créée",
    "creer_validation": "Validation humaine demandée",
    "trancher_validation": "Décision humaine",
    "bloquer_demande": "Demande bloquée",
    "consommer_autorisation": "Autorisation utilisée",
    "enregistrer_resultat": "Résultat enregistré",
    "creer_alerte": "Alerte créée",
    "alerte": "Alerte envoyée",
    "lire_donnees": "Données lues",
    "lire_objections": "Objections lues",
    "ecrire_recommandation": "Recommandation écrite",
    "bloquer_recommandation": "Script bloqué",
    "reponse_strategy": "Réponse d'Helix",
    "recommandation_impossible": "Recommandation impossible",
    "action_refusee": "Action refusée",
    "action_echouee": "Action échouée",
    "transition_refusee": "Changement d'étape refusé",
    "analyse_impossible": "Analyse impossible",
}


def ouvrir_page(titre: str) -> None:
    """Début de chaque page : onglet du navigateur, style et barre du haut.

    Le menu est écrit ici, car celui de Streamlit appellerait l'accueil « app ». Avec
    `st.navigation`, une page ouverte par son adresse perdrait ses noms et ses réglages.
    """
    # Un emoji, et pas une icône Material : le navigateur irait la chercher sur internet.
    st.set_page_config(page_title=titre, page_icon="🎓", layout="wide")
    decor.styler_la_page()
    with st.container(key="barre", horizontal=True, vertical_alignment="center"):
        st.html(f'<span class="marque">{NOM}</span>')
        with st.container(key="menu", horizontal=True):
            for page, nom, icone in MENU:
                st.page_link(page, label=nom, icon=icone)
        decor.bouton_jour_nuit()


def entete(titre: str, resume: str, agents: list[Agent]) -> None:
    """Barre du haut, puis titre de la page avec ses agents en 3D."""
    ouvrir_page(titre)
    decor.enseigne(titre, resume, agents)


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


def coller(texte: str) -> str:
    """Espaces insécables : un « ? » ou un « DT » ne passe jamais seul à la ligne."""
    return re.sub(r" (?=[?!:;»]|DT\b)|(?<=«) ", "\u00a0", texte)


def date_heure(iso: str) -> str:
    return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M")


def badge_source(source: str | None) -> None:
    """Dit honnêtement quand une réponse ne vient pas du modèle principal."""
    if source == "secours":
        st.badge("mode secours", icon=":material/sync_problem:", color="orange")
    elif source == "enregistre":
        st.badge("réponse enregistrée", icon=":material/save:", color="gray")


def recommandations() -> list[sqlite3.Row]:
    """Conseils de Business Strategy, du plus récent au plus ancien, avec leur validation."""
    return lire(
        "SELECT r.*, v.id AS validation_id, e.contenu ->> 'source' AS source,"
        " e.contenu ->> 'version' AS version, b.contenu ->> 'raison' AS raison,"
        " r.statut = 'proposee' AND v.id IS NOT NULL AND v.decision IS NULL AS a_valider"
        " FROM recommandations r"
        " LEFT JOIN validations v ON v.type = 'script' AND v.element_id = r.id"
        " LEFT JOIN evenements e ON e.type = 'reponse_strategy'"
        " AND e.contenu ->> 'recommandation_id' = r.id"
        " LEFT JOIN evenements b ON b.type = 'bloquer_recommandation'"
        " AND b.contenu ->> 'recommandation_id' = r.id"
        " ORDER BY r.creee_le DESC, r.rowid DESC"
    )


def badge_recommandation(r: sqlite3.Row) -> None:
    statut = "a_valider" if r["a_valider"] else r["statut"]
    libelle, couleur = STATUTS_RECOMMANDATION[statut]
    st.badge(libelle, color=couleur)
    if r["raison"]:
        st.caption(f"Raison : {r['raison']}.")


def detail_recommandation(r: sqlite3.Row) -> None:
    # Datée : le constat peut devenir faux dès que le script change.
    version = f", avec la version {r['version']} du script" if r["version"] else ""
    st.caption(f"Le {date_heure(r['creee_le'])}{version}.")
    for titre, champ in CHAMPS_RECOMMANDATION:
        with st.container(gap=None):
            st.caption(titre)
            st.text(r[champ])  # texte d'un modèle : jamais en Markdown
    with st.container(horizontal=True, vertical_alignment="center"):
        decor.ecouter(Agent.STRATEGY, f"{r['constat']} {r['proposition']}", f"conseil_{r['id']}")
        badge_source(r["source"])


def badge_statut(statut: str) -> None:
    libelle, couleur = STATUTS[statut]
    st.badge(libelle, color=couleur)
