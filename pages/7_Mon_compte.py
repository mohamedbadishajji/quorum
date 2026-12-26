"""Page Mon compte : badge, mot de passe, code de secours et pouvoirs du rôle."""

from threading import Lock
from types import SimpleNamespace

import streamlit as st

from core import config, decor, ui
from core.comptes import SaisieRefusee
from core.schemas import Agent, Role


def une_seule_fois(numero: int, action) -> None:
    """Lance `action` une seule fois, même avec un double clic.

    `numero` : formulaire rempli par la personne. S'il n'est plus le bon, le premier clic a
    déjà tout fait, et le mot de passe écrit ne serait peut-être plus le bon.
    """
    with reglages.verrou:
        if reglages.nombre == numero:
            action()
            reglages.nombre += 1


def changer_le_mot_de_passe() -> None:
    st.subheader("Mot de passe", anchor=False)
    if reglages.change:
        st.success("Mot de passe changé. Vos autres onglets sont déconnectés.")
    numero = reglages.nombre  # un nouveau formulaire après chaque succès : les champs se vident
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
    if compte.role != Role.CLIENT:
        st.caption(
            f"En cas d'oubli : écrivez-en un nouveau dans `.env`, ligne"
            f" `MOT_DE_PASSE_{compte.role.upper()}`, puis relancez l'application."
        )

    def changer() -> None:
        ui.orchestrateur().changer_mot_de_passe(compte, ancien, nouveau)
        sceau.valeur = ui.lire_sceau(compte.id)  # cet onglet reste ouvert
        reglages.change = True

    if envoye:
        try:
            une_seule_fois(numero, changer)
        except SaisieRefusee as refus:
            (erreur_ancien if refus.champ == "ancien" else erreur_nouveau).error(str(refus))
        else:
            st.rerun()


def gerer_le_code() -> None:
    st.subheader("Code de secours", anchor=False)
    if reglages.code:
        if ui.montrer_le_code(reglages.code):
            reglages.code = None
            st.rerun()
        return
    if details["code_cree_le"]:
        jour = ui.date_heure(details["code_cree_le"]).split()[0]
        st.markdown(f"Votre code date du {jour}. Un nouveau code remplace l'ancien.")
    else:
        st.warning("Vous n'avez pas encore de code. Sans lui, un mot de passe oublié est perdu.")
    numero = reglages.nombre
    with st.form(f"code_{numero}", border=False):
        actuel = st.text_input(
            "Votre mot de passe actuel", type="password", autocomplete="current-password"
        )
        erreur = st.empty()
        envoye = st.form_submit_button("Créer un nouveau code")

    def creer() -> None:
        reglages.code = ui.orchestrateur().creer_code(compte, actuel)
        reglages.change = False

    if envoye:
        try:
            une_seule_fois(numero, creer)
        except SaisieRefusee as refus:
            erreur.error(str(refus))
        else:
            st.rerun()


ui.entete(
    "Mon compte",
    "Vos réglages : votre mot de passe, votre sécurité et vos pouvoirs.",
    [Agent.SECURITY, Agent.HUMAIN],
)
compte = ui.exiger(*Role)
sceau = st.session_state.sceau
reglages = st.session_state.setdefault(
    "reglages", SimpleNamespace(verrou=Lock(), nombre=0, change=False, code=None)
)
details = ui.lire_ligne(
    "SELECT c.cree_le, c.mot_de_passe IS NOT NULL AS protege, s.cree_le AS code_cree_le"
    " FROM comptes c LEFT JOIN secours s ON s.compte_id = c.id WHERE c.id = ?",
    compte.id,
)
pouvoir = ui.POUVOIRS[compte.role]
colonne_badge, colonne_reglages = st.columns([2, 3], gap="large")

with colonne_badge:
    decor.badge(
        compte.identifiant, compte.role, ui.date_heure(details["cree_le"]).split()[0], pouvoir.agent
    )
    if st.button("Se déconnecter", icon=":material/logout:", key="quitter", width="stretch"):
        ui.fermer_session()

with colonne_reglages:
    with st.container(key="panneau_mot_de_passe"):
        if details["protege"]:
            changer_le_mot_de_passe()
        else:
            st.subheader("Mot de passe", anchor=False)
            st.markdown("Ce compte n'en a pas : c'est une démonstration, qui se ferme avec cet onglet.")
    if details["protege"] and compte.role == Role.CLIENT:
        with st.container(key="panneau_code"):
            gerer_le_code()
    with st.container(key="panneau_pouvoirs"):
        st.subheader("Vos pouvoirs", anchor=False)
        st.markdown(f":material/check_circle: **Vous pouvez :** {pouvoir.peut}")
        st.markdown(f":material/block: **Vous ne pouvez pas :** {pouvoir.interdit}")
        st.caption("Le code relit votre rôle dans la base à chaque décision.")
