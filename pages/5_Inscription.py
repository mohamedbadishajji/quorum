"""Page Inscription : créer un compte client, avec un pseudonyme et un mot de passe."""

from threading import Lock
from types import SimpleNamespace

import streamlit as st

from core import config, ui
from core.comptes import InscriptionRefusee
from core.schemas import Agent, Compte


def inscrire(identifiant: str, mot_de_passe: str) -> Compte:
    """Crée le compte une seule fois, même avec un double clic.

    Streamlit relance la page sans attendre le premier clic. Sans ce verrou, le deuxième
    annoncerait « déjà pris » pour un compte que la personne vient de créer.
    """
    with inscription.verrou:
        if inscription.compte is None or inscription.identifiant != identifiant:
            inscription.compte = ui.orchestrateur().inscrire(identifiant, mot_de_passe)
            inscription.identifiant = identifiant
        return inscription.compte


ui.entete(
    "Créer un compte",
    "Un pseudonyme et un mot de passe suffisent. Le compte sert à discuter avec Ora.",
    [Agent.SECURITY, Agent.SALES],
)
if ouvert := ui.compte_ouvert():
    st.switch_page(ui.ARRIVEES[ouvert.role])
inscription = st.session_state.setdefault(
    "inscription", SimpleNamespace(verrou=Lock(), identifiant=None, compte=None)
)

with st.container(key="panneau_inscription"):
    st.markdown("Prototype : n'écrivez ni votre vrai nom, ni votre adresse e-mail.")
    with st.form("inscription_client", border=False):
        identifiant = st.text_input("Pseudonyme", autocomplete="username")
        st.caption("De 3 à 20 caractères : lettres, chiffres et tirets.")
        mot_de_passe = st.text_input("Mot de passe", type="password", autocomplete="new-password")
        st.caption(
            f"{config.MOT_DE_PASSE_MIN} caractères au minimum. N'utilisez pas le mot de passe"
            " d'un autre site."
        )
        envoye = st.form_submit_button("Créer mon compte", type="primary")
    if envoye:
        try:
            compte = inscrire(identifiant, mot_de_passe)
        except InscriptionRefusee as refus:
            st.error(str(refus))
        else:
            ui.ouvrir_session(compte)
    st.page_link(ui.CONNEXION, label="J'ai déjà un compte", icon=":material/login:")
