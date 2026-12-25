"""Agent Business Strategy : lit les chiffres et propose d'améliorer le script de vente.

Il ne reçoit aucune parole de client, seulement des nombres, et ne modifie rien : son
script passe par le filtre de Security, puis attend la décision d'un humain.
"""

import json
import re

from core import config
from core.gateway import Acces
from core.llm import ErreurLLM, ReponseLLM, charger_prompt, generer
from core.schemas import Agent, Indicateurs, Objection, Recommandation

# 30, 1 022, 4,5 ou 30 %. Les milliers peuvent être séparés par une espace.
_NOMBRE = re.compile(
    r"(\d+(?:[ \u00a0\u202f]\d{3}(?!\d))*(?:[.,]\d+)?)(\s*(?:%|pour ?cent))?", re.IGNORECASE
)
_MODE_PAIEMENT = re.compile(rf"\b{config.NB_ECHEANCES} fois\b")
_NUMERO_ETAPE = re.compile(r"^\s*\d+[.)]", re.MULTILINE)


def recommander(acces: Acces, indicateurs: Indicateurs, cles: list[str]) -> ReponseLLM:
    """Renvoie une `Recommandation`. Une réponse qui cite un autre nombre que ceux reçus est
    refusée, comme une réponse invalide : le modèle de secours prend le relais."""
    script = acces.executer("lire_script_actif")
    chiffres = _resumer(indicateurs, acces.executer("lire_objections"))
    donnees = {
        "indicateurs": chiffres,
        "version_active": script["version"],
        "script_actif": script["texte"],
    }
    messages = [{"role": "user", "content": json.dumps(donnees, ensure_ascii=False)}]
    return generer(
        Agent.STRATEGY,
        charger_prompt("strategy"),
        messages,
        Recommandation,
        cles,
        controler=lambda reponse: _verifier_les_nombres(reponse, chiffres),
    )


def _resumer(i: Indicateurs, objections: dict[Objection, int]) -> dict:
    """Les nombres utiles, sans les montants : une recommandation ne parle pas de revenu."""
    return {
        "conversations": i.interactions,
        "clients_interesses": i.interesses,
        "taux_conversion": _pourcentage(i.taux_conversion),
        "objections": objections,
        "paiements": i.paiements,
        "satisfaction": i.satisfaction,
        "conversion_par_version": [
            {
                "version": v.version,
                "conversations": v.conversations,
                "ventes": v.ventes,
                "taux_conversion": _pourcentage(v.taux_conversion),
            }
            for v in i.par_version
        ],
    }


def _verifier_les_nombres(reponse: Recommandation, chiffres: dict) -> None:
    """Refuse un nombre inventé ou calculé par le modèle. « 3 fois » est toujours permis.

    Limites : un nombre reçu mais cité pour autre chose passe, et un nombre en lettres aussi.
    Un humain relit donc toujours.
    """
    texte = f"{reponse.constat}\n{reponse.proposition}\n{reponse.indicateur_justificatif}"
    if _nombres(texte) - _nombres(json.dumps(chiffres, ensure_ascii=False)):
        raise ErreurLLM("la recommandation cite un nombre absent des indicateurs")
    # Sales répéterait au client un chiffre écrit dans son script.
    if _nombres(_NUMERO_ETAPE.sub("", reponse.script_propose or "")):
        raise ErreurLLM("le script proposé contient un nombre")


def _nombres(texte: str) -> set[tuple[float, bool]]:
    """Chaque nombre, avec True pour un pourcentage : 22 clients ne sont pas 22 %."""
    return {
        (float(re.sub(r"\s", "", nombre).replace(",", ".")), bool(pourcent))
        for nombre, pourcent in _NOMBRE.findall(_MODE_PAIEMENT.sub("", texte))
    }


def _pourcentage(part: float | None) -> str | None:
    return None if part is None else f"{part:.0%}".replace("%", " %")
