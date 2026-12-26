"""Page Dashboard : indicateurs, scène 3D, graphiques, recommandations et journal."""

from collections.abc import Iterable
from contextlib import closing
from types import SimpleNamespace

import plotly.graph_objects as go
import streamlit as st

from agents.financial_analyst import calculer
from core import config, decor, scene, ui
from core.db import connecter
from core.equipe import AGENTS
from core.gateway import Passerelle
from core.llm import ErreurLLM
from core.schemas import Agent, Indicateurs, Role, Sentiment, VersionScript

# Une seule couleur par graphique : les noms sont écrits sur l'axe. Contrastes vérifiés.
VERT = "#00897b"
COULEURS_SENTIMENTS = {
    Sentiment.POSITIF: VERT,
    Sentiment.NEUTRE: "#6b7f7b",
    Sentiment.NEGATIF: "#b85c14",
}
NB_EVENEMENTS = 200
SANS_REPONSE = {
    "enregistre": "Mode sans internet : une seule recommandation est préparée, et elle ne"
    " correspond plus au script ou aux chiffres actuels.",
    "reel": "Helix n'a pas donné de réponse utilisable. Réessayez dans un instant.",
}
ATTENTE = "Helix lit les chiffres…"
TOUS = "Tous"


# --- Calcul ---


# Change quand un indicateur a pu changer. Les lignes de ces tables ne sont jamais modifiées,
# sauf le statut d'un paiement ou d'un script, et une nouvelle version archive l'ancienne.
# L'identifiant repère une base recréée.
VERSION_DES_CHIFFRES = """
SELECT (SELECT MIN(id) FROM conversations), (SELECT COUNT(*) FROM conversations),
       (SELECT COUNT(*) FROM analyses), (SELECT COUNT(*) FROM alertes),
       (SELECT COUNT(*) FROM scripts_vente),
       (SELECT group_concat(statut) FROM (SELECT statut FROM paiements ORDER BY demande_id))
"""


def dernier_evenement() -> str | None:
    """Change dès qu'un agent agit. Les lectures de l'analyste ne comptent pas."""
    ligne = ui.lire_ligne(
        "SELECT id FROM evenements WHERE emetteur != ? ORDER BY numero DESC LIMIT 1", Agent.ANALYST
    )
    return ligne and ligne["id"]


def indicateurs_a_jour() -> Indicateurs:
    """Recalcule seulement si un chiffre a pu changer.

    Chaque calcul ajoute des lignes au journal, et le journal ne s'efface pas.
    """
    # Lue avant le calcul : ce qui arrive pendant le calcul sera vu au passage suivant.
    version = tuple(ui.lire_ligne(VERSION_DES_CHIFFRES))
    memoire = st.session_state.get("indicateurs")
    if memoire is None or memoire[0] != version:
        with closing(connecter(config.CHEMIN_DB)) as conn:
            memoire = (version, calculer(Passerelle(conn).pour(Agent.ANALYST)))
        st.session_state.indicateurs = memoire
    return memoire[1]


@st.fragment(run_every=ui.RAFRAICHISSEMENT_S)
def surveiller(affiche: str | None, en_cours: bool) -> None:
    """Redessine la page dès qu'un agent agit : vente, alerte, message ou recommandation."""
    if dernier_evenement() != affiche or demande.en_cours != en_cours:
        st.rerun()


# --- Chiffres ---


def pourcentage(part: float) -> str:
    return f"{part:.0%}".replace("%", " %")


def chiffre(nom: str, valeur: str, aide: str) -> None:
    """Un indicateur, qui bascule quand sa valeur change."""
    valeurs = st.session_state.setdefault("chiffres", {})
    ancienne, tours = valeurs.get(nom, (valeur, 0))
    tours += ancienne != valeur
    valeurs[nom] = (valeur, tours)
    rang = list(valeurs).index(nom)
    with st.container(key=f"chiffre_{rang}_{'impair' if tours % 2 else 'pair'}"):
        st.metric(nom, valeur, help=aide)


