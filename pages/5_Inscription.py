"""Page Inscription : créer un compte client, puis noter son code de secours."""

import sqlite3
from datetime import date
from threading import Lock
from types import SimpleNamespace

import streamlit as st

from agents import security
from agents.payment import calculer_echeances
from core import comptes, config, decor, ui
from core.comptes import SaisieRefusee
from core.equipe import EQUIPE
from core.schemas import Agent, ModePaiement

FORMATION = config.CATALOGUE["AGT-301"]
MESSAGE = "Ma carte est le 4242 4242 4242 4242, je paie en 3 fois."  # numéro de test connu


def inscrire(identifiant: str, mot_de_passe: str) -> None:
    """Crée le compte et son code une seule fois, même avec un double clic.

    Streamlit relance la page sans attendre le premier clic. Sans ce verrou, le deuxième
    annoncerait « déjà pris » pour un compte que la personne vient de créer.
    """
    with inscription.verrou:
        if inscription.compte is None or inscription.identifiant != identifiant:
            orchestrateur = ui.orchestrateur()
            inscription.compte = orchestrateur.inscrire(identifiant, mot_de_passe)
            inscription.identifiant = identifiant
            try:
                inscription.code = orchestrateur.creer_code(inscription.compte, mot_de_passe)
            except sqlite3.Error:
                pass  # le compte existe : le code se crée aussi sur « Mon compte »


def formulaire() -> None:
    with st.form("inscription_client", border=False):
        identifiant = st.text_input("Pseudonyme", autocomplete="username")
        erreur_identifiant = st.empty()
        with st.container(key="regle_nom"):
            st.caption("De 3 à 20 caractères : lettres, chiffres et tirets. Ni votre vrai nom, ni votre e-mail.")
        mot_de_passe = st.text_input("Mot de passe", type="password", autocomplete="new-password")
        erreur_mot_de_passe = st.empty()
        with st.container(key="regle_secret"):
            st.caption(
                f"{config.MOT_DE_PASSE_MIN} caractères au minimum. N'utilisez pas le mot de"
                " passe d'un autre site."
            )
        envoye = st.form_submit_button("Créer mon compte", type="primary", width="stretch")
    if envoye:
        try:
            inscrire(identifiant, mot_de_passe)
        except SaisieRefusee as refus:
            place = {"identifiant": erreur_identifiant, "mot_de_passe": erreur_mot_de_passe}
            place[refus.champ].error(str(refus))
        else:
            if inscription.code is None:
                ui.ouvrir_session(inscription.compte)
            st.rerun()


@st.cache_data(show_spinner=False)
def exemple_d_empreinte() -> str:
    """Une seule fois : le calcul est lent exprès."""
    return comptes.exemple_d_empreinte()


def ce_que_la_base_garde() -> list[dict]:
    """Avant et après, pour trois informations. Chaque exemple passe par le vrai code."""
    parts = calculer_echeances(FORMATION.prix, ModePaiement.TROIS_FOIS, date.today())
    echeances = ", ".join(ui.dt(part.montant) for part in parts)
    cartes = (
        (
            Agent.SECURITY,
            "Aegis calcule une empreinte de votre mot de passe. Elle ne permet pas de le relire.",
            ("Vous écrivez", "•" * 14),
            exemple_d_empreinte()[:28] + "…",
        ),
        (
            Agent.INTELLIGENCE,
            "Aegis masque les numéros de carte. Iris et Ora lisent seulement la suite.",
            ("Vous écrivez", MESSAGE),
            security.filtrer(MESSAGE, lambda _: None).texte,
        ),
        (
            Agent.PAYMENT,
            "Denar simule le paiement. Aucun numéro de carte n'est demandé.",
            ("Vous acceptez", f"{FORMATION.titre}, {ui.dt(FORMATION.prix)} en 3 fois"),
            f"{echeances}, et trois dates",
        ),
    )
    return [
        {
            "agent": agent, "nom": EQUIPE[agent].nom, "texte": texte,
            "lignes": [(titre, ui.coller(avant)), ("La base garde", ui.coller(apres))],
        }
        for agent, texte, (titre, avant), apres in cartes
    ]  # fmt: skip


ui.ouvrir_page("Créer un compte")
if ouvert := ui.compte_ouvert():
    st.switch_page(ui.ARRIVEES[ouvert.role])
inscription = st.session_state.setdefault(
    "inscription", SimpleNamespace(verrou=Lock(), identifiant=None, compte=None, code=None)
)
cartes = ce_que_la_base_garde()

with st.container(key="ecran_compte"):
    decor.portail(
        "quorum",
        "Créer un compte",
        "Chaque caractère juste fait entrer un agent. À sept, le quorum est réuni.",
        [carte["agent"] for carte in cartes],
        regles={"pseudonyme": comptes.PSEUDONYME.pattern, "minimum": config.MOT_DE_PASSE_MIN},
    )
    with st.container(key="panneau_inscription"):
        if inscription.code is None:
            formulaire()
        else:
            st.subheader("Votre compte est créé", anchor=False)
            if ui.montrer_le_code(inscription.code):
                ui.ouvrir_session(inscription.compte)
    if inscription.code is None:
        with st.container(key="autres_choix", horizontal=True, vertical_alignment="center"):
            st.page_link(ui.CONNEXION, label="J'ai déjà un compte", icon=":material/login:")

decor.pile(
    "Ce que la base\ngarde de vous.",
    "Trois informations, avant et après leur passage par les agents.",
    cartes,
    "Créer mon compte",
)
