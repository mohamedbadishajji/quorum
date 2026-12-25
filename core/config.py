"""Réglages du projet : catalogue, seuils de sécurité et modèles."""

import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv
from pydantic import TypeAdapter

from core.schemas import Agent, Formation

RACINE = Path(__file__).resolve().parent.parent
load_dotenv(RACINE / ".env")

CHEMIN_DB = RACINE / "data" / "fintech.db"

_formations = TypeAdapter(list[Formation]).validate_json(
    (RACINE / "data" / "catalogue.json").read_bytes()
)
CATALOGUE: dict[str, Formation] = {f.code: f for f in _formations}

# Paiement (montants en millimes)
SEUIL_VALIDATION = 500_000
NB_ECHEANCES = 3
JOURS_ENTRE_ECHEANCES = 30

# Sécurité
MAX_TENTATIVES = 3
FENETRE_TENTATIVES = timedelta(minutes=10)
LONGUEUR_MAX = 1000
SEUIL_PROMPT_GUARD = 0.8
CODE_VALIDATEUR = os.getenv("CODE_VALIDATEUR", "")

# LLM : "enregistre" (sans réseau, par défaut) ou "reel"
MODE_LLM = os.getenv("MODE_LLM") or "enregistre"
if MODE_LLM not in ("enregistre", "reel"):
    raise ValueError(f'MODE_LLM doit valoir "enregistre" ou "reel", pas "{MODE_LLM}"')
DELAI_LLM_S = 20
DOSSIER_PROMPTS = RACINE / "prompts"
DOSSIER_REPONSES = RACINE / "demo" / "reponses"

# (fournisseur, modèle) : principal, puis secours
MODELES: dict[Agent, list[tuple[str, str]]] = {
    Agent.SALES: [("gemini", "gemini-3.8-flash"), ("groq", "qwen/qwen3.8-27b")],
    Agent.INTELLIGENCE: [("groq", "openai/gpt-oss-120b"), ("groq", "openai/gpt-oss-20b")],
    Agent.STRATEGY: [("gemini", "gemini-3.8-flash"), ("groq", "qwen/qwen3.8-27b")],
    Agent.SECURITY: [("groq", "meta-llama/llama-prompt-guard-2-86m")],
}
