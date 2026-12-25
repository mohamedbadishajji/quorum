"""Page Dashboard : indicateurs de Financial Analyst, scène 3D, graphiques et journal."""

from collections.abc import Iterable
from contextlib import closing

import plotly.graph_objects as go
import streamlit as st

from agents.financial_analyst import calculer
from core import config, scene, ui
from core.db import connecter
from core.gateway import Passerelle
from core.schemas import Agent, Indicateurs, Sentiment

# Une seule couleur par graphique : les noms sont écrits sur l'axe. Contrastes vérifiés.
VERT = "#00897b"
COULEURS_SENTIMENTS = {
    Sentiment.POSITIF: VERT,
    Sentiment.NEUTRE: "#6b7f7b",
    Sentiment.NEGATIF: "#b85c14",
}
NB_EVENEMENTS = 200
TOUS = "Tous"


# --- Calcul ---


# Change quand un indicateur a pu changer. Les lignes de ces tables ne sont jamais modifiées,
# sauf le statut d'un paiement. L'identifiant repère une base recréée.
VERSION_DES_CHIFFRES = """
SELECT (SELECT MIN(id) FROM conversations), (SELECT COUNT(*) FROM conversations),
       (SELECT COUNT(*) FROM analyses), (SELECT COUNT(*) FROM alertes),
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
def surveiller(affiche: str | None) -> None:
    """Redessine la page dès qu'un agent agit : vente, alerte ou message."""
    if dernier_evenement() != affiche:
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
        str(sum(i.alertes.values())),
        "Manipulations, montants modifiés, tentatives répétées et actions interdites.",
    )


# --- Graphiques ---


def tracer(figure: go.Figure, nom: str, hauteur: int, bas: int = 0) -> None:
    figure.update_layout(
        height=hauteur,
        margin={"l": 0, "r": 36, "t": 0, "b": bas},
        font={"family": "Source Sans, sans-serif", "size": 16},
        xaxis={"visible": False, "fixedrange": True},
        yaxis={
            "fixedrange": True,
            "autorange": "reversed",
            "automargin": True,
            "ticksuffix": "  ",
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
        legend={"orientation": "h", "y": -0.2, "yanchor": "top", "x": 0, "traceorder": "normal"},
    )
    figure.update_yaxes(visible=False)
    tracer(figure, "satisfaction", 84, bas=44)


def carte(colonne, nom: str, titre: str, legende: str):
    """Une carte du bas de page. Elle se redresse quand elle entre dans l'écran."""
    boite = colonne.container(key=f"carte_{nom}")
    boite.subheader(titre)
    boite.caption(legende)
    return boite


def afficher_graphiques(i: Indicateurs) -> None:
    gauche, droite = st.columns(2, gap="medium")
    with carte(
        gauche,
        "objections",
        "Objections des clients",
        "Nombre de conversations. Objections repérées par Customer Intelligence.",
    ):
        if any(i.objections.values()):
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
        "Sentiment estimé par Customer Intelligence en fin de conversation.",
    ):
        if any(i.satisfaction.values()):
            afficher_satisfaction(i)
        else:
            st.info("Aucune conversation analysée.")
    with carte(
        droite,
        "alertes",
        "Alertes par type",
        "Ce que Security a bloqué ou signalé. Le détail est sur la page Validation.",
    ):
        alertes = [(ui.REGLES[r], n) for r, n in i.alertes.items() if n]
        if alertes:
            barres("alertes", alertes, "alertes")
        else:
            st.info("Aucune alerte.")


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
    agent = colonne_agent.selectbox("Agent", [TOUS, *ui.AGENTS.values()])
    action = colonne_type.selectbox("Action", [TOUS, *sorted(libelles.values())])

    agent_id = next((a for a, nom in ui.AGENTS.items() if nom == agent), None)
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
                "Agent": ui.AGENTS[e["emetteur"]],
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
    "Données simulées. L'agent Financial Analyst fait tous les calculs en SQL, sans modèle de"
    " langage. La page se met à jour seule.",
    [Agent.ANALYST, Agent.PAYMENT],
)
ui.orchestrateur()  # crée la base au premier lancement
evenement = dernier_evenement()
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
else:
    st.info("Aucune conversation pour l'instant. Ouvrez la page Client pour en commencer une.")
    afficher_chiffres(indicateurs)
with st.container(key="panneau_journal"):
    afficher_journal()
surveiller(evenement)
