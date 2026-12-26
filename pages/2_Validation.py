"""Page Validation : un humain décide pour les paiements sensibles et les scripts de vente.

Le conseiller voit les paiements, le responsable voit les scripts. Les alertes de sécurité
sont pour les deux. La passerelle vérifie leur rôle à chaque décision.
"""

import sqlite3

import streamlit as st

from core import config, decor, ui
from core.gateway import OperationInvalide
from core.schemas import Agent, Compte, ModePaiement, Role

NB_ALERTES = 10
ANNONCES = {
    ("paiement", "accepte"): "Demande acceptée.",
    ("paiement", "refuse"): "Demande refusée.",
    ("script", "accepte"): "Script accepté. Il servira aux prochaines conversations.",
    ("script", "refuse"): "Script refusé. Rien ne change.",
}


def trancher(validation_id: str, accepte: bool, compte: Compte) -> None:
    """Appelée par un clic, avant que la page se redessine : elle n'affiche rien elle-même."""
    if ui.compte_ouvert() != compte:
        return  # mot de passe changé ailleurs : `suivi` ferme la page
    try:
        ui.orchestrateur().trancher(validation_id, accepte, compte)
    except OperationInvalide:
        st.session_state.annonce = "Cette demande n'existe plus."
        return
    # Un autre conseiller a pu répondre avant : on annonce la décision enregistrée.
    ligne = ui.lire_ligne("SELECT type, decision FROM validations WHERE id = ?", validation_id)
    st.session_state.annonce = ANNONCES[ligne["type"], ligne["decision"]]


def boutons(validation_id: str) -> None:
    with st.container(horizontal=True, horizontal_alignment="right"):
        for libelle, accepte in (("Refuser", False), ("Accepter", True)):
            st.button(
                libelle,
                key=f"{libelle.lower()}_{validation_id}",
                type="primary" if accepte else "secondary",
                on_click=trancher,
                args=(validation_id, accepte, compte),
            )


def titre(demande: sqlite3.Row) -> str:
    return config.CATALOGUE[demande["formation_id"]].titre


def prix(demande: sqlite3.Row) -> str:
    en_3_fois = demande["mode_paiement"] == ModePaiement.TROIS_FOIS
    return f"{ui.dt(demande['montant'])} {'en 3 fois' if en_3_fois else 'en une fois'}"


def resumer(demandes: list[sqlite3.Row]) -> str:
    """Ce qu'Aegis dit à voix haute."""
    if not demandes:
        return "Aucun paiement n'attend votre décision."
    liste = " ".join(f"« {titre(d)} », {prix(d)}, pour {d['nom']}" for d in demandes)
    return f"Votre décision est attendue. {liste} Le prix et les tentatives sont vérifiés."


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
        "Aegis (Security) a déjà vérifié le prix et le nombre de tentatives. Un humain décide"
        f" pour les paiements en 3 fois et à partir de {ui.dt(config.SEUIL_VALIDATION)}."
    )
    decor.ecouter(Agent.SECURITY, resumer(demandes), "demandes")
    if not demandes:
        st.info("Aucune demande en attente.")
    for demande in demandes:
        with st.container(key=f"relief_demande_{demande['id']}"):
            details, choix = st.columns([3, 2], vertical_alignment="center")
            details.markdown(f"**{titre(demande)}**, {prix(demande)}")
            details.caption(f"{demande['nom']}, le {ui.date_heure(demande['creee_le'])}")
            with choix:
                boutons(demande["id"])


def afficher_script(titre: str, texte: str, autre: str, cle: str) -> None:
    """Un script ligne par ligne. Celles qui n'existent pas dans l'autre sont colorées."""
    st.caption(titre)
    communes = set(autre.splitlines())
    with st.container(gap="xsmall"):
        for n, ligne in enumerate(texte.splitlines()):
            with st.container(key=f"{cle}_{'garde' if ligne in communes else 'change'}_{n}"):
                st.text(ligne)


def afficher_scripts() -> None:
    scripts = [r for r in ui.recommandations() if r["a_valider"]]
    st.subheader(f"Script de vente à valider ({len(scripts)})")
    st.caption(
        "Helix (Business Strategy) propose, Aegis filtre, un humain décide. Le script accepté"
        " remplace l'ancien pour les prochaines conversations."
    )
    if not scripts:
        st.info("Aucun script en attente.")
        return
    actif = ui.lire_ligne("SELECT version, texte FROM scripts_vente WHERE statut = 'actif'")
    for r in scripts:
        with st.container(key=f"panneau_script_{r['id']}"):
            ui.detail_recommandation(r)
            avant, apres = st.columns(2, gap="medium")
            with avant:
                titre = f"Script actuel, version {actif['version']}"
                afficher_script(titre, actif["texte"], r["script_propose"], "retire")
            with apres:
                afficher_script("Script proposé", r["script_propose"], actif["texte"], "ajoute")
            st.caption("Les lignes colorées changent.")
            boutons(r["validation_id"])


def afficher_alertes() -> None:
    alertes = ui.lire(
        "SELECT e.horodatage, a.regle, COALESCE(c.nom, k.identifiant) AS nom,"
        " e.contenu ->> 'raison' AS raison,"
        " e.contenu ->> 'action' AS action"
        " FROM alertes a JOIN evenements e ON e.id = a.evenement_id"
        " LEFT JOIN conversations s ON s.id = e.session_id"
        " LEFT JOIN clients c ON c.id = s.client_id"
        # Sans conversation, l'alerte peut viser un compte : mots de passe faux, mauvais rôle.
        " LEFT JOIN comptes k ON k.id = COALESCE(e.contenu ->> 'compte_id',"
        " e.contenu -> 'parametres' ->> 'compte_id')"
        " ORDER BY a.id DESC"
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
                "Compte": a["nom"] or "–",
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
    if ui.compte_ouvert() != compte:
        st.rerun()
    if annonce := st.session_state.pop("annonce", None):
        st.toast(annonce)
    if compte.role == Role.CONSEILLER:
        afficher_demandes()
    else:
        afficher_scripts()
    with st.container(key="panneau_alertes"):
        afficher_alertes()


ui.entete(
    "Validation humaine",
    "Aegis prépare chaque dossier. Une personne accepte ou refuse.",
    [Agent.HUMAIN, Agent.SECURITY],
)
compte = ui.exiger(Role.CONSEILLER, Role.RESPONSABLE)
suivi()
