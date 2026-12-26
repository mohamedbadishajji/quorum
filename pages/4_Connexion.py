"""Page Connexion : ouvrir son compte, ou jouer un client fictif de la démonstration."""

import streamlit as st

from core import comptes, config, ui
from core.schemas import Agent

ui.entete(
    "Connexion",
    "Client, conseiller ou responsable : chacun voit seulement ses pages.",
    [Agent.SECURITY, Agent.HUMAIN],
)
colonne_compte, colonne_demo = st.columns(2, gap="medium")

with colonne_compte.container(key="panneau_connexion"):
    st.subheader("Votre compte")
    if ouvert := ui.compte_ouvert():
        st.info(ui.coller(f"Vous utilisez le compte « {ouvert.identifiant} ». Une connexion le remplace."))
    with st.form("connexion", border=False):
        identifiant = st.text_input("Pseudonyme", autocomplete="username")
        mot_de_passe = st.text_input(
            "Mot de passe", type="password", autocomplete="current-password"
        )
        envoye = st.form_submit_button("Se connecter", type="primary")
    if envoye:
        compte = ui.orchestrateur().connecter(identifiant, mot_de_passe)
        if compte:
            ui.ouvrir_session(compte)
        st.error(comptes.ECHEC)
    if fermes := comptes.equipe_fermee():
        noms = " et ".join(f"`MOT_DE_PASSE_{role.upper()}`" for role in fermes)
        st.warning(
            f"Compte fermé : {' et '.join(fermes)}. Écrivez {noms} dans le fichier `.env`"
            f" ({config.MOT_DE_PASSE_MIN} caractères au minimum), puis relancez l'application."
        )

with colonne_demo.container(key="panneau_demo"):
    st.subheader("Pas de compte ?")
    st.page_link(
        "pages/5_Inscription.py", label="Créer un compte client", icon=":material/person_add:"
    )
    ui.choisir_un_client()
