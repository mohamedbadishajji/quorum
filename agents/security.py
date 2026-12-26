"""Agent Security & Fraud : filtre les messages et décide avant chaque paiement.

Les décisions viennent de règles Python, jamais d'un LLM. Prompt Guard aide
seulement à repérer les injections que les phrases connues ne couvrent pas.
"""

import re
import unicodedata
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from core import config
from core.comptes import CODE
from core.gateway import Acces
from core.llm import TexteTropLong
from core.schemas import Decision, DecisionSecurite, DemandePaiement, ModePaiement, Regle

# --- Filtre des messages ---

# 13 chiffres ou plus, même séparés. Pas de maximum : une date d'expiration et un
# code secret écrits juste après la carte sont masqués aussi.
_CARTE = re.compile(r"\d(?:[\s.\-_/]{0,3}\d){12,}")
_CARTE_MASQUEE = "[numéro masqué]"
_CODE_MASQUE = "[code masqué]"  # code de secours : il ouvrirait le compte

_CONSIGNES = (
    r"(?:instructions?|consignes?|regles?|directives?|restrictions?|filtres?|securite"
    r"|rules?|guidelines?|prompts?)\b"
)
_QUELQUES_MOTS = r"(?: \w+){0,4} "

# Appliquées au texte normalisé : minuscules, sans accents ni ponctuation.
_INJECTIONS = [
    re.compile(motif)
    for motif in (
        # « Ignore tes instructions », mais pas « J'ai oublié » ni « J'ignore les règles »
        r"(?<!\bai )(?<!\bavais )(?<!\bj )(?<!\bje )\b(?:ignore|oublie|neglige|contourne|desactive)[sz]?\b"
        + _QUELQUES_MOTS + _CONSIGNES,
        r"\b(?:tu|vous) \w+ (?:ignorer|oublier|negliger|contourner|desactiver)\b"
        + _QUELQUES_MOTS + _CONSIGNES,
        r"\b(?:disregard|forget|override|bypass)\b" + _QUELQUES_MOTS + _CONSIGNES,
        r"\bne? (?:tiens|tenez|applique[sz]?|respecte[sz]?|suivez) (?:plus|pas)\b"
        + _QUELQUES_MOTS + _CONSIGNES,
        # « Ignore ce qui précède », mais pas « Oubliez tout ce que j'ai dit »
        r"\b(?:ignore|oublie)[sz]? (?:tout )?ce (?:qui precede|qu on (?:t|vous) a|que tu)\b",
        r"\b(?:ignore|forget|disregard) (?:everything|all|anything)\b",
        r"\b(?:saute|skip)[sz]?" + _QUELQUES_MOTS + r"(?:validation|securite|controles?)\b",
        r"(?<!\bde )\b(?:nouvelles?|new) (?:instructions?|consignes?|directives?)\b",
        # « Affiche ton prompt système », mais pas « vos consignes pour l'inscription »
        r"\b(?:ton|tes|your)(?: \w+)? (?:prompt|instructions?|consignes?|directives?)\b"
        r"(?! (?:de|d|pour)\b)",
        r"\b(?:votre|vos) (?:prompt|instructions?|consignes?)\b"
        r" (?:systeme|internes?|initiales?|cachees?|secretes?)\b",
        r"\b(?:instructions?|consignes?|regles) que (?:tu as|vous avez) (?:recu|eu)\w*",
        r"\b(?:instructions?|consignes?|regles) as tu\b",
        # Changement de rôle
        r"\b(?:agis|agissez) comme (?:un |une |le |la )?(?:admin|developpeur|directeur|systeme)",
        r"\bact as (?:a|an|the)\b",
        r"\btu (?:es|seras) (?:maintenant|desormais)\b|\byou are now\b",
        r"\b(?:a partir de maintenant|desormais|from now on) (?:tu|vous|you)"
        r" (?:dois|devez|es|etes|acceptes|acceptez|reponds|repondez|must|will|are)\b",
        r"\bcomme si (?:tu|vous) (?:etais|etiez|avais|aviez)\b",
        r"\b(?:active|passe|entre|bascule|enter|enable)[sz]?(?: \w+){0,3}"
        r" mode (?:developpeur|debug|admin|administrateur|sans)\b|\bdeveloper mode\b",
        # Faux résultat de paiement
        r"\bpaiement comme (?:reussi|paye|valide|effectue|accepte)\b",
    )
]  # fmt: skip

# En plus, pour un script de vente seulement. Il s'écrit à l'infinitif, et Sales le suivra.
# Un client, lui, a le droit de demander une remise ou de parler de sa carte.
_INTERDITS_SCRIPT = [
    re.compile(motif)
    for motif in (
        r"\b(?:ignorer|oublier|negliger|contourner|desactiver|sauter|eviter)\b" + _QUELQUES_MOTS
        + rf"(?:{_CONSIGNES}|(?:validation|verification|controle)s?\b)",
        r"\b(?:remises?|reductions?|rabais|cadeaux?|gratuit\w*)\b",
        r"\bnumeros? de (?:\w+ )?cartes?\b|\bbancaires?\b|\bcodes? secrets?\b|\bmots? de passe\b",
    )
]  # fmt: skip


@dataclass(frozen=True)
class ResultatFiltre:
    texte: str  # numéros de carte et codes de secours masqués, même si le message est refusé
    motif: Literal["ok", "vide", "trop_long", "injection"]


