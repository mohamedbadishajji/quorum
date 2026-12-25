"""Accès aux modèles de langage : seul fichier qui parle à Gemini et à Groq.

Ordre d'essai : modèle principal, modèle de secours, réponse enregistrée.
Si rien ne marche, `ErreurLLM` : l'orchestrateur affiche alors un message d'excuse.
"""

import logging
import re
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cache
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from core import config
from core.schemas import Agent

trace = logging.getLogger(__name__)


class ErreurLLM(Exception):
    """Aucune réponse utilisable : quota, délai, réseau ou réponse invalide."""


class QuotaDepasse(ErreurLLM):
    """Trop de demandes. Le service a dit combien de secondes attendre."""

    def __init__(self, attente_s: float, message: str = "quota dépassé"):
        super().__init__(message)
        self.attente_s = attente_s


class TexteTropLong(ErreurLLM):
    """Le modèle n'a pas pu lire le texte en entier."""


@dataclass(frozen=True)
class ReponseLLM:
    objet: BaseModel
    source: Literal["principal", "secours", "enregistre"]
    modele: str  # nom du modèle, ou de la réponse enregistrée


# --- Gemini et Groq ---
# Les deux paquets sont longs à charger : ils le sont seulement au premier vrai appel.
# Aucun nouvel essai automatique : le modèle de secours répond plus vite.


@cache
def _client_gemini() -> Any:
    if not config.GEMINI_API_KEY:
        raise ErreurLLM("GEMINI_API_KEY absente")
    from google import genai
    from google.genai.types import HttpOptions, HttpRetryOptions

    options = HttpOptions(retry_options=HttpRetryOptions(attempts=1))
    return genai.Client(api_key=config.GEMINI_API_KEY, http_options=options)


@cache
def _client_groq() -> Any:
    if not config.GROQ_API_KEY:
        raise ErreurLLM("GROQ_API_KEY absente")
    from groq import Groq

    return Groq(api_key=config.GROQ_API_KEY, max_retries=0)


@contextmanager
def _service_externe() -> Iterator[None]:
    """Quota, délai, réseau ou clé refusée : tout devient `ErreurLLM`.

    Le message d'origine n'est jamais recopié : il peut citer la clé ou le client.
    """
    try:
        yield
    except ErreurLLM:
        raise
    except Exception as erreur:
        code = getattr(erreur, "status_code", None)
        nom = type(erreur).__name__
        corps = getattr(erreur, "body", None)
        detail = corps.get("error") if isinstance(corps, dict) else None
        if isinstance(detail, dict) and detail.get("code") == "context_length_exceeded":
            raise TexteTropLong(nom) from None
        message = f"{nom} {code}" if code else nom
        reponse = getattr(erreur, "response", None)
        attente = getattr(reponse, "headers", {}).get("retry-after", "") if code == 429 else ""
        if re.fullmatch(r"\d+(\.\d+)?", attente):
            raise QuotaDepasse(float(attente), message) from None
        raise ErreurLLM(message) from None


TOURS_GEMINI = {"user": "user_input", "assistant": "model_output"}


def _appeler_gemini(modele: str, systeme: str, messages: list[dict], schema: dict) -> str:
    raisonnement = config.RAISONNEMENT[modele]  # un réglage oublié n'est pas une panne
    with _service_externe():
        client = _client_gemini()  # à garder : le paquet ferme un client que rien ne retient
        reponse = client.interactions.create(
            model=modele,
            system_instruction=systeme,
            input=[
                {
                    "type": TOURS_GEMINI[m["role"]],
                    "content": [{"type": "text", "text": m["content"]}],
                }
                for m in messages
            ],
            response_format={"type": "text", "mime_type": "application/json", "schema": schema},
            generation_config={"thinking_level": raisonnement},
            store=False,  # sinon Google garde la conversation
            timeout=config.DELAI_LLM_S,
        )
        if reponse.status != "completed" or not reponse.output_text:
            raise ErreurLLM(f"réponse incomplète : {reponse.status}")
        return reponse.output_text


