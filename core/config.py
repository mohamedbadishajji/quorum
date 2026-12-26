"""Réglages du projet : catalogue, seuils de sécurité et modèles."""

import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv
from pydantic import TypeAdapter

from core.schemas import Agent, Formation, Role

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
SEUIL_PROMPT_GUARD = 0.5  # mesuré : les scores sont soit sous 0,09, soit au-dessus de 0,99

# Comptes. Un mot de passe vide ferme le compte du conseiller ou du responsable.
MOTS_DE_PASSE = {
    Role.CONSEILLER: os.getenv("MOT_DE_PASSE_CONSEILLER", ""),
    Role.RESPONSABLE: os.getenv("MOT_DE_PASSE_RESPONSABLE", ""),
}
MOT_DE_PASSE_MIN = 8
MOT_DE_PASSE_MAX = 128
MAX_ECHECS = 5
DUREE_BLOCAGE = timedelta(minutes=15)

# LLM : "enregistre" (sans réseau, par défaut) ou "reel"
MODE_LLM = os.getenv("MODE_LLM") or "enregistre"
if MODE_LLM not in ("enregistre", "reel"):
    raise ValueError(f'MODE_LLM doit valoir "enregistre" ou "reel", pas "{MODE_LLM}"')
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
DELAI_LLM_S = 10  # Groq répond en 1 à 2 s : au-delà, mieux vaut changer de modèle
PAUSE_PANNE_S = 120  # un modèle principal en panne n'est pas réessayé avant
DELAI_PROMPT_GUARD_S = 5  # chaque message du client l'attend
DOSSIER_PROMPTS = RACINE / "prompts"
DOSSIER_REPONSES = RACINE / "demo" / "reponses"

# (fournisseur, modèle) : principal, puis secours
MODELES: dict[Agent, list[tuple[str, str]]] = {
    Agent.SALES: [("groq", "qwen/qwen3.8-27b"), ("gemini", "gemini-3.5-flash-lite")],
    Agent.INTELLIGENCE: [("groq", "openai/gpt-oss-120b"), ("groq", "openai/gpt-oss-20b")],
    Agent.STRATEGY: [("gemini", "gemini-3.8-flash"), ("groq", "qwen/qwen3.8-27b")],
    Agent.SECURITY: [("groq", "meta-llama/llama-prompt-guard-2-86m")],
}
# Le plus faible permis par chaque modèle : le client attend la réponse.
RAISONNEMENT = {
    "gemini-3.8-flash": "low",
    "gemini-3.5-flash-lite": "low",
    "qwen/qwen3.8-27b": "none",
    "openai/gpt-oss-120b": "low",
    "openai/gpt-oss-20b": "low",
}
