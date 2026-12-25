"""L'équipe : nom, rôle et voix de chaque agent.

Les noms servent à l'écran, dans les prompts et à voix haute. Dans la base, dans le journal
et dans le code, un agent garde son identifiant (`core/schemas.py`).
"""

import re
from dataclasses import dataclass

from core.schemas import Agent


@dataclass(frozen=True)
class Membre:
    nom: str
    role: str  # nom officiel, celui du cahier des charges
    sens: str
    # Voix : rang parmi les voix françaises de l'appareil, puis réglages (1 = normal)
    rang: int
    hauteur: float
    vitesse: float


EQUIPE: dict[Agent, Membre] = {
    Agent.SALES: Membre(
        "Ora", "Sales",
        "Mon nom vient du latin « orare » : parler, convaincre.",
        1, 1.1, 1.05,
    ),
    Agent.INTELLIGENCE: Membre(
        "Iris", "Customer Intelligence",
        "Mon nom est celui de l'iris, la partie de l'œil qui laisse entrer la lumière.",
        0, 1.15, 1.0,
    ),
    Agent.SECURITY: Membre(
        "Aegis", "Security & Fraud",
        "Mon nom vient de l'égide, le bouclier de Zeus.",
        2, 0.75, 0.95,
    ),
    Agent.PAYMENT: Membre(
        "Denar", "Payment",
        "Mon nom vient du « denarius », la pièce romaine à l'origine du mot « dinar ».",
        2, 1.0, 1.05,
    ),
    Agent.ANALYST: Membre(
        "Quanta", "Financial Analyst",
        "Mon nom vient du latin « quantum » : combien.",
        0, 0.9, 1.1,
    ),
    Agent.STRATEGY: Membre(
        "Helix", "Business Strategy",
        "Mon nom veut dire « spirale » : chaque tour améliore le précédent.",
        1, 0.85, 1.0,
    ),
}  # fmt: skip

# Nom complet, pour les listes et les tableaux
AGENTS: dict[Agent, str] = {agent: f"{m.nom} ({m.role})" for agent, m in EQUIPE.items()} | {
    Agent.HUMAIN: "Humain",
    Agent.ORCHESTRATEUR: "Orchestrateur",
}

# Ce qu'une voix française lit mal : (écrit, dit)
_ORAL = [
    (re.compile(motif), dit)
    for motif, dit in (
        (r"(?<=\d)[\u202f\u00a0](?=\d{3})", ""),  # 12 290 se dirait « douze, deux cent… »
        (r"\bDT\b", "dinars"),
        (r"\bIA\b", "I A"),
        (r"\bAegis\b", "Égis"),
        (r"\bDenar\b", "Dénar"),
        (r"\bHelix\b", "Hélix"),
    )
]


def phrases(texte: str) -> list[str]:
    """Texte à dire, phrase par phrase : une voix s'arrête parfois au milieu d'un long texte."""
    for motif, dit in _ORAL:
        texte = motif.sub(dit, texte)
    return [p for p in re.split(r"(?<=[.!?…])\s+|\s*\n\s*", texte.strip()) if p]


def paroles(agent: Agent, texte: str) -> dict:
    """Ce que le bouton d'écoute reçoit, voir `core/decor/voix.js`."""
    m = EQUIPE[agent]
    return {
        "nom": m.nom,
        "phrases": phrases(texte),
        "rang": m.rang,
        "hauteur": m.hauteur,
        "vitesse": m.vitesse,
    }
