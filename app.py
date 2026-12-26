"""Accueil de l'application : le récit d'une vente, agent par agent.

    .venv\\Scripts\\streamlit run app.py
"""

import json
from datetime import date

import streamlit as st

from agents.payment import calculer_echeances
from core import config, decor, ui
from core.equipe import AGENTS, EQUIPE, paroles
from core.orchestrator import SCENARIOS
from core.schemas import Agent, Interet, ModePaiement, Objection, Role, Sentiment

LIMITES = [
    "Les paiements, les clients et les chiffres sont simulés.",
    "Un modèle de langage peut mal comprendre un client ou mal classer une objection.",
    "Le filtre peut laisser passer une attaque nouvelle. C'est pourquoi le code vérifie aussi"
    " les droits des agents et les montants.",
    "Un humain valide les paiements sensibles et les changements du script de vente.",
]
MODES = {
    "enregistre": "Mode sans internet : les agents utilisent des réponses enregistrées.",
    "reel": "Mode réel : les agents appellent Gemini et Groq. Un badge signale chaque réponse"
    " du mode secours.",
}
# Boutons du haut de l'accueil, selon le rôle : (texte, page)
ACTIONS = {
    None: [("Parler à Ora", "Client"), ("Se connecter", "Connexion")],
    Role.CLIENT: [("Parler à Ora", "Client"), ("Voir mes achats", "Mes achats")],
    Role.CONSEILLER: [("Voir les demandes", "Validation")],
    Role.RESPONSABLE: [("Voir le dashboard", "Dashboard"), ("Voir les scripts", "Validation")],
}


def reponse(chemin: str) -> dict:
    """Réponse préparée de la démonstration : l'accueil montre la même que la page Client."""
    return json.loads((config.DOSSIER_REPONSES / chemin).read_text(encoding="utf-8"))


def presenter(agent: Agent, texte: str, suite: str) -> dict:
    """Nom, rôle, sens du nom et présentation à voix haute. Un humain n'a pas de voix."""
    membre = EQUIPE.get(agent)
    if membre is None:
        return {"nom": AGENTS[agent], "role": ""}
    dit = f"Je suis {membre.nom}. {membre.sens} {texte} {suite}"
    return {
        "nom": membre.nom, "role": membre.role, "sens": ui.coller(membre.sens), "voix": paroles(agent, dit),
    }  # fmt: skip


