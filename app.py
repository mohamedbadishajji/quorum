"""Accueil de l'application : le récit d'une vente, agent par agent.

    .venv\\Scripts\\streamlit run app.py
"""

import json
from datetime import date

from agents.payment import calculer_echeances
from core import config, decor, ui
from core.orchestrator import SCENARIOS
from core.schemas import Agent, Interet, ModePaiement, Objection, Sentiment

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


def reponse(chemin: str) -> dict:
    """Réponse préparée de la démonstration : l'accueil montre la même que la page Client."""
    return json.loads((config.DOSSIER_REPONSES / chemin).read_text(encoding="utf-8"))


def raconter() -> dict:
    """Le récit suit le client 1. Rien n'y est inventé : tout vient de la démo et de la base."""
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
            "Sales propose une formation et défend son prix. Il ne peut ni le changer,"
            " ni encaisser.",
            {
                "bulles": [
                    {"auteur": "client", "texte": SCENARIOS["client1"][1]},
                    {"auteur": "sales", "texte": offre["texte"]},
                ]
            },
        ),
        (
            Agent.INTELLIGENCE,
            "Comprendre l'objection",
            "Un deuxième agent lit la conversation et note ce qui bloque la vente.",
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
            "Security lit chaque message avant les autres et compare chaque montant au"
            " catalogue. Sans son autorisation, aucun paiement ne part.",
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
            "Payment vérifie l'autorisation, puis simule le paiement. Un double clic ne paie"
            " jamais deux fois.",
            {"echeances": [(ui.dt(p.montant), f"le {p.date_prevue:%d/%m/%Y}") for p in parts]},
        ),
        (
            Agent.ANALYST,
            "Compter juste",
            "Financial Analyst calcule chaque chiffre en SQL, sans modèle de langage. Voici la"
            " base en ce moment, avec des données simulées.",
            {"chiffres": [(nom, comptes[nom]) for nom in ("conversations", "ventes", "alertes")]},
        ),
        (
            Agent.STRATEGY,
            "Apprendre des refus",
            "Business Strategy lit les chiffres, jamais les paroles des clients, et propose un"
            " meilleur script de vente. Security le filtre, puis un humain décide. Exemple de"
            " conseil :",
            {
                "fiche": [
                    ("Indicateur", conseil["indicateur_justificatif"]),
                    ("Proposition", conseil["proposition"]),
                ]
            },
        ),
    ]
    return {
        "mode": MODES[config.MODE_LLM],
        "etapes": [
            {"agent": agent, "nom": ui.AGENTS[agent], "titre": titre, "texte": texte, "preuve": p}
            for agent, titre, texte, p in etapes
        ],
        "limites": LIMITES,
        "portes": [
            {
                "page": "Client",
                "titre": "Discuter",
                "texte": "Jouez le client 1, ou essayez de manipuler l'agent.",
            },
            {
                "page": "Validation",
                "titre": "Décider",
                "texte": f"Demandes en attente : {attente}." if attente else "Rien à valider.",
            },
            {
                "page": "Dashboard",
                "titre": "Mesurer",
                "texte": "Revenu, objections, alertes et journal des agents.",
            },
        ],
    }


ui.ouvrir_page(ui.NOM)
ui.orchestrateur()  # crée la base au premier lancement
decor.accueil(raconter())
