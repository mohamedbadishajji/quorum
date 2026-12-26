"""Page Mot de passe oublié : reprendre son compte avec son code de secours."""

from threading import Lock
from types import SimpleNamespace

import streamlit as st

from core import comptes, config, decor, ui
from core.comptes import SaisieRefusee
from core.schemas import Agent

MINUTES = config.DUREE_BLOCAGE.seconds // 60


def recuperer(identifiant: str, code: str, nouveau: str) -> None:
    """Change le mot de passe une seule fois, même avec un double clic : le code sert une fois."""
    with reprise.verrou:
        if reprise.code is None:
            reprise.compte, reprise.code = ui.orchestrateur().recuperer(identifiant, code, nouveau)


def formulaire() -> None:
    with st.form("oubli", border=False):
        identifiant = st.text_input("Pseudonyme", autocomplete="username")
        code = st.text_input(
            "Code de secours", autocomplete="off", placeholder="XXXX-XXXX-XXXX-XXXX", max_chars=40
        )
        erreur_code = st.empty()
        nouveau = st.text_input(
            "Nouveau mot de passe", type="password", autocomplete="new-password"
        )
        erreur_nouveau = st.empty()
        st.caption(f"{config.MOT_DE_PASSE_MIN} caractères au minimum.")
        envoye = st.form_submit_button("Changer le mot de passe", type="primary", width="stretch")
    if envoye:
        try:
            recuperer(identifiant, code, nouveau)
        except SaisieRefusee as refus:
            (erreur_code if refus.champ == "code" else erreur_nouveau).error(str(refus))
            st.session_state.refus_code = st.session_state.get("refus_code", 0) + 1
        else:
            st.rerun()


@st.cache_data(show_spinner=False)
def exemple() -> tuple[str, str]:
    """Une seule fois : le calcul est lent exprès."""
    return comptes.exemple_de_code()


def les_trois_temps() -> list[dict]:
    code, empreinte = exemple()
    return [
        {
            "agent": Agent.SECURITY, "nom": "À l'inscription",
            "texte": "Aegis tire votre code au hasard et le montre une seule fois.",
            "lignes": [("Vous notez", code), ("La base garde", empreinte[:28] + "…")],
        },
        {
            "agent": Agent.HUMAIN, "nom": "Si quelqu'un d'autre essaie",
            "texte": "Aegis arrête les essais et prévient l'équipe.",
            "lignes": [
                (f"{config.MAX_ECHECS} codes faux", f"Récupération bloquée {MINUTES} minutes"),
                ("L'équipe reçoit", "Une alerte « Compte bloqué »"),
            ],
        },
        {
            "agent": Agent.SALES, "nom": "Quand vous revenez",
            "texte": "Vous retrouvez vos achats et votre conversation avec Ora.",
            "lignes": [
                ("L'ancien code", "Il ne marche plus, et les autres onglets se ferment"),
                ("Vous recevez", "Un nouveau code, pour la prochaine fois"),
            ],
        },
    ]  # fmt: skip


ui.ouvrir_page("Mot de passe oublié")
reprise = st.session_state.setdefault(
    "reprise", SimpleNamespace(verrou=Lock(), compte=None, code=None)
)
cartes = les_trois_temps()

with st.container(key="ecran_compte"):
    scene = st.container()  # remplie après le formulaire : elle réagit à son résultat
    with st.container(key="panneau_oubli"):
        if reprise.code is None:
            formulaire()
        else:
            st.subheader("Mot de passe changé", anchor=False)
            if ui.montrer_le_code(reprise.code):
                ui.ouvrir_session(reprise.compte)
    if reprise.code is None:
        with st.container(key="autres_choix"):
            st.markdown(
                "**Pas de code ?** L'application ne connaît pas votre e-mail : ouvrez un nouveau"
                " compte. Conseiller et responsable : écrivez un nouveau mot de passe dans"
                " `.env`, puis relancez l'application."
            )
            with st.container(horizontal=True, vertical_alignment="center"):
                st.page_link(ui.CONNEXION, label="Se connecter", icon=":material/login:")
                st.page_link(ui.INSCRIPTION, label="Nouveau compte", icon=":material/person_add:")

with scene:
    decor.portail(
        "coffre",
        "Mot de passe oublié",
        "Votre code de secours est la combinaison : chaque caractère tourne le cercle d'un cran.",
        [carte["agent"] for carte in cartes],
        refus=st.session_state.get("refus_code", 0),
        regles={"code": comptes.LONGUEUR_CODE},
        ouvert=reprise.code is not None,
    )

decor.pile(
    "Un code,\nune seule fois.",
    "Sans e-mail ni téléphone, ce code est la seule preuve que le compte est à vous.",
    cartes,
    "Écrire mon code",
)
