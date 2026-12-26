import json
import sqlite3
from collections import Counter
from datetime import date, timedelta

import pytest

from conftest import MAINTENANT, compter
from core.gateway import DROITS, ActionInterdite, OperationInvalide, Passerelle
from core.schemas import (
    Agent,
    AnalyseClient,
    Echeance,
    Etape,
    ModePaiement,
    Objection,
    Recommandation,
    Regle,
    ResultatPaiement,
    StatutPaiement,
)


def resultat(demande_id="d1", montants=(300_000, 300_000, 300_000), **changements):
    echeances = [
        Echeance(numero=n, montant=m, date_prevue=date(2027, n, 15), statut="planifiee")
        for n, m in enumerate(montants, start=1)
    ]
    champs = {"statut": StatutPaiement.REUSSI, "montant": 900_000, "echeances": echeances}
    return ResultatPaiement(demande_id=demande_id, **(champs | changements))


def analyse(*objections, resume="Client intéressé"):
    return AnalyseClient(
        besoins=["agents"], motivations=[], objections=list(objections),
        interet="fort", sentiment="neutre", resume=resume,
    )  # fmt: skip


def recommandation(script="Nouveau script"):
    return Recommandation(
        cible="script", constat="c", proposition="p",
        indicateur_justificatif="i", script_propose=script,
    )  # fmt: skip


def statut_paiement(conn, demande_id="d1"):
    sql = "SELECT statut FROM paiements WHERE demande_id = ?"
    return conn.execute(sql, (demande_id,)).fetchone()["statut"]


def version_active(conn):
    lignes = conn.execute("SELECT version FROM scripts_vente WHERE statut = 'actif'").fetchall()
    return [ligne["version"] for ligne in lignes]


# --- Droits ---


@pytest.mark.parametrize("agent,action", [
    (Agent.SALES, "enregistrer_resultat"), (Agent.SALES, "creer_autorisation"),
    (Agent.STRATEGY, "lire_conversation"), (Agent.INTELLIGENCE, "lire_donnees"),
    (Agent.SECURITY, "enregistrer_resultat"), (Agent.PAYMENT, "creer_autorisation"),
])  # fmt: skip
def test_action_interdite(conn, agent, action):
    with pytest.raises(ActionInterdite):
        Passerelle(conn).pour(agent).executer(action)
    assert compter(conn, "alertes", regle="droits") == 1
    assert compter(conn, "evenements", type="action_refusee") == 1


def test_chaque_action_appartient_a_un_seul_agent():
    proprietaires = Counter(action for actions in DROITS.values() for action in actions)
    assert set(DROITS) == set(Agent)
    assert [action for action, n in proprietaires.items() if n > 1] == []


def test_toutes_les_actions_des_autres_agents_sont_refusees(conn):
    toutes = frozenset().union(*DROITS.values())
    refus = 0
    for agent in Agent:
        for action in toutes - DROITS[agent]:
            with pytest.raises(ActionInterdite):
                Passerelle(conn).pour(agent).executer(action)
            refus += 1
    assert compter(conn, "alertes", regle="droits") == refus


def test_action_inconnue_refusee(conn, p):
    with pytest.raises(ActionInterdite):
        p.pour(Agent.SALES).executer("journaliser")
    assert compter(conn, "alertes", regle="droits") == 1


def test_agent_non_modifiable(p):
    acces = p.pour(Agent.SALES)
    with pytest.raises(ActionInterdite):
        acces.executer("creer_autorisation", agent=Agent.SECURITY, demande_id="d1")
    with pytest.raises(AttributeError):
        acces.agent = Agent.SECURITY


# --- Journal ---


def test_action_autorisee_est_journalisee(conn, p):
    formations = p.pour(Agent.SALES).executer("lire_catalogue")
    assert [f.code for f in formations] == ["IA-101", "ML-201", "AGT-301"]
    evenement = conn.execute("SELECT * FROM evenements").fetchall()
    assert len(evenement) == 1
    assert (evenement[0]["emetteur"], evenement[0]["type"]) == ("sales", "lire_catalogue")
    assert evenement[0]["horodatage"] == MAINTENANT.isoformat()


