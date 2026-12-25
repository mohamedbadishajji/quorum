"""Agent Financial Analyst : chaque indicateur est recalculé à partir de la base."""

from datetime import date, timedelta

import pytest

from agents.financial_analyst import calculer
from conftest import compter
from core.gateway import ActionInterdite, Passerelle
from core.schemas import (
    Agent,
    AnalyseClient,
    Echeance,
    ModePaiement,
    Regle,
    ResultatPaiement,
    StatutPaiement,
)


def indicateurs(conn, **options):
    return calculer(Passerelle(conn).pour(Agent.ANALYST), **options)


@pytest.fixture
def analyser(p):
    def _analyser(session_id, objections=(), interet="fort", sentiment="positif"):
        p.pour(Agent.INTELLIGENCE).executer(
            "ecrire_analyse",
            session_id=session_id,
            analyse=AnalyseClient(
                besoins=[],
                motivations=[],
                objections=list(objections),
                interet=interet,
                sentiment=sentiment,
                resume="Résumé.",
            ),
        )

    return _analyser


@pytest.fixture
def vendre(p, horloge, demander):
    """Enregistre le résultat d'une demande, avec l'autorisation de Security."""

    def _vendre(statut=StatutPaiement.REUSSI, **demande):
        d = demander(**demande)
        security, payment = p.pour(Agent.SECURITY), p.pour(Agent.PAYMENT)
        autorisation = security.executer("creer_autorisation", demande_id=d.id)
        payment.executer("consommer_autorisation", autorisation_id=autorisation, demande=d)
        nombre = 3 if d.mode_paiement == ModePaiement.TROIS_FOIS else 1
        payee = statut == StatutPaiement.REUSSI
        jour = horloge().date()
        payment.executer(
            "enregistrer_resultat",
            resultat=ResultatPaiement(
                demande_id=d.id,
                statut=statut,
                montant=d.montant_annonce,
                echeances=[
                    Echeance(
                        numero=n + 1,
                        montant=d.montant_annonce // nombre,
                        date_prevue=jour + timedelta(days=30 * n),
                        statut="payee" if payee and n == 0 else "planifiee",
                    )
                    for n in range(nombre)
                ],
            ),
        )
        return d

    return _vendre


# --- Jeu de données complet ---


def test_indicateurs_du_jeu_de_donnees(conn_seed):
    i = indicateurs(conn_seed)
    assert (i.interactions, i.interesses, i.taux_conversion) == (60, 38, 0.30)
    assert i.paiements == {
        "reussi": 18, "refuse": 7, "en_attente": 2, "bloque": 4, "en_validation": 0,
    }  # fmt: skip
    assert i.objections == {
        "prix": 22, "temps": 9, "niveau": 6, "confiance": 5, "utilite": 3, "autre": 2,
    }  # fmt: skip
    assert i.satisfaction == {"positif": 21, "neutre": 21, "negatif": 18}
    assert {regle: n for regle, n in i.alertes.items() if n} == {
        "montant": 2, "tentatives": 2, "injection": 3,
    }  # fmt: skip
    assert (i.revenu_encaisse, i.revenu_engage) == (8_596_666, 12_290_000)


def test_par_jour_retombe_sur_les_totaux(conn_seed):
    i = indicateurs(conn_seed)
    jours = [j.jour for j in i.par_jour]
    assert jours == [jours[0] + timedelta(days=n) for n in range(len(jours))], "aucun jour manquant"
    assert any(j.conversations == 0 for j in i.par_jour), "un jour vide reste visible"
    assert sum(j.conversations for j in i.par_jour) == i.interactions
    assert sum(j.ventes for j in i.par_jour) == i.paiements["reussi"]
    assert sum(j.encaisse for j in i.par_jour) == i.revenu_encaisse
    assert sum(j.engage for j in i.par_jour) == i.revenu_engage


def test_memes_objections_que_strategy(conn_seed):
    """Deux agents ne doivent pas annoncer deux chiffres différents au jury."""
    strategy = Passerelle(conn_seed).pour(Agent.STRATEGY)
    assert indicateurs(conn_seed).objections == strategy.executer("lire_objections")


# --- Revenus ---


def test_trois_fois_encaisse_et_engage(conn, vendre, horloge):
    vendre(montant=900_000, mode=ModePaiement.TROIS_FOIS)
    i = indicateurs(conn)
    assert (i.revenu_encaisse, i.revenu_engage) == (300_000, 900_000)
    assert [j.model_dump() for j in i.par_jour] == [
        {
            "jour": horloge().date(), "conversations": 1, "ventes": 1,
            "encaisse": 300_000, "engage": 900_000,
        }
    ]  # fmt: skip


def test_paiement_en_attente_ne_rapporte_rien(conn, vendre):
    """Il a déjà des échéances prévues, mais elles ne comptent pas."""
    vendre(statut=StatutPaiement.EN_ATTENTE)
    i = indicateurs(conn)
    assert compter(conn, "echeances") == 3
    assert (i.revenu_encaisse, i.revenu_engage, i.taux_conversion) == (0, 0, 0.0)
    assert i.par_jour[0].ventes == 0


def test_vente_comptee_le_jour_du_paiement(conn, ouvrir, vendre, horloge):
    conversation = ouvrir()
    horloge.avancer(minutes=2 * 24 * 60)
    vendre(conversation=conversation)
    jours = indicateurs(conn).par_jour
    assert [(j.conversations, j.ventes) for j in jours] == [(1, 0), (0, 0), (0, 1)]


