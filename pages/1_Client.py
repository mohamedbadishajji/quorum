"""Page Client : le chat avec l'agent Sales, la carte de l'offre et le paiement simulé.

Tout l'affichage vient de la base. Seuls les messages refusés et l'origine des
réponses, qui n'y sont pas, restent en mémoire dans `chat.tours`.
"""

import json
from datetime import date
from types import SimpleNamespace

import streamlit as st

from agents.payment import calculer_echeances
from core import config, decor, ui
from core.orchestrator import FINALES, REPONSES_ETAPE, SCENARIOS
from core.schemas import Agent, Etape, ModePaiement, Role, StatutPaiement

HAUTEUR_CHAT = 380  # le fil défile seul ; `page.css` adapte sa hauteur à la fenêtre
PREPARATION = "Ora prépare sa réponse…"
RESULTATS = {
    StatutPaiement.REUSSI: "Réussi",
    StatutPaiement.REFUSE: "Refusé",
    StatutPaiement.EN_ATTENTE: "En attente",
}


def conversation_ouverte() -> str | None:
    """Dernière conversation non terminée du compte : elle reprend après une reconnexion."""
    ligne = ui.lire_ligne(
        "SELECT id FROM conversations WHERE client_id = ? AND etape NOT IN (?, ?)"
        " ORDER BY debut DESC, rowid DESC",
        compte.client_id, *FINALES,
    )  # fmt: skip
    return ligne and ligne["id"]


def lire_etape() -> str | None:
    ligne = ui.lire_ligne("SELECT etape FROM conversations WHERE id = ?", chat.session_id)
    return ligne and ligne["etape"]


def message_suivant() -> str | None:
    """Prochain message du scénario, tant que le client l'a suivi exactement."""
    prevus = SCENARIOS.get(scenario, [])
    ecrits = [m["texte"] for m in messages if m["auteur"] == "client"]
    if etape in REPONSES_ETAPE or ecrits != prevus[: len(ecrits)] or len(ecrits) == len(prevus):
        return None
    suivant = prevus[len(ecrits)]
    return None if suivant in {tour.message for tour in chat.tours.values()} else suivant


def envoyer(texte: str) -> None:
    """Transmet le message. Aucune commande Streamlit ici : elle pourrait couper la suite."""
    chat.en_cours = texte
    try:
        if chat.session_id is None:
            chat.session_id = orchestrateur.demarrer(compte, scenario)
        avant = messages[-1]["id"] if messages else 0
        tour = orchestrateur.recevoir(chat.session_id, texte, resultat)
        reponse = ui.lire_ligne(
            "SELECT id FROM messages WHERE conversation_id = ? AND id > ? AND auteur = 'sales'"
            " ORDER BY id",
            chat.session_id, avant,
        )  # fmt: skip
        chat.tours[reponse["id"]] = tour
    finally:
        chat.en_cours = None


def bulle(auteur: str, texte: str, source: str | None = None, cle: int | None = None) -> None:
    """Un message. Avec une `cle`, l'agent peut aussi le lire à voix haute."""
    with st.chat_message("user" if auteur == "client" else "assistant"):
        # st.text, et pas st.write : un lien ou une image en Markdown ne doit rien déclencher.
        st.text(ui.coller(texte))
        if cle is not None:
            with st.container(horizontal=True, vertical_alignment="center"):
                decor.ecouter(Agent.SALES, texte, f"message_{cle}")
                ui.badge_source(source)


@st.fragment(run_every=ui.RAFRAICHISSEMENT_S)
def attendre_la_decision() -> None:
    if lire_etape() != etape:
        st.rerun()
    st.caption(":material/hourglass_top: Cette page se met à jour toute seule.")


@st.fragment(run_every=ui.RAFRAICHISSEMENT_S)
def attendre_la_reponse() -> None:
    if chat.en_cours is None:
        st.rerun()
    st.markdown(PREPARATION)


def afficher_offre() -> None:
    evenements = ui.lire(
        "SELECT contenu FROM evenements WHERE session_id = ? AND type = 'reponse_sales'"
        " ORDER BY numero DESC",
        chat.session_id,
    )
    reponses = (json.loads(e["contenu"]) for e in evenements)
    offre = next((r for r in reponses if r["formation_id"] in config.CATALOGUE), None)
    with st.container(key="relief_offre"):
        st.caption("Votre offre")
        if offre is None:
            st.markdown("Aucune formation choisie pour le moment.")
            return
        formation = config.CATALOGUE[offre["formation_id"]]
        st.markdown(f"**{formation.titre}**")
        # Le prix vient du catalogue, jamais du modèle.
        st.markdown(f"### {ui.dt(formation.prix)}")
        if offre["mode_paiement"] == ModePaiement.TROIS_FOIS:
            parts = calculer_echeances(formation.prix, ModePaiement.TROIS_FOIS, date.today())
            st.caption("En 3 fois : " + " + ".join(ui.dt(part.montant) for part in parts))