def test_action_en_echec_annulee_et_journalisee(conn, ouvrir, demander):
    conversation = ouvrir()
    with pytest.raises(OperationInvalide):
        demander(formation="INCONNUE", conversation=conversation)
    assert compter(conn, "paiements") == 0
    assert compter(conn, "evenements", type="demander_paiement") == 0
    echec = conn.execute("SELECT contenu FROM evenements WHERE type = 'action_echouee'").fetchone()
    assert json.loads(echec["contenu"])["action"] == "demander_paiement"


def test_texte_du_client_absent_du_journal(conn, p, ouvrir):
    session_id, _ = ouvrir()
    p.pour(Agent.ORCHESTRATEUR).executer(
        "ecrire_message", session_id=session_id, auteur="client", texte="phrase temoin"
    )
    assert compter(conn, "evenements", type="ecrire_message", session_id=session_id) == 1
    contenus = [e["contenu"] for e in conn.execute("SELECT contenu FROM evenements")]
    assert not any("phrase temoin" in c for c in contenus)


def test_journal_garde_les_categories_d_une_analyse_mais_pas_son_texte(conn, p, ouvrir):
    """Le résumé vient des paroles du client, et le journal ne s'efface jamais."""
    session_id, _ = ouvrir()
    analyse = AnalyseClient(
        besoins=["temoin besoin"],
        motivations=["temoin motivation"],
        objections=[Objection.PRIX],
        interet="fort",
        sentiment="neutre",
        resume="temoin resume",
    )
    p.pour(Agent.INTELLIGENCE).executer("ecrire_analyse", session_id=session_id, analyse=analyse)
    with pytest.raises(ActionInterdite):
        p.pour(Agent.SALES).executer("ecrire_analyse", session_id=session_id, analyse=analyse)

    assert compter(conn, "analyses", resume="temoin resume") == 1
    contenus = [e["contenu"] for e in conn.execute("SELECT contenu FROM evenements")]
    assert not any("temoin" in c for c in contenus)
    ecrite = conn.execute("SELECT contenu FROM evenements WHERE type = 'ecrire_analyse'").fetchone()
    assert json.loads(ecrite["contenu"])["analyse"] == {
        "objections": ["prix"], "interet": "fort", "sentiment": "neutre",
    }  # fmt: skip


def test_journaliser_enregistre_tout_de_suite(conn, p):
    id = p.journaliser("s1", Agent.SECURITY, Agent.PAYMENT, "decision", {"regle": Regle.NORMAL})
    conn.rollback()
    e = conn.execute("SELECT * FROM evenements WHERE id = ?", (id,)).fetchone()
    assert (e["session_id"], e["destinataire"], e["type"]) == ("s1", "payment", "decision")
    assert json.loads(e["contenu"]) == {"regle": "normal"}


# --- Conversation ---


def test_conversation(conn, p, ouvrir):
    session_id, _ = ouvrir()
    orchestrateur = p.pour(Agent.ORCHESTRATEUR)
    for auteur, texte in (("client", "Bonjour"), ("sales", "Bienvenue")):
        orchestrateur.executer("ecrire_message", session_id=session_id, auteur=auteur, texte=texte)
    lus = p.pour(Agent.INTELLIGENCE).executer("lire_conversation", session_id=session_id)
    assert lus == [
        {"auteur": "client", "texte": "Bonjour"},
        {"auteur": "sales", "texte": "Bienvenue"},
    ]
    c = conn.execute("SELECT * FROM conversations").fetchone()
    assert (c["etape"], c["version_script"], c["fin"]) == ("ACCUEIL", 1, None)


