"""Joue la démonstration avec les vrais modèles et garde leurs réponses pour le mode hors ligne.

    .venv\\Scripts\\python -m demo.enregistrer

La base de l'application n'est pas touchée : tout se passe dans une base temporaire.
Rien n'est écrit si un modèle ne répond pas, ou si la démonstration ne va pas au bout.
Relire ensuite les textes avec `git diff demo/` : le programme ne juge pas leur qualité.

La recommandation de Strategy n'est pas enregistrée : un vrai modèle cite des chiffres, et
ils changent pendant la démo. Le script préparé sert donc aussi ici, pour le client 3.
"""

import tempfile
import time
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from agents import customer_intelligence, sales
from core import config, llm
from core.db import connecter, initialiser
from core.llm import ReponseLLM
from core.orchestrator import SCENARIOS, Orchestrateur
from core.schemas import (
    Compte,
    Etape,
    Interet,
    ModePaiement,
    Objection,
    Role,
    StatutPaiement,
)
from data.seed import generer

PAUSE_S = 20  # le quota gratuit de Groq est de 8 000 tokens par minute et par modèle


class DemoRatee(Exception):
    """Un modèle n'a pas répondu, ou sa réponse ne convient pas à la démonstration."""


def jouer(conn) -> dict[str, ReponseLLM]:
    """Joue les trois clients. Renvoie les réponses, avec le nom de leur futur fichier."""
    gardees: dict[str, ReponseLLM] = {}

    def noter(agent, systeme, messages, schema, cles, **options):
        reponse = llm.generer(agent, systeme, messages, schema, cles, **options)
        if reponse.source == "enregistre":
            raise DemoRatee(f"aucun modèle n'a répondu pour {agent}/{cles[0]}")
        print(f"{agent}/{cles[0]} : {reponse.modele}")
        gardees[f"{agent}/{cles[0]}"] = reponse
        return reponse

    def ecrire_comme(client: str, session_id: str) -> list:
        tours = []
        for texte in SCENARIOS[client]:
            time.sleep(PAUSE_S)
            tours.append(orch.recevoir(session_id, texte))
        return tours

    orch = Orchestrateur(conn)
    conseiller, responsable = (
        Compte(id=role, identifiant=role, role=role, client_id=None)
        for role in (Role.CONSEILLER, Role.RESPONSABLE)
    )
    with patch.object(sales, "generer", noter), patch.object(
        customer_intelligence, "generer", noter
    ):
        client1 = orch.demarrer(orch.essayer("Client 1"), "client1")
        accord = ecrire_comme("client1", client1)[-1]
        _exiger(accord.paiement == StatutPaiement.EN_VALIDATION, "le client 1 n'a rien à valider")
        orch.trancher(accord.validation_id, True, conseiller)

        (attaque,) = ecrire_comme("client2", orch.demarrer(orch.essayer("Client 2"), "client2"))
        _exiger(attaque.motif == "injection", "l'attaque du client 2 n'est pas bloquée")

        with patch.object(config, "MODE_LLM", "enregistre"):
            orch.demander_recommandation(responsable)
        script = conn.execute(
            "SELECT id FROM validations WHERE type = 'script' AND decision IS NULL"
        ).fetchone()
        orch.trancher(script["id"], True, responsable)
        ecrire_comme("client3", orch.demarrer(orch.essayer("Client 3"), "client3"))

    _verifier(gardees)
    return gardees


def _verifier(gardees: dict[str, ReponseLLM]) -> None:
    """La démonstration montre bien ce que l'on raconte au jury."""
    accueil, objection, version_2 = (
        gardees[f"sales/{cle}"].objet for cle in ("client1_1", "client1_2", "client3_1")
    )
    _exiger(accueil.formation_id == "AGT-301", "le client 1 ne reçoit pas la bonne formation")
    _exiger(
        accueil.mode_paiement is None and "3 fois" not in accueil.texte,
        "la version 1 du script annonce déjà le paiement en 3 fois",
    )
    _exiger(objection.etape_suggeree == Etape.OBJECTION, "l'étape OBJECTION n'est pas suggérée")
    _exiger(objection.objection_detectee, "l'objection du client 1 n'est pas repérée")
    _exiger(objection.mode_paiement == ModePaiement.TROIS_FOIS, "le 3 fois n'est pas proposé")
    _exiger(
        version_2.mode_paiement == ModePaiement.TROIS_FOIS and "3 fois" in version_2.texte,
        "la version 2 du script n'annonce pas le paiement en 3 fois",
    )
    hesite, fin = (
        gardees[f"customer_intelligence/client1_{moment}"].objet for moment in ("objection", "fin")
    )
    _exiger(hesite.objections == [Objection.PRIX], "l'objection sur le prix n'est pas analysée")
    _exiger(fin.interet == Interet.FORT, "l'intérêt final du client 1 n'est pas fort")


def _exiger(condition: bool, probleme: str) -> None:
    if not condition:
        raise DemoRatee(probleme)


def main() -> None:
    with tempfile.TemporaryDirectory() as dossier:
        with (
            patch.object(config, "MODE_LLM", "reel"),
            closing(connecter(Path(dossier) / "demo.db")) as conn,
        ):
            initialiser(conn)
            generer(conn)
            gardees = jouer(conn)
    for cle, reponse in gardees.items():
        fichier = Path(config.DOSSIER_REPONSES) / f"{cle}.json"
        fichier.write_text(
            reponse.objet.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n"
        )
    print(f"{len(gardees)} réponses enregistrées. Les relire avec : git diff demo/")


if __name__ == "__main__":
    main()
