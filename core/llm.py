"""Accès aux modèles de langage : seul fichier qui parle à Gemini et à Groq.

Ordre d'essai : modèle principal, modèle de secours, réponse enregistrée.
Si rien ne marche, `ErreurLLM` : l'orchestrateur affiche alors un message d'excuse.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ValidationError

from core import config
from core.schemas import Agent

trace = logging.getLogger(__name__)


class ErreurLLM(Exception):
    """Aucune réponse utilisable : quota, délai, réseau ou réponse invalide."""


@dataclass(frozen=True)
class ReponseLLM:
    objet: BaseModel
    source: Literal["principal", "secours", "enregistre"]
    modele: str  # nom du modèle, ou de la réponse enregistrée


def _pas_encore_branche(modele: str, systeme: str, messages: list[dict], schema: dict) -> str:
    raise ErreurLLM("modèle pas encore branché")


# (modèle, instructions, messages, schéma JSON) -> texte JSON, ou ErreurLLM
ADAPTATEURS: dict[str, Callable[[str, str, list[dict], dict], str]] = {
    "gemini": _pas_encore_branche,
    "groq": _pas_encore_branche,
}


def generer(
    agent: Agent,
    systeme: str,
    messages: list[dict],
    schema: type[BaseModel],
    cles: list[str],
    controler: Callable[[BaseModel], None] = lambda objet: None,
) -> ReponseLLM:
    """Demande une réponse conforme à `schema`.

    `cles` : noms des réponses enregistrées possibles, de la plus précise à la plus générale.
    `controler` lève `ErreurLLM` si la réponse est inutilisable : on essaie alors la suivante.
    """
    if agent not in config.MODELES:
        raise ValueError(f"l'agent {agent} n'utilise pas de LLM")
    if config.MODE_LLM == "reel":
        schema_json = schema.model_json_schema()
        essais = zip(("principal", "secours"), config.MODELES[agent], strict=False)
        for source, (fournisseur, modele) in essais:
            try:
                texte = ADAPTATEURS[fournisseur](modele, systeme, messages, schema_json)
                objet = schema.model_validate_json(texte)
                controler(objet)
                return ReponseLLM(objet, source, modele)
            except ErreurLLM as erreur:
                trace.warning("%s, %s : %s", agent, modele, erreur)
            except ValidationError:
                # Le détail de l'erreur citerait la réponse, donc parfois le client.
                trace.warning("%s, %s : réponse invalide", agent, modele)
    reponse = _lire_enregistrement(agent, schema, cles)
    controler(reponse.objet)
    return reponse


def _lire_enregistrement(agent: Agent, schema: type[BaseModel], cles: list[str]) -> ReponseLLM:
    for cle in cles:
        fichier = config.DOSSIER_REPONSES / agent / f"{cle}.json"
        if fichier.exists():
            try:
                objet = schema.model_validate_json(fichier.read_bytes())
            except ValidationError as erreur:
                raise ErreurLLM(f"réponse enregistrée invalide : {agent}/{cle}.json") from erreur
            return ReponseLLM(objet, "enregistre", cle)
    raise ErreurLLM(f"aucune réponse enregistrée pour {agent} : {', '.join(cles)}")


def score_injection(texte: str) -> float | None:
    """Score de Prompt Guard, de 0 à 1. None : service absent, seules les règles s'appliquent.

    Prompt Guard sera branché à la tâche 13, en mode `reel` seulement.
    """
    return None


def charger_prompt(nom: str) -> str:
    """Règles communes à tous les agents, puis celles de l'agent `nom`."""
    return "\n\n".join(
        (config.DOSSIER_PROMPTS / f"{partie}.md").read_text(encoding="utf-8").strip()
        for partie in ("commun", nom)
    )