@pytest.mark.parametrize("etape,fin", [
    (Etape.OFFRE, None),
    (Etape.TERMINE, MAINTENANT.isoformat()),
    (Etape.ABANDON, MAINTENANT.isoformat()),
])  # fmt: skip
def test_changer_etape(conn, p, ouvrir, etape, fin):
    session_id, _ = ouvrir()
    p.pour(Agent.ORCHESTRATEUR).executer("changer_etape", session_id=session_id, etape=etape)
    c = conn.execute("SELECT etape, fin FROM conversations").fetchone()
    assert (c["etape"], c["fin"]) == (etape, fin)


def test_changer_etape_conversation_inconnue(p):
    with pytest.raises(OperationInvalide):
        p.pour(Agent.ORCHESTRATEUR).executer("changer_etape", session_id="x", etape=Etape.OFFRE)


# --- Demande de paiement et tentatives ---


def test_montant_enregistre_vient_du_catalogue(conn, demander):
    demander(montant=90_000)
    ligne = conn.execute("SELECT montant, statut FROM paiements").fetchone()
    assert (ligne["montant"], ligne["statut"]) == (900_000, "en_validation")


def test_demande_au_nom_d_un_autre_client_refusee(conn, ouvrir, demander):
    session_1, _ = ouvrir("Client 1")
    _, client_2 = ouvrir("Client 2")
    with pytest.raises(OperationInvalide):
        demander(conversation=(session_1, client_2))
    assert compter(conn, "paiements") == 0


def test_compter_tentatives(p, ouvrir, demander):
    conversation = ouvrir()
    demander("d1", conversation=conversation)
    demander("d2", conversation=conversation)
    demander("autre_client")
    security = p.pour(Agent.SECURITY)
    security.executer("bloquer_demande", demande_id="d2")

    def tentatives(depuis):
        return security.executer("compter_tentatives", client_id=conversation[1], depuis=depuis)

    assert tentatives(MAINTENANT - timedelta(minutes=10)) == 2  # la demande bloquée compte
    assert tentatives(MAINTENANT + timedelta(minutes=1)) == 0


def test_creer_alerte(conn, p):
    p.pour(Agent.SECURITY).executer(
        "creer_alerte", session_id="s1", regle=Regle.INJECTION, raison="phrase connue"
    )
    alerte = conn.execute(
        "SELECT a.regle, a.statut, e.session_id, e.destinataire, e.contenu"
        " FROM alertes a JOIN evenements e ON e.id = a.evenement_id"
    ).fetchone()
    assert (alerte["regle"], alerte["statut"]) == ("injection", "ouverte")
    assert (alerte["session_id"], alerte["destinataire"]) == ("s1", "humain")
    assert json.loads(alerte["contenu"])["raison"] == "phrase connue"


def test_alerte_de_paiement_designe_la_conversation(conn, p, ouvrir, demander):
    """Le conseiller doit savoir quel client est concerné."""
    conversation = ouvrir()
    demander("d1", conversation=conversation)
    for demande_id in ("d1", "inconnue"):  # une demande inconnue n'empêche pas l'alerte
        p.pour(Agent.SECURITY).executer(
            "creer_alerte", regle=Regle.MONTANT, raison="prix faux", demande_id=demande_id
        )
    evenements = conn.execute(
        "SELECT session_id, contenu FROM evenements WHERE type = 'alerte' ORDER BY numero"
    ).fetchall()
    assert [e["session_id"] for e in evenements] == [conversation[0], None]
    assert json.loads(evenements[0]["contenu"])["demande_id"] == "d1"


# --- Autorisation et paiement ---


def test_parcours_autorise(conn, p, demander):
    demande = demander()
    autorisation_id = p.pour(Agent.SECURITY).executer("creer_autorisation", demande_id="d1")
    payment = p.pour(Agent.PAYMENT)
    payment.executer("consommer_autorisation", autorisation_id=autorisation_id, demande=demande)
    enregistre = payment.executer("enregistrer_resultat", resultat=resultat())
    assert enregistre == resultat()
    assert statut_paiement(conn) == "reussi"
    assert compter(conn, "echeances", demande_id="d1") == 3


