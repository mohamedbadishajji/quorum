"""Page Mon compte : badge, pouvoirs du rôle, mot de passe et déconnexion."""

from threading import Lock
from types import SimpleNamespace

import streamlit as st

from core import config, decor, ui
from core.comptes import SaisieRefusee
from core.schemas import Agent, Role


def changer(ancien: str, nouveau: str, numero: int) -> None:
    """Change le mot de passe une seule fois, même avec un double clic.

    `numero` : formulaire rempli par la personne. S'il n'est plus le bon, le premier clic a
    déjà tout fait, et l'ancien mot de passe ne serait plus le bon.
    """
    with changement.verrou:
        if changement.nombre == numero:
            ui.orchestrateur().changer_mot_de_passe(compte, ancien, nouveau)
            changement.nombre += 1


def changer_le_mot_de_passe() -> None:
    st.subheader("Mot de passe")
    if changement.nombre:
        st.success("Mot de passe changé. Il servira à votre prochaine connexion.")
    numero = changement.nombre  # un nouveau formulaire après chaque succès : les champs se vident
    with st.form(f"mot_de_passe_{numero}", border=False):
        ancien = st.text_input(
            "Mot de passe actuel", type="password", autocomplete="current-password"
        )
        erreur_ancien = st.empty()
        nouveau = st.text_input(
            "Nouveau mot de passe", type="password", autocomplete="new-password"
        )
        erreur_nouveau = st.empty()
        st.caption(f"{config.MOT_DE_PASSE_MIN} caractères au minimum.")
        envoye = st.form_submit_button("Changer le mot de passe", type="primary")
    if envoye:
        try:
            changer(ancien, nouveau, numero)
        except SaisieRefusee as refus:
            (erreur_ancien if refus.champ == "ancien" else erreur_nouveau).error(str(refus))
        else:
            st.rerun()


ui.entete(
    "Mon compte",
    "Votre badge d'accès, vos pouvoirs et votre mot de passe.",
    [Agent.SECURITY, Agent.HUMAIN],
)
compte = ui.exiger(*Role)
changement = st.session_state.setdefault("changement", SimpleNamespace(verrou=Lock(), nombre=0))
details = ui.lire_ligne(
    "SELECT cree_le, mot_de_passe IS NOT NULL AS protege FROM comptes WHERE id = ?", compte.id
)
pouvoir = ui.POUVOIRS[compte.role]
colonne_badge, colonne_reglages = st.columns([2, 3], gap="large")

with colonne_badge:
    decor.badge(
        compte.identifiant, compte.role, ui.date_heure(details["cree_le"]).split()[0], pouvoir.agent
    )

with colonne_reglages:
    with st.container(key="panneau_pouvoirs"):
        st.subheader("Vos pouvoirs")
        st.markdown(f":material/check_circle: **Vous pouvez :** {pouvoir.peut}")
        st.markdown(f":material/block: **Vous ne pouvez pas :** {pouvoir.interdit}")
        st.caption("Le code relit votre rôle dans la base à chaque décision.")
    with st.container(key="panneau_mot_de_passe"):
        if compte.role != Role.CLIENT:
            st.subheader("Mot de passe")
            st.markdown(
                f"Il se change dans le fichier `.env`, ligne `MOT_DE_PASSE_{compte.role.upper()}`."
                " Relancez ensuite l'application."
            )
        elif details["protege"]:
            changer_le_mot_de_passe()
        else:
            st.subheader("Mot de passe")
            st.markdown("Ce compte de démonstration n'en a pas. Il se ferme avec cet onglet.")
    if st.button("Se déconnecter", icon=":material/logout:", key="quitter"):
        ui.fermer_session()
