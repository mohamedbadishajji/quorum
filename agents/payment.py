"""Agent Payment : exécute un paiement simulé, seulement avec l'autorisation de Security.

Aucun vrai paiement et aucun LLM : le résultat est choisi sur la page Client.
"""

from datetime import date, timedelta

from core import config
from core.gateway import Acces, OperationInvalide
from core.schemas import (
    DemandePaiement,
    Echeance,
    ModePaiement,
    ResultatPaiement,
    StatutPaiement,
)


class AutorisationInvalide(Exception):
    """L'autorisation est absente, déjà utilisée, ou ne correspond pas à la demande."""


def calculer_echeances(montant: int, mode: ModePaiement, jour: date) -> list[Echeance]:
    """Découpe un montant en millimes. La dernière échéance absorbe l'arrondi."""
    nombre = config.NB_ECHEANCES if mode == ModePaiement.TROIS_FOIS else 1
    part = montant // nombre
    montants = [part] * (nombre - 1) + [montant - part * (nombre - 1)]
    return [
        Echeance(
            numero=n + 1,
            montant=m,
            date_prevue=jour + timedelta(days=n * config.JOURS_ENTRE_ECHEANCES),
            statut="planifiee",
        )
        for n, m in enumerate(montants)
    ]


def executer(
    acces: Acces,
    demande: DemandePaiement,
    autorisation_id: str | None,
    resultat_simule: StatutPaiement,
    jour: date,
) -> ResultatPaiement:
    """Exécute la demande une seule fois. Un deuxième appel renvoie le premier résultat."""
    echeances = []
    if resultat_simule != StatutPaiement.REFUSE:
        echeances = calculer_echeances(demande.montant_annonce, demande.mode_paiement, jour)
    if resultat_simule == StatutPaiement.REUSSI:
        echeances[0].statut = "payee"
    resultat = ResultatPaiement(
        demande_id=demande.id,
        statut=resultat_simule,
        montant=demande.montant_annonce,  # la passerelle vérifie qu'il est égal au prix autorisé
        echeances=echeances,
    )

    try:
        acces.executer("consommer_autorisation", autorisation_id=autorisation_id, demande=demande)
    except OperationInvalide as erreur:
        raise AutorisationInvalide(str(erreur)) from erreur
    return acces.executer("enregistrer_resultat", resultat=resultat)
