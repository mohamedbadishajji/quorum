"""Page Validation : un humain accepte ou refuse les paiements sensibles et voit les alertes."""

import hmac

import streamlit as st

from core import config, ui
from core.gateway import OperationInvalide
from core.schemas import Agent, ModePaiement

NB_ALERTES = 10


def demander_le_code() -> None:
    """Arrête la page ici tant que le bon code n'a pas été donné."""
    if not config.CODE_VALIDATEUR:
        st.warning(
            "Page fermée : aucun code n'est défini. Ajoutez `CODE_VALIDATEUR` dans le fichier"
            " `.env`, puis relancez l'application."
        )
        st.stop()
    if st.session_state.get("valideur"):
        return
    with st.container(key="panneau_code"):
        code = st.text_input("Code du conseiller", type="password")
        if code:
            # compare_digest refuse les accents dans un texte, mais pas dans des octets.
            if hmac.compare_digest(code.encode(), config.CODE_VALIDATEUR.encode()):
                st.session_state.valideur = True
                st.rerun()
            st.error("Code incorrect.")
    st.stop()


def trancher(validation_id: str, accepte: bool) -> None:
    """Appelée par un clic, avant que la page se redessine : elle n'affiche rien elle-même."""
    try:
        ui.orchestrateur().trancher(validation_id, accepte)
    except OperationInvalide:
        st.session_state.annonce = "Cette demande n'existe plus."
        return
    # Un autre conseiller a pu répondre avant : on annonce la décision enregistrée.
    ligne = ui.lire_ligne("SELECT decision FROM validations WHERE id = ?", validation_id)
    decision = "acceptée" if ligne["decision"] == "accepte" else "refusée"
    st.session_state.annonce = f"Demande {decision}."


def afficher_demandes() -> None:
    demandes = ui.lire(
        "SELECT v.id, v.creee_le, c.nom, p.formation_id, p.montant, p.mode_paiement"
        " FROM validations v JOIN paiements p ON p.demande_id = v.element_id"
        " JOIN conversations s ON s.id = p.conversation_id JOIN clients c ON c.id = s.client_id"
        " WHERE v.type = 'paiement' AND v.decision IS NULL AND p.statut = 'en_validation'"
        " ORDER BY v.creee_le"
    )
    st.subheader(f"Paiements à valider ({len(demandes)})")
    st.caption(
        "L'agent Security a déjà vérifié le prix et le nombre de tentatives. Un humain décide"
        f" pour les paiements en 3 fois et à partir de {ui.dt(config.SEUIL_VALIDATION)}."
    )
    if not demandes:
        st.info("Aucune demande en attente.")
    for demande in demandes:
        with st.container(key=f"relief_demande_{demande['id']}"):
            details, boutons = st.columns([3, 2], vertical_alignment="center")
            en_3_fois = demande["mode_paiement"] == ModePaiement.TROIS_FOIS
            details.markdown(
                f"**{config.CATALOGUE[demande['formation_id']].titre}**,"
                f" {ui.dt(demande['montant'])} {'en 3 fois' if en_3_fois else 'en une fois'}"
            )
            details.caption(f"{demande['nom']}, le {ui.date_heure(demande['creee_le'])}")
            with boutons.container(horizontal=True, horizontal_alignment="right"):
                for libelle, accepte in (("Refuser", False), ("Accepter", True)):
                    st.button(
                        libelle,
                        key=f"{libelle.lower()}_{demande['id']}",
                        type="primary" if accepte else "secondary",
                        on_click=trancher,
                        args=(demande["id"], accepte),
                    )


def afficher_alertes() -> None:
    alertes = ui.lire(
        "SELECT e.horodatage, a.regle, c.nom, e.contenu ->> 'raison' AS raison,"
        " e.contenu ->> 'action' AS action"
        " FROM alertes a JOIN evenements e ON e.id = a.evenement_id"
        " LEFT JOIN conversations s ON s.id = e.session_id"
        " LEFT JOIN clients c ON c.id = s.client_id ORDER BY a.id DESC"
    )
    st.subheader(f"Alertes de sécurité ({len(alertes)})")
    if not alertes:
        st.info("Aucune alerte.")
        return
    st.dataframe(
        [
            {
                "Date": ui.date_heure(a["horodatage"]),
                "Type": ui.REGLES[a["regle"]],
                "Client": a["nom"] or "–",
                "Détail": a["raison"] or f"action refusée : {a['action']}",
            }
            for a in alertes[:NB_ALERTES]
        ],
        hide_index=True,
    )
    if len(alertes) > NB_ALERTES:
        st.caption(f"Les {NB_ALERTES} alertes les plus récentes sont affichées.")


@st.fragment(run_every=ui.RAFRAICHISSEMENT_S)
def suivi() -> None:
    if annonce := st.session_state.pop("annonce", None):
        st.toast(annonce)
    afficher_demandes()
    with st.container(key="panneau_alertes"):
        afficher_alertes()


ui.entete(
    "Validation humaine",
    "Security prépare chaque dossier. Une personne accepte ou refuse.",
    [Agent.HUMAIN, Agent.SECURITY],
)
demander_le_code()
ui.orchestrateur()  # crée la base au premier lancement
suivi()
