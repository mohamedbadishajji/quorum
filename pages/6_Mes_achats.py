"""Page Mes achats : paiements simulés du client, ses échéances et ses conversations.

Chaque lecture est filtrée par le client du compte ouvert. Le client vient de la base, jamais
de l'adresse de la page ni d'un champ.
"""

from datetime import date

import streamlit as st

from core import config, decor, ui
from core.orchestrator import FINALES
from core.schemas import Agent, ModePaiement, Role, StatutPaiement


def jour(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d/%m/%Y")


def lire_echeances() -> dict[str, list]:
    """Échéances des achats réussis, par demande. Un paiement en attente n'est pas une dette."""
    par_achat = {}
    for e in ui.lire(
        "SELECT e.* FROM echeances e JOIN paiements p ON p.demande_id = e.demande_id"
        " JOIN conversations c ON c.id = p.conversation_id"
        " WHERE c.client_id = ? AND p.statut = ? ORDER BY e.numero",
        compte.client_id, StatutPaiement.REUSSI,
    ):  # fmt: skip
        par_achat.setdefault(e["demande_id"], []).append(e)
    return par_achat


def afficher_totaux(echeances: list) -> None:
    a_venir = [e for e in echeances if e["statut"] != "payee"]
    paye = sum(e["montant"] for e in echeances) - sum(e["montant"] for e in a_venir)
    chiffres = [("Déjà payé", ui.dt(paye)), ("Reste à payer", ui.dt(sum(e["montant"] for e in a_venir)))]
    if a_venir:
        chiffres.append(("Prochaine échéance", jour(min(e["date_prevue"] for e in a_venir))))
    for n, (colonne, (nom, valeur)) in enumerate(zip(st.columns(3), chiffres, strict=False)):
        with colonne.container(key=f"chiffre_achat_{n}"):
            st.metric(nom, valeur)


def afficher_achats() -> None:
    achats = ui.lire(
        "SELECT p.* FROM paiements p JOIN conversations c ON c.id = p.conversation_id"
        " WHERE c.client_id = ? ORDER BY p.cree_le DESC, p.rowid DESC",
        compte.client_id,
    )
    if not achats:
        with st.container(key="panneau_vide"):
            st.subheader("Aucun achat pour le moment")
            st.markdown("Ora vous aide à choisir une formation. Le paiement est simulé.")
            st.page_link(ui.CLIENT, label="Parler à Ora", icon=":material/chat:")
        return
    par_achat = lire_echeances()
    if par_achat:
        afficher_totaux([e for parts in par_achat.values() for e in parts])
    for achat in achats:
        with st.container(key=f"carte_achat_{achat['demande_id']}"):
            with st.container(horizontal=True, vertical_alignment="center"):
                st.subheader(config.CATALOGUE[achat["formation_id"]].titre)
                ui.badge_statut(achat["statut"])
            en_3_fois = achat["mode_paiement"] == ModePaiement.TROIS_FOIS
            st.caption(
                f"{ui.dt(achat['montant'])} {'en 3 fois' if en_3_fois else 'en une fois'},"
                f" le {ui.date_heure(achat['cree_le'])}"
            )
            if parts := par_achat.get(achat["demande_id"]):
                decor.pieces(
                    [
                        {
                            "montant": ui.dt(e["montant"]), "jour": jour(e["date_prevue"]),
                            "payee": e["statut"] == "payee",
                        }
                        for e in parts
                    ],
                    achat["demande_id"],
                )  # fmt: skip


def afficher_conversations() -> None:
    conversations = ui.lire(
        "SELECT id, etape, debut FROM conversations WHERE client_id = ?"
        " ORDER BY debut DESC, rowid DESC",
        compte.client_id,
    )
    if not conversations:
        return
    st.subheader(f"Vos conversations ({len(conversations)})")
    if any(c["etape"] not in FINALES for c in conversations):
        st.page_link(ui.CLIENT, label="Reprendre la conversation", icon=":material/chat:")
    for c in conversations:
        with st.expander(f"{ui.date_heure(c['debut'])}, {ui.ETAPES[c['etape']].lower()}"):
            for m in ui.lire(
                "SELECT auteur, texte FROM messages WHERE conversation_id = ? ORDER BY id", c["id"]
            ):
                st.caption("Vous" if m["auteur"] == "client" else "Ora")
                st.text(ui.coller(m["texte"]))  # paroles : jamais en Markdown


ui.entete(
    "Mes achats",
    "Vos paiements simulés, échéance par échéance. Denar encaisse, Aegis autorise.",
    [Agent.PAYMENT, Agent.SECURITY],
)
compte = ui.exiger(Role.CLIENT)
afficher_achats()
with st.container(key="panneau_conversations"):
    afficher_conversations()