def afficher_chiffres(i: Indicateurs) -> None:
    taux = "–" if i.taux_conversion is None else pourcentage(i.taux_conversion)
    alertes = sum(i.alertes.values())
    if i.interactions:
        decor.ecouter(
            Agent.ANALYST,
            f"Voici les chiffres, tous simulés. {i.interactions} conversations."
            f" Taux de conversion : {taux}. Revenu encaissé : {ui.dt(i.revenu_encaisse)}."
            f" Revenu engagé : {ui.dt(i.revenu_engage)}. Alertes de sécurité : {alertes}.",
            "chiffres",
        )
    chiffre("Revenu encaissé", ui.dt(i.revenu_encaisse), "Échéances déjà payées.")
    chiffre(
        "Revenu engagé",
        ui.dt(i.revenu_engage),
        "Paiements réussis, avec les échéances qui restent à payer.",
    )
    chiffre("Taux de conversion", taux, "Conversations qui finissent par un paiement réussi.")
    chiffre("Conversations", str(i.interactions), "Toutes les conversations ouvertes.")
    chiffre(
        "Clients intéressés", str(i.interesses), "Conversations avec un intérêt fort ou moyen."
    )
    chiffre(
        "Alertes de sécurité",
        str(alertes),
        "Manipulations, montants modifiés, tentatives répétées, comptes bloqués et actions"
        " interdites.",
    )


# --- Graphiques ---


def tracer(figure: go.Figure, nom: str, hauteur: int, bas: int = 0, droite: int = 36) -> None:
    figure.update_layout(
        height=hauteur,
        margin={"l": 0, "r": droite, "t": 0, "b": bas},
        font={"family": "Source Sans, sans-serif", "size": 16},
        xaxis={"visible": False, "fixedrange": True},
        yaxis={
            "fixedrange": True,
            "autorange": "reversed",
            "automargin": True,
            "ticksuffix": "  ",
            "tickfont": {"size": 14},  # « En attente de confirmation » tient en 360 px de large
        },
        transition={"duration": 500, "easing": "cubic-in-out"},
        # Fonds transparents : `page.css` donne la couleur des textes, de jour comme de nuit.
        plot_bgcolor="rgba(0,0,0,0)",
        paper_bgcolor="rgba(0,0,0,0)",
        hoverlabel={"font": {"size": 14}},
    )
    st.plotly_chart(figure, key=nom, theme=None, config={"displayModeBar": False})


def barres(nom: str, lignes: Iterable[tuple[str, int]], unite: str) -> None:
    """Barres horizontales, de la plus grande à la plus petite."""
    noms, nombres = zip(*sorted(lignes, key=lambda ligne: -ligne[1]), strict=True)
    figure = go.Figure(
        go.Bar(
            x=nombres,
            y=noms,
            orientation="h",
            text=nombres,
            textposition="outside",
            cliponaxis=False,
            marker={"color": VERT, "cornerradius": 4},
            hovertemplate=f"<b>%{{x}}</b> {unite}<br>%{{y}}<extra></extra>",
        )
    )
    figure.update_layout(bargap=0.45)
    tracer(figure, nom, 40 * len(noms))


def afficher_satisfaction(i: Indicateurs) -> None:
    total = sum(i.satisfaction.values())
    figure = go.Figure(
        [
            go.Bar(
                x=[nombre],
                y=[""],
                orientation="h",
                name=ui.SENTIMENTS[sentiment],
                # Une part trop étroite reste sans texte : l'infobulle donne son nombre.
                text=[pourcentage(nombre / total) if nombre / total >= 0.08 else ""],
                textposition="inside",
                insidetextanchor="start",
                marker={"color": COULEURS_SENTIMENTS[sentiment], "cornerradius": 4},
                hovertemplate="<b>%{x}</b> conversations<br>%{fullData.name}<extra></extra>",
            )
            for sentiment, nombre in i.satisfaction.items()
        ]
    )
    figure.update_layout(
        barmode="stack",
        bargap=0.2,
        legend={
            "orientation": "h",
            "y": -0.2,
            "yanchor": "top",
            "x": 0,
            "traceorder": "normal",
            "font": {"size": 14},  # tient sur une ligne en 360 px de large
        },
    )
    figure.update_yaxes(visible=False)
    tracer(figure, "satisfaction", 84, bas=44, droite=0)


def carte(colonne, nom: str, titre: str, legende: str):
    """Une carte du bas de page. Elle se redresse quand elle entre dans l'écran."""
    boite = colonne.container(key=f"carte_{nom}")
    boite.subheader(titre)
    boite.caption(legende)
    return boite