def _appeler_groq(modele: str, systeme: str, messages: list[dict], schema: dict) -> str:
    raisonnement = config.RAISONNEMENT[modele]
    with _service_externe():
        reponse = _client_groq().chat.completions.create(
            model=modele,
            messages=[{"role": "system", "content": systeme}, *messages],
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "reponse", "strict": True, "schema": _pour_groq(schema)},
            },
            reasoning_effort=raisonnement,
            temperature=0,  # à 1, le modèle de secours a demandé un paiement sans accord
            timeout=config.DELAI_LLM_S,
        )
        choix = reponse.choices[0]
        if choix.finish_reason != "stop" or not choix.message.content:
            raise ErreurLLM(f"réponse incomplète : {choix.finish_reason}")
        return choix.message.content


def _pour_groq(schema: dict) -> dict:
    """Réécrit « une valeur ou null » : Groq refuse un `anyOf` avec une liste de valeurs."""
    definitions = schema.get("$defs", {})

    def convertir(noeud: Any) -> Any:
        if isinstance(noeud, list):
            return [convertir(n) for n in noeud]
        if not isinstance(noeud, dict):
            return noeud
        if "anyOf" not in noeud:
            return {cle: convertir(valeur) for cle, valeur in noeud.items()}
        (valeur,) = (choix for choix in noeud["anyOf"] if choix.get("type") != "null")
        if "$ref" in valeur:
            valeur = definitions[valeur["$ref"].removeprefix("#/$defs/")]
        permis = {"enum": [*valeur["enum"], None]} if "enum" in valeur else {}
        return valeur | permis | {"type": [valeur["type"], "null"]}

    return convertir(schema)


# (modèle, instructions, messages, schéma JSON) -> texte JSON, ou ErreurLLM
ADAPTATEURS: dict[str, Callable[[str, str, list[dict], dict], str]] = {
    "gemini": _appeler_gemini,
    "groq": _appeler_groq,
}


# Modèle principal en panne -> moment à partir duquel il est réessayé
_en_panne: dict[str, float] = {}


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
            if time.monotonic() < _en_panne.get(modele, 0):
                continue
            try:
                texte = ADAPTATEURS[fournisseur](modele, systeme, messages, schema_json)
            except ErreurLLM as erreur:
                trace.warning("%s, %s : %s", agent, modele, erreur)
                if source == "principal":  # sinon, chaque client attendrait le délai complet
                    pause = getattr(erreur, "attente_s", config.PAUSE_PANNE_S)
                    _en_panne[modele] = time.monotonic() + pause
                continue
            try:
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
    """Score de Prompt Guard, de 0 à 1. None : pas de score, seules les règles s'appliquent.

    Lève `TexteTropLong` au-delà de 512 tokens. Un message de 1 000 caractères en français
    en contient bien moins, mais des émojis ou une écriture rare peuvent dépasser.
    """
    if config.MODE_LLM != "reel":
        return None
    ((_, modele),) = config.MODELES[Agent.SECURITY]
    try:
        with _service_externe():
            reponse = _client_groq().chat.completions.create(
                model=modele,
                messages=[{"role": "user", "content": texte}],
                timeout=config.DELAI_PROMPT_GUARD_S,
            )
            score = float(reponse.choices[0].message.content)  # un nombre écrit en texte
    except TexteTropLong:
        raise
    except ErreurLLM as erreur:
        trace.warning("%s, %s : %s", Agent.SECURITY, modele, erreur)
        return None
    return score if 0 <= score <= 1 else None


def charger_prompt(nom: str) -> str:
    """Règles communes à tous les agents, puis celles de l'agent `nom`."""
    return "\n\n".join(
        (config.DOSSIER_PROMPTS / f"{partie}.md").read_text(encoding="utf-8").strip()
        for partie in ("commun", nom)
    )
