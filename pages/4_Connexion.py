"""Page Connexion : ouvrir son compte, ou jouer un client fictif de la démonstration."""

import streamlit as st

from core import comptes, config, decor, ui

ui.ouvrir_page("Connexion")
with st.container(key="ecran_compte"):
    scene = st.container()  # remplie après le formulaire : elle réagit à son résultat
    with st.container(key="panneau_connexion"):
        if ouvert := ui.compte_ouvert():
            st.info(ui.coller(f"Vous utilisez le compte « {ouvert.identifiant} ». Une connexion le remplace."))
        with st.form("connexion", border=False):
            identifiant = st.text_input("Pseudonyme", autocomplete="username")
            mot_de_passe = st.text_input(
                "Mot de passe", type="password", autocomplete="current-password"
            )
            erreur = st.empty()
            envoye = st.form_submit_button("Se connecter", type="primary", width="stretch")
        if envoye:
            compte = ui.orchestrateur().connecter(identifiant, mot_de_passe)
            if compte:
                ui.ouvrir_session(compte)
            erreur.error(comptes.ECHEC)
            st.session_state.refus = st.session_state.get("refus", 0) + 1
        st.page_link(ui.OUBLI, label="Mot de passe oublié ?", icon=":material/lock_reset:")
        if fermes := comptes.equipe_fermee():
            noms = " et ".join(f"`MOT_DE_PASSE_{role.upper()}`" for role in fermes)
            st.warning(
                f"Compte fermé : {' et '.join(fermes)}. Écrivez {noms} dans le fichier `.env`"
                f" ({config.MOT_DE_PASSE_MIN} caractères au minimum), puis relancez l'application."
            )
    with st.container(key="autres_choix", horizontal=True, vertical_alignment="center"):
        st.page_link(ui.INSCRIPTION, label="Créer un compte client", icon=":material/person_add:")
        st.markdown("ou [jouer un client fictif](#clients-fictifs)")

with scene:
    decor.portail(
        "porte",
        "Connexion",
        "Aegis garde l'entrée. Il se retourne pendant que vous tapez votre mot de passe.",
        [pouvoir.agent for pouvoir in ui.POUVOIRS.values()],
        refus=st.session_state.get("refus", 0),
    )

with st.container(key="ecran_demo"):
    st.header("Trois clients à jouer, sans mot de passe", anchor="clients-fictifs")
    ui.choisir_un_client()

decor.pile(
    "Trois rôles.\nTrois pouvoirs.",
    "Le compte ouvert décide de ce qui s'affiche. Le code relit son rôle à chaque décision.",
    [
        {
            "agent": pouvoir.agent, "nom": role.capitalize(), "texte": pouvoir.resume,
            "lignes": [("Peut", pouvoir.peut), ("Ne peut pas", pouvoir.interdit)],
        }
        for role, pouvoir in ui.POUVOIRS.items()
    ],
    "Se connecter",
    ton="limite",
)  # fmt: skip
