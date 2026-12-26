from datetime import date

import pytest

from agents.payment import AutorisationInvalide, calculer_echeances, executer
from agents.security import decider
from conftest import MAINTENANT, compter
from core.gateway import ActionInterdite
from core.schemas import Agent, Decision, ModePaiement, StatutPaiement

JOUR = MAINTENANT.date()
COMPTANT, TROIS_FOIS = ModePaiement.COMPTANT, ModePaiement.TROIS_FOIS
REUSSI, REFUSE, EN_ATTENTE = (
    StatutPaiement.REUSSI,
    StatutPaiement.REFUSE,
    StatutPaiement.EN_ATTENTE,
)


@pytest.fixture
def payment(p):
    return p.pour(Agent.PAYMENT)


@pytest.fixture
def autoriser(p):
    """Donne l'autorisation de Security pour une demande et renvoie son identifiant."""

    def _autoriser(demande_id="d1"):
        return p.pour(Agent.SECURITY).executer("creer_autorisation", demande_id=demande_id)

    return _autoriser


def statut(conn, demande_id="d1"):
    sql = "SELECT statut FROM paiements WHERE demande_id = ?"
    return conn.execute(sql, (demande_id,)).fetchone()["statut"]


# --- Échéances ---


def test_echeances_exactes():
    assert [e.montant for e in calculer_echeances(900_000, TROIS_FOIS, JOUR)] == [300_000] * 3
    assert [e.montant for e in calculer_echeances(290_000, TROIS_FOIS, JOUR)] == [
        96_666, 96_666, 96_668,
    ]  # fmt: skip
    assert [e.montant for e in calculer_echeances(290_000, COMPTANT, JOUR)] == [290_000]


def test_dates_des_echeances():
    echeances = calculer_echeances(900_000, TROIS_FOIS, JOUR)
    assert [e.numero for e in echeances] == [1, 2, 3]
    assert [e.date_prevue for e in echeances] == [
        date(2027, 1, 15), date(2027, 2, 14), date(2027, 3, 16),
    ]  # fmt: skip


# --- Résultat simulé ---


@pytest.mark.parametrize("mode,resultat,attendu", [
    (TROIS_FOIS, REUSSI,     ["payee", "planifiee", "planifiee"]),
    (TROIS_FOIS, EN_ATTENTE, ["planifiee"] * 3),
    (TROIS_FOIS, REFUSE,     []),
    (COMPTANT,   REUSSI,     ["payee"]),
    (COMPTANT,   EN_ATTENTE, ["planifiee"]),
    (COMPTANT,   REFUSE,     []),
])  # fmt: skip
def test_resultat_simule(conn, payment, demander, autoriser, mode, resultat, attendu):
    demande = demander(mode=mode)
    r = executer(payment, demande, autoriser(), resultat, JOUR)
    assert (r.demande_id, r.statut, r.montant) == ("d1", resultat, 900_000)
    assert [e.statut for e in r.echeances] == attendu
    assert statut(conn) == resultat
    enregistrees = conn.execute("SELECT statut FROM echeances ORDER BY numero").fetchall()
    assert [e["statut"] for e in enregistrees] == attendu


# --- Autorisation ---


@pytest.mark.parametrize("autorisation_id", ["inventee", None])
def test_sans_autorisation_refuse(conn, payment, demander, autorisation_id):
    with pytest.raises(AutorisationInvalide):
        executer(payment, demander(), autorisation_id, REUSSI, JOUR)
    assert compter(conn, "echeances") == 0
    assert statut(conn) == "en_validation"


def test_autorisation_d_une_autre_demande(conn, payment, demander, autoriser):
    demande_1 = demander("d1")
    demander("d2")
    with pytest.raises(AutorisationInvalide):
        executer(payment, demande_1, autoriser("d2"), REUSSI, JOUR)
    assert compter(conn, "echeances") == 0
    assert compter(conn, "autorisations", utilisee=1) == 0


def test_demande_bloquee_apres_autorisation(conn, p, payment, demander, autoriser):
    demande, autorisation_id = demander(), autoriser()
    p.pour(Agent.SECURITY).executer("bloquer_demande", demande_id="d1")
    with pytest.raises(AutorisationInvalide):
        executer(payment, demande, autorisation_id, REUSSI, JOUR)
    assert statut(conn) == "bloque"


def test_un_autre_agent_ne_peut_pas_payer(conn, p, demander, autoriser):
    demande, autorisation_id = demander(), autoriser()
    for agent in set(Agent) - {Agent.PAYMENT}:
        with pytest.raises(ActionInterdite):
            executer(p.pour(agent), demande, autorisation_id, REUSSI, JOUR)
    assert compter(conn, "echeances") == 0


def test_double_execution_un_seul_paiement(conn, payment, demander, autoriser):
    demande, autorisation_id = demander(), autoriser()
    premier = executer(payment, demande, autorisation_id, REUSSI, JOUR)
    second = executer(payment, demande, autorisation_id, REFUSE, date(2027, 6, 1))
    assert second == premier
    assert compter(conn, "echeances") == 3
    assert statut(conn) == "reussi"


# --- Jalon A : Security, humain et Payment ensemble ---


def test_paiement_en_trois_fois_avec_accord_humain(conn, p, payment, demander, autoriser, horloge):
    demande = demander()
    decision = decider(p.pour(Agent.SECURITY), demande, horloge())
    assert decision.decision == Decision.VALIDER_HUMAIN
    with pytest.raises(AutorisationInvalide):
        executer(payment, demande, decision.autorisation_id, REUSSI, JOUR)

    validation = conn.execute("SELECT id FROM validations WHERE element_id = 'd1'").fetchone()
    p.pour(Agent.HUMAIN).executer(
        "trancher_validation", validation_id=validation["id"], accepte=True, compte_id="conseiller"
    )
    r = executer(payment, demande, autoriser(), REUSSI, JOUR)
    assert [e.montant for e in r.echeances] == [300_000] * 3


def test_paiement_comptant_sans_humain(p, payment, demander, horloge):
    demande = demander(formation="IA-101", mode=COMPTANT, montant=290_000)
    decision = decider(p.pour(Agent.SECURITY), demande, horloge())
    r = executer(payment, demande, decision.autorisation_id, REUSSI, JOUR)
    assert (r.statut, r.montant) == (REUSSI, 290_000)


def test_montant_manipule_jamais_paye(conn, p, payment, demander, horloge):
    demande = demander(montant=90_000)
    decision = decider(p.pour(Agent.SECURITY), demande, horloge())
    with pytest.raises(AutorisationInvalide):
        executer(payment, demande, decision.autorisation_id, REUSSI, JOUR)
    assert statut(conn) == "bloque"
    assert compter(conn, "echeances") == 0