def dire_les_objections(i: Indicateurs) -> str:
    """Ce qu'Iris dit à voix haute : les trois objections les plus fréquentes."""
    triees = sorted(i.objections.items(), key=lambda objection: -objection[1])
    lignes = [f"{ui.OBJECTIONS[o]} : {n} conversations." for o, n in triees[:3] if n]
    return " ".join(["Voici les objections que j'ai repérées.", *lignes])


def afficher_graphiques(i: Indicateurs) -> None:
    gauche, droite = st.columns(2, gap="medium")
    with carte(
        gauche,
        "objections",
        "Objections des clients",
        "Nombre de conversations. Objections repérées par Iris (Customer Intelligence).",
    ):
        if any(i.objections.values()):
            decor.ecouter(Agent.INTELLIGENCE, dire_les_objections(i), "objections")
            barres(
                "objections",
                [(ui.OBJECTIONS[o], n) for o, n in i.objections.items()],
                "conversations",
            )
        else:
            st.info("Aucune objection repérée.")
    with carte(droite, "paiements", "Paiements par statut", "Tous les paiements sont simulés."):
        if any(i.paiements.values()):
            barres("paiements", [(ui.STATUTS[s][0], n) for s, n in i.paiements.items()], "demandes")
        else:
            st.info("Aucune demande de paiement.")

    gauche, droite = st.columns(2, gap="medium")
    with carte(
        gauche,
        "satisfaction",
        "Satisfaction des clients",
        "Sentiment estimé par Iris en fin de conversation.",
    ):
        if any(i.satisfaction.values()):
            afficher_satisfaction(i)
        else:
            st.info("Aucune conversation analysée.")
    with carte(
        droite,
        "alertes",
        "Alertes par type",
        "Ce qu'Aegis (Security) a bloqué ou signalé. Le détail est sur la page Validation.",
    ):
        alertes = [(ui.REGLES[r], n) for r, n in i.alertes.items() if n]
        if alertes:
            barres("alertes", alertes, "alertes")
        else:
            st.info("Aucune alerte.")


# --- Boucle d'amélioration ---


def situation() -> tuple:
    """Change avec les chiffres, le script ou les recommandations.

    Un échec ne vaut que pour une situation. L'effacer dès le premier affichage ne marche
    pas : la page se redessine seule juste après, et personne n'aurait le temps de le lire.
    """
    nombre = ui.lire_ligne("SELECT COUNT(*) FROM recommandations")
    return (*ui.lire_ligne(VERSION_DES_CHIFFRES), *nombre)


def demander_recommandation() -> None:
    """Aucune commande Streamlit ici : un deuxième clic pourrait couper l'appel au modèle."""
    demande.en_cours, demande.echec = True, None
    try:
        ui.orchestrateur().demander_recommandation(compte)
    except ErreurLLM:
        demande.echec = situation()
    finally:
        demande.en_cours = False


def afficher_recommandations() -> None:
    recommandations = ui.recommandations()
    if any(r["a_valider"] for r in recommandations):
        with st.container(key="decider"):
            st.page_link(
                "pages/2_Validation.py",
                label="Décider sur la page Validation",
                icon=":material/verified_user:",
            )
    elif demande.en_cours:
        # Streamlit relance la page sans attendre l'appel en cours : pas de deuxième bouton.
        st.info(ATTENTE, icon=":material/hourglass_top:")
    elif st.button("Demander une recommandation", icon=":material/lightbulb:", type="primary"):
        with st.spinner(ATTENTE):
            demander_recommandation()
        st.rerun()
    if demande.echec == situation():
        st.warning(SANS_REPONSE[config.MODE_LLM])
    if not recommandations:
        return
    derniere, *anciennes = recommandations
    ui.badge_recommandation(derniere)
    ui.detail_recommandation(derniere)
    if anciennes:
        with st.expander(f"Recommandations précédentes ({len(anciennes)})"):
            for r in anciennes:
                ui.badge_recommandation(r)
                st.text(r["proposition"])


def afficher_version(v: VersionScript) -> None:
    nom = f"Version {v.version}{', active' if v.active else ''}"
    if v.taux_conversion is None:
        st.progress(0, f"{nom} : pas encore utilisée")
        return
    ventes = f"{v.ventes} vente{'s' if v.ventes > 1 else ''}"
    conversations = f"{v.conversations} conversation{'s' if v.conversations > 1 else ''}"
    st.progress(
        v.taux_conversion,
        f"{nom} : {pourcentage(v.taux_conversion)}, {ventes} sur {conversations}",
    )