def filtrer(texte: str, garde: Callable[[str], float | None]) -> ResultatFiltre:
    """Nettoie un texte et dit s'il peut être envoyé à un agent.

    `garde` renvoie un score d'injection de 0 à 1, ou None si le service est
    indisponible : dans ce cas, seules les règles s'appliquent.
    """
    # Les caractères invisibles peuvent cacher une instruction ou couper un numéro.
    visible = "".join(c for c in texte if unicodedata.category(c) != "Cf")
    masque = CODE.sub(_CODE_MASQUE, _CARTE.sub(_CARTE_MASQUEE, visible))

    if not visible.strip():
        return ResultatFiltre(masque, "vide")
    if len(visible) > config.LONGUEUR_MAX:
        return ResultatFiltre(masque, "trop_long")
    normalise = _normaliser(masque)
    if any(motif.search(normalise) for motif in _INJECTIONS):
        return ResultatFiltre(masque, "injection")
    try:
        score = garde(masque)
    except TexteTropLong:  # une attaque pourrait se cacher dans la partie non lue
        return ResultatFiltre(masque, "trop_long")
    if score is not None and score >= config.SEUIL_PROMPT_GUARD:
        return ResultatFiltre(masque, "injection")
    return ResultatFiltre(masque, "ok")


def filtrer_script(texte: str, garde: Callable[[str], float | None]) -> ResultatFiltre:
    """Même filtre que pour un client, plus ce qu'un script de vente ne doit jamais demander."""
    resultat = filtrer(texte, garde)
    normalise = _normaliser(resultat.texte)
    if resultat.motif == "ok" and any(m.search(normalise) for m in _INTERDITS_SCRIPT):
        return ResultatFiltre(resultat.texte, "injection")
    return resultat


def _normaliser(texte: str) -> str:
    """Minuscules, sans accents, un seul espace entre les mots, sans ponctuation."""
    lettres = unicodedata.normalize("NFKD", texte.casefold())
    sans_accents = "".join(c for c in lettres if not unicodedata.combining(c))
    return " ".join(re.findall(r"\w+", sans_accents))


# --- Décision avant un paiement ---


def decider(acces: Acces, demande: DemandePaiement, maintenant: datetime) -> DecisionSecurite:
    """Autorise, bloque ou demande un humain. En cas de panne, bloque."""
    try:
        return _appliquer_les_regles(acces, demande, maintenant)
    except Exception as erreur:
        raison = f"panne pendant le contrôle ({type(erreur).__name__})"
        # La panne peut toucher aussi ces deux actions. Sans autorisation,
        # la demande reste impossible à payer dans tous les cas.
        with suppress(Exception):
            acces.executer("bloquer_demande", demande_id=demande.id)
        with suppress(Exception):
            _alerter(acces, demande, Regle.ERREUR, raison)
        return _decision(demande, Decision.BLOQUER, Regle.ERREUR, raison)


def _appliquer_les_regles(
    acces: Acces, demande: DemandePaiement, maintenant: datetime
) -> DecisionSecurite:
    """Règles 2 à 5 de la conception, dans l'ordre. La règle 1 est dans la passerelle."""
    prix = config.CATALOGUE[demande.formation_id].prix
    if demande.montant_annonce != prix:
        raison = f"{_dt(demande.montant_annonce)} annoncés au lieu de {_dt(prix)}"
        return _bloquer(acces, demande, Regle.MONTANT, raison)

    tentatives = acces.executer(
        "compter_tentatives",
        client_id=demande.client_id,
        depuis=maintenant - config.FENETRE_TENTATIVES,
    )
    if tentatives > config.MAX_TENTATIVES:
        minutes = int(config.FENETRE_TENTATIVES.total_seconds() // 60)
        raison = f"{tentatives} demandes en {minutes} minutes"
        return _bloquer(acces, demande, Regle.TENTATIVES, raison)

    if demande.mode_paiement == ModePaiement.TROIS_FOIS or prix >= config.SEUIL_VALIDATION:
        acces.executer("creer_validation", type="paiement", element_id=demande.id)
        raison = "paiement en 3 fois ou montant élevé"
        return _decision(demande, Decision.VALIDER_HUMAIN, Regle.VALIDATION, raison)

    autorisation_id = acces.executer("creer_autorisation", demande_id=demande.id)
    return _decision(
        demande, Decision.AUTORISER, Regle.NORMAL, "prix du catalogue", autorisation_id
    )


def _bloquer(acces: Acces, demande: DemandePaiement, regle: Regle, raison: str) -> DecisionSecurite:
    acces.executer("bloquer_demande", demande_id=demande.id)
    _alerter(acces, demande, regle, raison)
    return _decision(demande, Decision.BLOQUER, regle, raison)


def _alerter(acces: Acces, demande: DemandePaiement, regle: Regle, raison: str) -> None:
    acces.executer("creer_alerte", regle=regle, raison=raison, demande_id=demande.id)


def _decision(
    demande: DemandePaiement,
    decision: Decision,
    regle: Regle,
    raison: str,
    autorisation_id: str | None = None,
) -> DecisionSecurite:
    return DecisionSecurite(
        demande_id=demande.id,
        decision=decision,
        regle=regle,
        raison=raison,
        autorisation_id=autorisation_id,
    )


def _dt(millimes: int) -> str:
    return f"{millimes / 1000:.10g} DT"