def test_deux_achats_dans_une_conversation_comptent_une_conversion(conn, ouvrir, vendre):
    conversation = ouvrir()
    vendre(id="d1", conversation=conversation)
    vendre(id="d2", conversation=conversation)
    i = indicateurs(conn)
    assert (i.interactions, i.taux_conversion, i.paiements["reussi"]) == (1, 1.0, 2)


# --- Analyses ---


def test_derniere_analyse_retenue(conn, ouvrir, analyser):
    session_id, _ = ouvrir()
    analyser(session_id, ["prix"], interet="faible", sentiment="negatif")
    analyser(session_id, ["prix", "temps"], interet="fort", sentiment="positif")
    i = indicateurs(conn)
    assert (i.interesses, i.satisfaction) == (1, {"positif": 1, "neutre": 0, "negatif": 0})
    assert (i.objections["prix"], i.objections["temps"]) == (1, 1)


def test_interet_faible_ou_absent_ne_compte_pas(conn, ouvrir, analyser):
    analyser(ouvrir()[0], interet="faible")
    ouvrir()  # conversation en cours, pas encore analysée
    analyser(ouvrir()[0], interet="moyen")
    i = indicateurs(conn)
    assert (i.interactions, i.interesses, sum(i.satisfaction.values())) == (3, 1, 2)


# --- Base vide, versions et droits ---


def test_base_vide(conn):
    i = indicateurs(conn)
    assert i.taux_conversion is None
    assert (i.interactions, i.interesses, i.revenu_encaisse, i.revenu_engage) == (0, 0, 0, 0)
    assert i.par_jour == []
    for repartition, taille in ((i.paiements, 5), (i.objections, 6), (i.satisfaction, 3)):
        assert list(repartition.values()) == [0] * taille
    assert i.alertes == dict.fromkeys(Regle, 0)


def test_une_seule_version_du_script(conn, p, ouvrir, vendre, analyser):
    ancienne = ouvrir()
    analyser(ancienne[0], ["prix"], sentiment="negatif")
    p.pour(Agent.SECURITY).executer(
        "creer_alerte", session_id=ancienne[0], regle=Regle.INJECTION, raison="test"
    )
    with conn:
        conn.execute("UPDATE scripts_vente SET statut = 'archive'")
        conn.execute("INSERT INTO scripts_vente (version, texte, statut) VALUES (2, 'x', 'actif')")
    nouvelle = ouvrir()
    vendre(conversation=nouvelle)
    analyser(nouvelle[0], ["temps"])

    v1, v2, toutes = (indicateurs(conn, version_script=v) for v in (1, 2, None))
    assert (v1.interactions, v1.taux_conversion, v1.revenu_engage) == (1, 0.0, 0)
    assert (v2.interactions, v2.taux_conversion, v2.revenu_engage) == (1, 1.0, 900_000)
    assert (v1.objections["prix"], v1.objections["temps"]) == (1, 0)
    assert (v2.objections["prix"], v2.objections["temps"]) == (0, 1)
    assert (v1.satisfaction["negatif"], v2.satisfaction["negatif"]) == (1, 0)
    assert (v1.alertes["injection"], v2.alertes["injection"]) == (1, 0)
    assert (v2.paiements["reussi"], v1.paiements["reussi"]) == (1, 0)
    assert (toutes.interactions, toutes.taux_conversion) == (2, 0.5)
    assert indicateurs(conn, version_script=9).taux_conversion is None
    assert [v.model_dump() for v in toutes.par_version] == [
        {"version": 1, "active": False, "conversations": 1, "ventes": 0, "taux_conversion": 0.0},
        {"version": 2, "active": True, "conversations": 1, "ventes": 1, "taux_conversion": 1.0},
    ]
    assert v2.par_version == toutes.par_version[1:]


def test_version_sans_conversation(conn):
    """Juste après l'accord d'un humain, la nouvelle version n'a encore servi à personne."""
    (version,) = indicateurs(conn).par_version
    assert (version.version, version.conversations, version.taux_conversion) == (1, 0, None)


def test_alerte_hors_conversation_comptee(conn, p):
    """Une action interdite n'est pas toujours liée à un client."""
    with pytest.raises(ActionInterdite):
        p.pour(Agent.STRATEGY).executer("lire_donnees", requete="SELECT 1")
    assert indicateurs(conn).alertes["droits"] == 1


def test_seul_l_analyste_peut_calculer(p):
    with pytest.raises(ActionInterdite):
        calculer(p.pour(Agent.SALES))


def test_calcul_journalise_sans_rien_modifier(conn_seed):
    tables = ("conversations", "paiements", "echeances", "analyses", "alertes")
    avant = {t: compter(conn_seed, t) for t in tables}
    indicateurs(conn_seed)
    assert {t: compter(conn_seed, t) for t in tables} == avant
    lectures = compter(conn_seed, "evenements", emetteur="financial_analyst")
    assert lectures == compter(conn_seed, "evenements", type="lire_donnees") > 0
    requetes = conn_seed.execute(
        "SELECT contenu ->> 'requete' FROM evenements WHERE type = 'lire_donnees'"
    )
    assert all("\n" not in r and "  " not in r for (r,) in requetes), "le journal reste lisible"


def test_jours_sont_des_dates(conn_seed):
    assert all(type(j.jour) is date for j in indicateurs(conn_seed).par_jour)