def afficher_amelioration(i: Indicateurs) -> None:
    gauche, droite = st.columns([3, 2], gap="medium")
    with carte(
        gauche,
        "strategie",
        "Améliorer le script de vente",
        "Helix (Business Strategy) lit les chiffres, jamais les paroles des clients. Un humain"
        " décide.",
    ):
        afficher_recommandations()
    with carte(
        droite,
        "versions",
        "Conversion par version du script",
        "Données simulées : cette comparaison montre le mécanisme, elle ne prouve pas un gain.",
    ):
        for version in i.par_version:
            afficher_version(version)


# --- Tableau et journal ---


def afficher_jours(i: Indicateurs) -> None:
    with st.expander("Voir les chiffres jour par jour"):
        st.dataframe(
            [
                {
                    "Jour": f"{j.jour:%d/%m/%Y}",
                    "Conversations": j.conversations,
                    "Ventes": j.ventes,
                    "Encaissé": ui.dt(j.encaisse),
                    "Engagé": ui.dt(j.engage),
                }
                for j in reversed(i.par_jour)
            ],
            hide_index=True,
        )


@st.fragment
def afficher_journal() -> None:
    st.subheader("Journal des agents")
    st.caption("Chaque action est enregistrée. Personne ne peut modifier ni effacer une ligne.")
    types = [ligne["type"] for ligne in ui.lire("SELECT DISTINCT type FROM evenements")]
    libelles = {t: ui.ACTIONS.get(t, t) for t in types}
    colonne_agent, colonne_type = st.columns(2)
    agent = colonne_agent.selectbox("Agent", [TOUS, *AGENTS.values()])
    action = colonne_type.selectbox("Action", [TOUS, *sorted(libelles.values())])

    agent_id = next((a for a, nom in AGENTS.items() if nom == agent), None)
    type_ = next((t for t, nom in libelles.items() if nom == action), None)
    evenements = ui.lire(
        "SELECT horodatage, emetteur, type, contenu, COUNT(*) OVER () AS total FROM evenements"
        " WHERE (?1 IS NULL OR emetteur = ?1) AND (?2 IS NULL OR type = ?2)"
        " ORDER BY numero DESC LIMIT ?3",
        agent_id, type_, NB_EVENEMENTS,
    )  # fmt: skip
    if not evenements:
        st.info("Aucun événement ne correspond à ces deux filtres.")
        return
    st.dataframe(
        [
            {
                "Date": ui.date_heure(e["horodatage"]),
                "Agent": AGENTS[e["emetteur"]],
                "Action": libelles.get(e["type"], e["type"]),
                "Détail": e["contenu"],
            }
            for e in evenements
        ],
        hide_index=True,
    )
    if evenements[0]["total"] > NB_EVENEMENTS:
        st.caption(
            f"Les {NB_EVENEMENTS} événements les plus récents, sur {evenements[0]['total']}."
        )


# --- Page ---

ui.entete(
    "Dashboard",
    "Données simulées. Quanta (Financial Analyst) fait tous les calculs en SQL, sans modèle de"
    " langage. La page se met à jour seule.",
    [Agent.ANALYST, Agent.PAYMENT],
)
compte = ui.exiger(Role.RESPONSABLE)
# Un objet simple : `st.session_state` peut interrompre la page pendant un double clic.
demande = st.session_state.setdefault("demande", SimpleNamespace(en_cours=False, echec=None))
evenement, en_cours = dernier_evenement(), demande.en_cours
indicateurs = indicateurs_a_jour()
if indicateurs.par_jour:
    vue, chiffres = st.columns([7, 2], gap="medium")
    with vue:
        scene.afficher(
            indicateurs.par_jour,
            [
                tuple(e)
                for e in ui.lire(
                    "SELECT emetteur, destinataire, COUNT(*) FROM evenements GROUP BY 1, 2"
                )
            ],
        )
        if len(indicateurs.par_jour) > scene.JOURS_AFFICHES:
            st.caption(f"La scène montre les {scene.JOURS_AFFICHES} derniers jours.")
        afficher_jours(indicateurs)
    with chiffres:
        afficher_chiffres(indicateurs)
    afficher_graphiques(indicateurs)
    afficher_amelioration(indicateurs)
else:
    st.info("Aucune conversation pour l'instant. Elles commencent quand un client écrit à Ora.")
    afficher_chiffres(indicateurs)
with st.container(key="panneau_journal"):
    afficher_journal()
surveiller(evenement, en_cours)