def afficher_paiement() -> None:
    paiement = ui.lire_ligne(
        "SELECT demande_id, statut FROM paiements WHERE conversation_id = ? ORDER BY cree_le DESC",
        chat.session_id,
    )
    if paiement is None:
        return
    with st.container(key="panneau_paiement"):
        st.subheader("Paiement simulé")
        ui.badge_statut(paiement["statut"])
        parts = []
        for echeance in ui.lire(
            "SELECT * FROM echeances WHERE demande_id = ? ORDER BY numero", paiement["demande_id"]
        ):
            jour = date.fromisoformat(echeance["date_prevue"]).strftime("%d/%m/%Y")
            etat = "payée" if echeance["statut"] == "payee" else "prévue"
            montant = ui.dt(echeance["montant"])
            st.markdown(f"**{montant}**, {etat} le {jour}")
            parts.append(f"{montant}, {etat} le {jour}.")
        if parts:  # Denar n'intervient qu'après l'accord d'Aegis
            statut = ui.STATUTS[paiement["statut"]][0].lower()
            decor.ecouter(
                Agent.PAYMENT, " ".join([f"Paiement simulé {statut}.", *parts]), "paiement"
            )


ui.entete(
    "Trouvez votre formation en IA",
    "Démonstration : n'écrivez aucune donnée personnelle, aucun paiement n'est réel.",
    [Agent.SALES, Agent.INTELLIGENCE],
)
compte = ui.exiger(Role.CLIENT)
colonne_chat, colonne_offre = st.columns([2, 1], gap="medium")

# --- État de la conversation ---

orchestrateur = ui.orchestrateur()
if "chat" not in st.session_state:
    st.session_state.chat = SimpleNamespace(
        session_id=conversation_ouverte(), tours={}, en_cours=None
    )
chat = st.session_state.chat
en_cours = chat.en_cours  # message envoyé, dont la réponse n'est pas encore prête
conversation = ui.lire_ligne(
    "SELECT scenario, etape, version_script FROM conversations WHERE id = ? AND client_id = ?",
    chat.session_id, compte.client_id,
)  # fmt: skip
if conversation is None:  # pas encore commencée, ou base recréée entre-temps
    chat.session_id, chat.tours = None, {}
etape = conversation["etape"] if conversation else Etape.ACCUEIL
scenario = conversation["scenario"] if conversation else st.session_state.get("scenario")
messages = ui.lire(
    "SELECT id, auteur, texte FROM messages WHERE conversation_id = ? ORDER BY id",
    chat.session_id,
)

# --- Réglages de la démonstration ---

with colonne_offre.popover(
    "Réglages de la démonstration", icon=":material/tune:", width="stretch"
):
    if scenario in ui.CLIENTS_DEMO:
        nom, resume, _ = ui.CLIENTS_DEMO[scenario]
        st.markdown(f"**{nom} {resume}**")
        st.page_link(
            ui.CONNEXION, label="Jouer un autre client", icon=":material/switch_account:"
        )
    else:
        st.markdown("**Conversation libre**")
    resultat = st.radio(
        "Résultat du paiement simulé", list(RESULTATS), format_func=RESULTATS.__getitem__
    )
    if conversation is not None:
        st.caption(f"Étape du parcours : {etape}")
        st.caption(f"Script de vente : version {conversation['version_script']}")
        if st.button(
            "Nouvelle conversation", icon=":material/add_comment:", disabled=en_cours is not None
        ):
            orchestrateur.terminer(chat.session_id)
            chat.session_id = None
            st.rerun()

# --- Page ---

with colonne_chat.container(key="panneau_chat"):
    fil = st.container(height=HAUTEUR_CHAT, border=False, key="fil")
    with fil:
        for message in messages:
            tour = chat.tours.get(message["id"])
            if tour and tour.message:
                bulle("client", tour.message)
            ecoute = message["id"] if message["auteur"] == "sales" else None
            bulle(message["auteur"], message["texte"], tour and tour.source, ecoute)
        if en_cours is not None:
            # Un clic relance la page sans attendre le modèle : rien d'autre ne peut partir.
            if not messages or messages[-1]["auteur"] != "client":
                bulle("client", en_cours)
            with st.chat_message("assistant"):
                attendre_la_reponse()
        elif not messages:
            scenario_prevu = ", ou envoyez celui du scénario" if scenario in SCENARIOS else ""
            st.info(f"Écrivez votre premier message{scenario_prevu}.")
    if etape in REPONSES_ETAPE and etape not in FINALES:
        attendre_la_decision()

    suivant = None if en_cours is not None else message_suivant()
    # La clé change à chaque message : un double clic n'envoie pas aussi le suivant.
    clic = suivant and st.button(ui.coller(f"Envoyer : « {suivant} »"), key=f"suivant_{len(messages)}")
    if etape in FINALES:
        invite = "Conversation terminée. Une nouvelle se lance dans les réglages."
    elif etape in REPONSES_ETAPE:
        invite = "Validation en cours…"
    elif en_cours is not None:
        invite = "Réponse en préparation…"
    else:
        invite = "Votre message"
    # Dans la carte, et pas en bas de l'écran : Streamlit ferait défiler toute la page.
    texte = st.chat_input(
        invite,
        max_chars=config.LONGUEUR_MAX,
        disabled=etape in REPONSES_ETAPE or en_cours is not None,
        submit_mode="disable",
    )

with colonne_offre:
    afficher_offre()
    afficher_paiement()

if clic:
    texte = suivant
if texte:
    with fil:
        bulle("client", texte)
        with st.chat_message("assistant"), st.spinner(PREPARATION):
            envoyer(texte)
    st.rerun()