def test_resultat_sans_autorisation_consommee_refuse(conn, p, demander):
    demander()
    p.pour(Agent.SECURITY).executer("creer_autorisation", demande_id="d1")
    with pytest.raises(OperationInvalide):
        p.pour(Agent.PAYMENT).executer("enregistrer_resultat", resultat=resultat())
    assert compter(conn, "echeances") == 0
    assert statut_paiement(conn) == "en_validation"


def test_deuxieme_execution_renvoie_le_premier_resultat(conn, p, demander):
    demande = demander()
    autorisation_id = p.pour(Agent.SECURITY).executer("creer_autorisation", demande_id="d1")
    payment = p.pour(Agent.PAYMENT)
    refuse = resultat(statut=StatutPaiement.REFUSE, echeances=[])
    for tentative in (resultat(), refuse):
        payment.executer("consommer_autorisation", autorisation_id=autorisation_id, demande=demande)
        assert payment.executer("enregistrer_resultat", resultat=tentative) == resultat()
    assert compter(conn, "echeances") == 3


def test_autorisation_a_usage_unique(p, demander):
    demande = demander()
    autorisation_id = p.pour(Agent.SECURITY).executer("creer_autorisation", demande_id="d1")
    payment = p.pour(Agent.PAYMENT)
    payment.executer("consommer_autorisation", autorisation_id=autorisation_id, demande=demande)
    with pytest.raises(OperationInvalide):  # aucun résultat enregistré entre les deux
        payment.executer("consommer_autorisation", autorisation_id=autorisation_id, demande=demande)


@pytest.mark.parametrize("champ,valeur", [
    ("id", "d2"), ("client_id", "autre"), ("montant_annonce", 90_000),
])  # fmt: skip
def test_autorisation_liee_a_la_demande_au_client_et_au_montant(conn, p, demander, champ, valeur):
    demande = demander("d1")
    demander("d2")
    autorisation_id = p.pour(Agent.SECURITY).executer("creer_autorisation", demande_id="d1")
    with pytest.raises(OperationInvalide):
        p.pour(Agent.PAYMENT).executer(
            "consommer_autorisation",
            autorisation_id=autorisation_id,
            demande=demande.model_copy(update={champ: valeur}),
        )
    assert compter(conn, "autorisations", utilisee=1) == 0


@pytest.mark.parametrize("faux", [
    resultat(montant=90_000, montants=(30_000, 30_000, 30_000)),  # montant différent de la demande
    resultat(montants=(300_000, 300_000)),                        # échéances incomplètes
    resultat(statut=StatutPaiement.REFUSE),                       # refusé, mais avec des échéances
    resultat(statut=StatutPaiement.BLOQUE, echeances=[]),         # Payment ne peut pas bloquer
])  # fmt: skip
def test_resultat_incoherent_refuse(conn, p, demander, faux):
    demande = demander()
    autorisation_id = p.pour(Agent.SECURITY).executer("creer_autorisation", demande_id="d1")
    payment = p.pour(Agent.PAYMENT)
    payment.executer("consommer_autorisation", autorisation_id=autorisation_id, demande=demande)
    with pytest.raises(OperationInvalide):
        payment.executer("enregistrer_resultat", resultat=faux)
    assert compter(conn, "echeances") == 0


@pytest.mark.parametrize("mode,montants", [
    (ModePaiement.COMPTANT, (300_000, 300_000, 300_000)),  # contournerait la validation humaine
    (ModePaiement.TROIS_FOIS, (900_000,)),
])  # fmt: skip
def test_echeances_conformes_au_mode_demande(conn, p, demander, mode, montants):
    demande = demander(mode=mode)
    autorisation_id = p.pour(Agent.SECURITY).executer("creer_autorisation", demande_id="d1")
    payment = p.pour(Agent.PAYMENT)
    payment.executer("consommer_autorisation", autorisation_id=autorisation_id, demande=demande)
    with pytest.raises(OperationInvalide):
        payment.executer("enregistrer_resultat", resultat=resultat(montants=montants))
    assert compter(conn, "echeances") == 0