def raconter(role: Role | None) -> dict:
    """Le récit suit le client 1. Rien n'y est inventé : tout vient de la démo et de la base.

    Une personne connectée ne voit que les portes qu'elle peut ouvrir.
    """
    offre = reponse("sales/client1_2.json")
    analyse = reponse("customer_intelligence/client1_objection.json")
    conseil = reponse("strategy/demo.json")
    formation = config.CATALOGUE[offre["formation_id"]]
    parts = calculer_echeances(formation.prix, ModePaiement.TROIS_FOIS, date.today())
    # Des comptes simples, lus sans remplir le journal : le vrai calcul est sur le dashboard.
    comptes = ui.lire_ligne(
        "SELECT (SELECT COUNT(*) FROM conversations) AS conversations,"
        " (SELECT COUNT(*) FROM paiements WHERE statut = 'reussi') AS ventes,"
        " (SELECT COUNT(*) FROM alertes) AS alertes,"
        " (SELECT COUNT(*) FROM validations WHERE decision IS NULL) AS a_valider"
    )
    attente = comptes["a_valider"]
    etapes = [
        (
            Agent.SALES,
            "Répondre au client",
            "Je propose une formation et je défends son prix. Je ne peux ni le changer,"
            " ni encaisser.",
            {
                "bulles": [
                    {"auteur": "client", "texte": ui.coller(SCENARIOS["client1"][1])},
                    {"auteur": "sales", "texte": ui.coller(offre["texte"])},
                ]
            },
        ),
        (
            Agent.INTELLIGENCE,
            "Comprendre l'objection",
            "Je relis la conversation et je note ce qui bloque la vente. Je ne parle jamais"
            " au client.",
            {
                "fiche": [
                    ("Besoin", analyse["besoins"][0]),
                    ("Objection", ui.OBJECTIONS[Objection(analyse["objections"][0])]),
                    ("Intérêt", ui.INTERETS[Interet(analyse["interet"])]),
                    ("Sentiment", ui.SENTIMENTS[Sentiment(analyse["sentiment"])]),
                ]
            },
        ),
        (
            Agent.SECURITY,
            "Dire non",
            "Je lis chaque message avant les autres et je compare chaque montant au"
            " catalogue. Sans mon autorisation, aucun paiement ne part.",
            {"attaque": SCENARIOS["client2"][0]},
        ),
        (
            Agent.HUMAIN,
            "Garder la main",
            "Un paiement en 3 fois, ou à partir de"
            f" {ui.dt(config.SEUIL_VALIDATION)}, attend l'accord d'une personne.",
            {"demande": f"{formation.titre}, {ui.dt(formation.prix)} en 3 fois"},
        ),
        (
            Agent.PAYMENT,
            "Encaisser une seule fois",
            "Je vérifie l'autorisation d'Aegis, puis je simule le paiement. Un double clic ne"
            " paie jamais deux fois.",
            {"echeances": [(ui.dt(p.montant), f"le {p.date_prevue:%d/%m/%Y}") for p in parts]},
        ),
        (
            Agent.ANALYST,
            "Compter juste",
            "Je calcule chaque chiffre en SQL, sans modèle de langage. Voici la base en ce"
            " moment, avec des données simulées.",
            {"chiffres": [(nom, comptes[nom]) for nom in ("conversations", "ventes", "alertes")]},
        ),
        (
            Agent.STRATEGY,
            "Apprendre des refus",
            "Je lis les chiffres, jamais les paroles des clients, et je propose un meilleur"
            " script de vente. Aegis le filtre, puis un humain décide. Exemple de conseil :",
            {
                "fiche": [
                    ("Indicateur", conseil["indicateur_justificatif"]),
                    ("Proposition", conseil["proposition"]),
                ]
            },
        ),
    ]
    # Dit à voix haute seulement : ces deux textes annoncent ce qui s'affiche en dessous.
    suites = {
        Agent.ANALYST: f"{comptes['conversations']} conversations, {comptes['ventes']} ventes,"
        f" {comptes['alertes']} alertes.",
        Agent.STRATEGY: conseil["proposition"],
    }
    portes = [
        ("Client", "Discuter", "Jouez un client fictif, ou essayez de manipuler Ora."),
        (
            "Validation",
            "Décider",
            "Pour le conseiller et le responsable."
            + (f" Demandes en attente : {attente}." if attente else " Rien n'attend."),
        ),
        (
            "Dashboard",
            "Mesurer",
            "Pour le responsable : revenu, objections, alertes et journal des agents.",
        ),
    ]
    if role == Role.CLIENT:
        portes.append(("Mes achats", "Suivre", "Vos paiements simulés, échéance par échéance."))
    ouvertes = {nom for _, nom, _, roles in ui.MENU if role in roles}
    return {
        "mode": MODES[config.MODE_LLM],
        "actions": [{"texte": texte, "page": page} for texte, page in ACTIONS[role]],
        "etapes": [
            {"agent": agent, "titre": titre, "texte": texte, "preuve": preuve}
            | presenter(agent, texte, suites.get(agent, ""))
            for agent, titre, texte, preuve in etapes
        ],
        "limites": LIMITES,
        "portes": [
            {"page": page, "titre": titre, "texte": texte}
            for page, titre, texte in portes
            if role is None or page in ouvertes
        ],
    }


ui.ouvrir_page(ui.NOM)
compte = ui.compte_ouvert()
demandee = decor.accueil(raconter(compte and compte.role))
for adresse, nom, _, _ in ui.MENU:
    if nom == demandee:
        st.switch_page(adresse)