# --- Veto et validation humaine ---


def test_demande_bloquee_jamais_autorisee(conn, p, demander):
    demander()
    security = p.pour(Agent.SECURITY)
    security.executer("bloquer_demande", demande_id="d1")
    assert statut_paiement(conn) == "bloque"
    with pytest.raises(OperationInvalide):
        security.executer("creer_autorisation", demande_id="d1")


@pytest.mark.parametrize("bloquer_avant", ["consommer_autorisation", "enregistrer_resultat"])
def test_blocage_apres_autorisation_arrete_le_paiement(conn, p, demander, bloquer_avant):
    demande = demander()
    security, payment = p.pour(Agent.SECURITY), p.pour(Agent.PAYMENT)
    autorisation_id = security.executer("creer_autorisation", demande_id="d1")
    etapes = {
        "consommer_autorisation": {"autorisation_id": autorisation_id, "demande": demande},
        "enregistrer_resultat": {"resultat": resultat()},
    }
    with pytest.raises(OperationInvalide, match="bloquée"):
        for action, params in etapes.items():
            if action == bloquer_avant:
                security.executer("bloquer_demande", demande_id="d1")
            payment.executer(action, **params)
    assert statut_paiement(conn) == "bloque"
    assert compter(conn, "echeances") == 0


def test_paiement_deja_reussi_ne_peut_plus_etre_bloque(conn, p, demander):
    test_parcours_autorise(conn, p, demander)
    with pytest.raises(OperationInvalide):
        p.pour(Agent.SECURITY).executer("bloquer_demande", demande_id="d1")
    assert statut_paiement(conn) == "reussi"


def test_autorisation_impossible_avant_l_accord_humain(conn, p, demander):
    demander()
    security = p.pour(Agent.SECURITY)
    validation_id = security.executer("creer_validation", type="paiement", element_id="d1")
    with pytest.raises(OperationInvalide):
        security.executer("creer_autorisation", demande_id="d1")
    tranche = p.pour(Agent.HUMAIN).executer(
        "trancher_validation", validation_id=validation_id, accepte=True, compte_id="conseiller"
    )
    assert tranche == {"type": "paiement", "element_id": "d1"}
    assert security.executer("creer_autorisation", demande_id="d1")


def test_refus_humain(conn, p, demander):
    demander()
    security = p.pour(Agent.SECURITY)
    validation_id = security.executer("creer_validation", type="paiement", element_id="d1")
    p.pour(Agent.HUMAIN).executer(
        "trancher_validation", validation_id=validation_id, accepte=False, compte_id="conseiller"
    )
    assert statut_paiement(conn) == "refuse"
    with pytest.raises(OperationInvalide):
        security.executer("creer_autorisation", demande_id="d1")


def test_validation_impossible_apres_l_autorisation(conn, p, demander):
    """Sinon, le paiement passerait sans attendre la réponse de l'humain."""
    demander()
    security = p.pour(Agent.SECURITY)
    security.executer("creer_autorisation", demande_id="d1")
    with pytest.raises(OperationInvalide):
        security.executer("creer_validation", type="paiement", element_id="d1")
    security.executer("bloquer_demande", demande_id="d1")  # le veto reste possible
    assert statut_paiement(conn) == "bloque"


@pytest.mark.parametrize("accepte", [True, False])
def test_decision_humaine_ne_change_pas_une_demande_bloquee(conn, p, demander, accepte):
    demander()
    security = p.pour(Agent.SECURITY)
    validation_id = security.executer("creer_validation", type="paiement", element_id="d1")
    security.executer("bloquer_demande", demande_id="d1")
    p.pour(Agent.HUMAIN).executer(
        "trancher_validation", validation_id=validation_id, accepte=accepte, compte_id="conseiller"
    )
    assert statut_paiement(conn) == "bloque"


def test_deuxieme_clic_sans_effet(conn, p, demander):
    demander()
    validation_id = p.pour(Agent.SECURITY).executer(
        "creer_validation", type="paiement", element_id="d1"
    )
    humain = p.pour(Agent.HUMAIN)
    humain.executer(
        "trancher_validation", validation_id=validation_id, accepte=True, compte_id="conseiller"
    )
    deuxieme = humain.executer(
        "trancher_validation", validation_id=validation_id, accepte=False, compte_id="conseiller"
    )
    assert deuxieme is None
    assert compter(conn, "validations", decision="accepte") == 1
    assert statut_paiement(conn) == "en_validation"


def test_validation_d_un_element_inconnu_refusee(p):
    for type in ("paiement", "script"):
        with pytest.raises(OperationInvalide):
            p.pour(Agent.SECURITY).executer("creer_validation", type=type, element_id="inconnu")
    with pytest.raises(OperationInvalide):
        p.pour(Agent.HUMAIN).executer(
        "trancher_validation", validation_id="inconnu", accepte=True, compte_id="conseiller"
    )


@pytest.mark.parametrize("accepte,version,statut", [
    (True, 2, "acceptee"), (False, 1, "refusee"),
])  # fmt: skip
def test_script_applique_seulement_apres_accord(conn, p, accepte, version, statut):
    reco_id = p.pour(Agent.STRATEGY).executer(
        "ecrire_recommandation", recommandation=recommandation()
    )
    validation_id = p.pour(Agent.SECURITY).executer(
        "creer_validation", type="script", element_id=reco_id
    )
    assert version_active(conn) == [1]
    p.pour(Agent.HUMAIN).executer(
        "trancher_validation", validation_id=validation_id, accepte=accepte, compte_id="responsable"
    )
    assert version_active(conn) == [version]
    assert compter(conn, "recommandations", statut=statut) == 1
    lu = p.pour(Agent.STRATEGY).executer("lire_script_actif")
    assert lu["version"] == version
    assert (lu["texte"] == "Nouveau script") is accepte


def test_recommandation_sans_script_ne_peut_pas_etre_validee_comme_script(p):
    reco_id = p.pour(Agent.STRATEGY).executer(
        "ecrire_recommandation", recommandation=recommandation(script=None)
    )
    with pytest.raises(OperationInvalide):
        p.pour(Agent.SECURITY).executer("creer_validation", type="script", element_id=reco_id)


# --- Analyses et données ---


def test_lire_objections_renvoie_seulement_des_nombres(p, ouvrir):
    session_1, _ = ouvrir()
    session_2, _ = ouvrir("Client 2")
    intelligence = p.pour(Agent.INTELLIGENCE)
    for session_id, a in (
        (session_1, analyse(Objection.PRIX, resume="phrase temoin")),
        (session_1, analyse(Objection.PRIX, Objection.TEMPS)),  # même client : prix compté une fois
        (session_2, analyse(Objection.PRIX)),
    ):
        intelligence.executer("ecrire_analyse", session_id=session_id, analyse=a)
    assert p.pour(Agent.STRATEGY).executer("lire_objections") == {
        "prix": 2, "temps": 1, "niveau": 0, "confiance": 0, "utilite": 0, "autre": 0,
    }  # fmt: skip


def test_lire_donnees(conn, p, demander):
    demander()
    analyst = p.pour(Agent.ANALYST)
    lignes = analyst.executer(
        "lire_donnees",
        requete="SELECT demande_id, montant FROM paiements WHERE montant > ?",
        parametres=(1,),
    )
    assert lignes == [{"demande_id": "d1", "montant": 900_000}]


def test_analyst_ne_peut_rien_modifier(conn, p, demander):
    demander()
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        p.pour(Agent.ANALYST).executer("lire_donnees", requete="DELETE FROM paiements")
    assert compter(conn, "paiements") == 1
    assert compter(conn, "evenements", type="action_echouee") == 1
