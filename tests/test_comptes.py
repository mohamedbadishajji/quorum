"""Comptes : inscription, connexion, blocage et droits de chaque rôle."""

import json
import sqlite3
from contextlib import closing

import pytest

from conftest import CONSEILLER, RESPONSABLE, client, compter
from core import comptes, config
from core.comptes import InscriptionRefusee
from core.db import BaseAncienne, connecter, initialiser, recreer
from core.gateway import ActionInterdite, OperationInvalide
from core.orchestrator import PAIEMENT_BLOQUE, Orchestrateur
from core.schemas import Agent, Compte, Recommandation, Regle, Role, StatutPaiement
from data.seed import generer
from test_schemas import json_sales

SECRET = "cheval-agrafe-7"
ACCORD = {
    "action": "demander_paiement", "formation_id": "IA-101",
    "mode_paiement": "comptant", "montant_annonce": 290,
}  # fmt: skip


@pytest.fixture
def orch(conn, horloge):
    return Orchestrateur(conn, horloge=horloge)


@pytest.fixture
def mots_de_passe(monkeypatch):
    """Comme deux valeurs dans `.env`."""
    choisis = {Role.CONSEILLER: "conseil-de-test", Role.RESPONSABLE: "responsable-test"}
    monkeypatch.setattr(config, "MOTS_DE_PASSE", choisis)
    return choisis


def contenu_de_la_base(conn) -> str:
    return "\n".join(conn.iterdump())


def journal(conn) -> str:
    return "\n".join(e["contenu"] for e in conn.execute("SELECT contenu FROM evenements"))


# --- Inscription ---


def test_mot_de_passe_jamais_en_clair(orch, conn):
    orch.inscrire("Nour", SECRET)
    assert orch.connecter("Nour", SECRET)
    assert orch.connecter("Nour", SECRET + "x") is None
    assert SECRET not in contenu_de_la_base(conn)


def test_meme_mot_de_passe_deux_empreintes(orch, conn):
    """Un sel par compte : deux clients avec le même mot de passe ne se voient pas."""
    orch.inscrire("Nour", SECRET)
    orch.inscrire("Adam", SECRET)
    empreintes = conn.execute("SELECT mot_de_passe FROM comptes WHERE role = 'client'").fetchall()
    assert len({e["mot_de_passe"] for e in empreintes}) == 2


def test_journal_sans_pseudonyme_ni_empreinte(orch, conn):
    """Le journal ne s'efface pas : il garde seulement l'identifiant technique."""
    compte = orch.inscrire("Temoin", SECRET)
    orch.connecter("Temoin", SECRET)
    orch.connecter("Temoin", "mauvais-mot")
    orch.connecter("Inconnu-temoin", SECRET)
    with pytest.raises(InscriptionRefusee):
        orch.inscrire("Temoin", SECRET)
    orch.demarrer(compte)
    empreinte = conn.execute(
        "SELECT mot_de_passe FROM comptes WHERE id = ?", (compte.id,)
    ).fetchone()[0]
    ecrit = journal(conn)
    assert compte.id in ecrit and compte.client_id in ecrit
    for interdit in ("emoin", empreinte, empreinte.split("$")[1], SECRET, "mauvais-mot"):
        assert interdit not in ecrit


def test_inscription_donne_toujours_le_role_client(orch, p, conn):
    compte = orch.inscrire("Nour", SECRET)
    assert compte.role == Role.CLIENT and compte.client_id
    assert conn.execute("SELECT role FROM comptes WHERE id = ?", (compte.id,)).fetchone()[0] == (
        "client"
    )
    with pytest.raises(TypeError):  # aucun paramètre ne permet de choisir son rôle
        p.pour(Agent.ORCHESTRATEUR).executer(
            "creer_compte", identifiant="Pirate", empreinte="a$b", role="responsable"
        )
    assert compter(conn, "comptes", role="responsable") == 1


def test_compte_ne_contient_jamais_le_mot_de_passe():
    assert set(Compte.model_fields) == {"id", "identifiant", "role", "client_id"}


@pytest.mark.parametrize("deja", ["nour", "NOUR", " Nour ", "Élodie", "e\u0301lodie"])
def test_pseudonyme_deja_pris(orch, conn, deja):
    """« Nour » et « nour » sont le même, comme « é » écrit de deux façons."""
    orch.inscrire("Nour", SECRET)
    orch.inscrire("élodie", SECRET)
    avant = compter(conn, "comptes"), compter(conn, "clients")
    with pytest.raises(InscriptionRefusee, match="déjà pris"):
        orch.inscrire(deja, SECRET)
    assert (compter(conn, "comptes"), compter(conn, "clients")) == avant


@pytest.mark.parametrize("reserve", ["Conseiller", "responsable", "AEGIS", "Ora", "Quorum"])
def test_pseudonymes_reserves(orch, reserve):
    """Un client nommé « Aegis » pourrait tromper le conseiller qui lit sa demande."""
    with pytest.raises(InscriptionRefusee, match="déjà pris"):
        orch.inscrire(reserve, SECRET)


def test_adresse_mail_refusee_comme_pseudonyme(orch, conn):
    with pytest.raises(InscriptionRefusee, match="e-mail"):
        orch.inscrire("nour@exemple.tn", SECRET)
    assert compter(conn, "comptes", role="client") == 0


@pytest.mark.parametrize(
    "refuse",
    ["", "ab", "a" * 21, "20123456", "+216 20 123 456", "Nour Trabelsi", "<b>nour</b>", "**nour**",
     "nour\nadmin", "نور"],
)  # fmt: skip
def test_pseudonymes_refuses(orch, refuse):
    with pytest.raises(InscriptionRefusee):
        orch.inscrire(refuse, SECRET)


@pytest.mark.parametrize("accepte", ["Lina", "Zoé-12", "a1b", "A" * 20])
def test_pseudonymes_acceptes(orch, accepte):
    assert orch.inscrire(accepte, SECRET).identifiant == accepte


@pytest.mark.parametrize(
    "faible", ["", "7lettre", "a" * 129, "nour-nour", "NOUR-NOUR", "aaaaaaaaaa", "motdepasse"]
)
def test_mots_de_passe_refuses(orch, conn, faible):
    with pytest.raises(InscriptionRefusee, match="mot de passe") as erreur:
        orch.inscrire("Nour-Nour", faible)
    assert not faible or faible not in str(erreur.value)
    assert compter(conn, "comptes", role="client") == 0


def test_mot_de_passe_avec_accents_espaces_et_emoji(orch):
    orch.inscrire("Nour", "été à Bizerte 🌊")
    assert orch.connecter("Nour", "e\u0301te\u0301 a\u0300 Bizerte 🌊"), "même texte, autre clavier"


# --- Connexion ---


def test_connexion_renvoie_le_bon_compte(orch):
    inscrit = orch.inscrire("Nour", SECRET)
    orch.inscrire("Adam", "autre-secret-9")
    assert orch.connecter(" nour ", SECRET) == inscrit
    assert orch.connecter("Adam", SECRET) is None


def test_meme_message_pour_inconnu_et_mauvais_mot_de_passe(orch, monkeypatch):
    """Même réponse et même calcul : le temps de réponse ne dit pas si le compte existe."""
    orch.inscrire("Nour", SECRET)
    calculs = []
    vrai = comptes._empreinte
    monkeypatch.setattr(comptes, "_empreinte", lambda *a: calculs.append(1) or vrai(*a))
    assert orch.connecter("Nour", "mauvais-mot") is None
    assert orch.connecter("Inconnu", "mauvais-mot") is None
    assert orch.connecter("conseiller", "mauvais-mot") is None, "compte sans mot de passe"
    assert orch.connecter("", "") is None
    assert len(calculs) == 4


def test_compte_bloque_apres_cinq_echecs(orch, conn, horloge):
    compte = orch.inscrire("Nour", SECRET)
    for _ in range(4):
        orch.connecter("Nour", "mauvais-mot")
    assert orch.connecter("Nour", SECRET), "quatre échecs ne bloquent pas"
    for _ in range(4):  # une connexion réussie remet le compteur à zéro
        orch.connecter("Nour", "mauvais-mot")
    assert compter(conn, "alertes") == 0

    orch.connecter("Nour", "mauvais-mot")
    assert compter(conn, "alertes", regle=Regle.CONNEXION) == 1
    assert orch.connecter("Nour", SECRET) is None, "le bon mot de passe ne suffit plus"
    alerte = json.loads(
        conn.execute("SELECT contenu FROM evenements WHERE type = 'alerte'").fetchone()[0]
    )
    assert alerte["compte_id"] == compte.id

    horloge.avancer(14)
    for _ in range(6):  # insister ne prolonge pas le blocage et ne crée pas d'autre alerte
        assert orch.connecter("Nour", "mauvais-mot") is None
    assert compter(conn, "alertes") == 1
    horloge.avancer(1)
    assert orch.connecter("Nour", SECRET) == compte


def test_blocage_vaut_pour_une_connexion_deja_calculee(p, orch):
    """Des essais lancés ensemble : le bon mot de passe arrivé après le blocage est refusé."""
    compte = orch.inscrire("Nour", SECRET)
    noter = p.pour(Agent.SECURITY).executer
    for _ in range(5):
        assert noter("noter_connexion", compte_id=compte.id, juste=False) is False
    assert noter("noter_connexion", compte_id=compte.id, juste=True) is False


def test_compte_de_demonstration_sans_mot_de_passe(orch, conn):
    """Deux « Nour T. » peuvent exister, et personne ne s'y connecte avec un mot de passe."""
    un, deux = orch.essayer("Nour T."), orch.essayer("Nour T.")
    assert un.id != deux.id and un.client_id != deux.client_id and un.role == Role.CLIENT
    for essai in ("", "Nour T.", SECRET):
        assert orch.connecter("Nour T.", essai) is None
    assert compter(conn, "clients", source="demo") == 2


# --- Équipe : conseiller et responsable ---


def test_equipe_existe_sans_mot_de_passe(orch, conn):
    """Une base neuve a les deux comptes, mais personne ne peut les ouvrir."""
    assert compter(conn, "comptes") == 2
    assert orch.connecter("conseiller", "") is None
    assert orch.connecter("responsable", "None") is None


def test_mots_de_passe_de_l_equipe(orch, conn, mots_de_passe):
    comptes.preparer_equipe(conn)
    assert orch.connecter("Conseiller", mots_de_passe[Role.CONSEILLER]) == CONSEILLER
    assert orch.connecter("responsable", mots_de_passe[Role.RESPONSABLE]) == RESPONSABLE
    assert orch.connecter("responsable", mots_de_passe[Role.CONSEILLER]) is None

    # Changé ou vidé dans `.env` : l'ancien ne marche plus, sans effacer la base.
    ancien = mots_de_passe[Role.CONSEILLER]
    mots_de_passe[Role.CONSEILLER] = "nouveau-secret"
    mots_de_passe[Role.RESPONSABLE] = ""
    comptes.preparer_equipe(conn)
    assert orch.connecter("conseiller", ancien) is None
    assert orch.connecter("conseiller", "nouveau-secret")
    assert orch.connecter("responsable", "responsable-test") is None


def test_mot_de_passe_d_equipe_trop_court(orch, conn, mots_de_passe):
    mots_de_passe[Role.CONSEILLER] = "court"
    comptes.preparer_equipe(conn)
    assert orch.connecter("conseiller", "court") is None
    assert comptes.equipe_fermee() == [Role.CONSEILLER]


def test_preparer_l_equipe_ne_debloque_pas(orch, conn, mots_de_passe):
    """Relancer l'application ne doit pas offrir cinq essais de plus."""
    comptes.preparer_equipe(conn)
    for _ in range(5):
        orch.connecter("conseiller", "mauvais-mot")
    comptes.preparer_equipe(conn)
    assert orch.connecter("conseiller", mots_de_passe[Role.CONSEILLER]) is None


def test_donnees_de_test_gardent_l_equipe(conn, mots_de_passe, horloge):
    recreer(conn)
    generer(conn)
    assert compter(conn, "comptes") == 2, "les 60 clients fictifs n'ont pas de compte"
    assert Orchestrateur(conn).connecter("conseiller", mots_de_passe[Role.CONSEILLER])
    decideurs = {d[0] for d in conn.execute("SELECT DISTINCT tranchee_par FROM validations")}
    assert decideurs == {CONSEILLER.id}


# --- Rôles, vérifiés par la passerelle ---


@pytest.fixture
def paiement_a_valider(p, demander, conn):
    demande = demander()
    return p.pour(Agent.SECURITY).executer(
        "creer_validation", type="paiement", element_id=demande.id
    )


@pytest.fixture
def script_a_valider(p):
    conseil = Recommandation(
        cible="script", constat="c", proposition="p", indicateur_justificatif="i",
        script_propose="1. Nouveau script",
    )  # fmt: skip
    id = p.pour(Agent.STRATEGY).executer("ecrire_recommandation", recommandation=conseil)
    return p.pour(Agent.SECURITY).executer("creer_validation", type="script", element_id=id)


def verifier_refus(conn, orch, validation_id, compte):
    with pytest.raises(ActionInterdite):
        orch.trancher(validation_id, True, compte)
    decision = conn.execute("SELECT decision FROM validations WHERE id = ?", (validation_id,))
    assert decision.fetchone()[0] is None
    assert compter(conn, "alertes", regle=Regle.DROITS) == 1
    refus = conn.execute("SELECT contenu FROM evenements WHERE type = 'action_refusee'").fetchone()
    assert json.loads(refus[0])["parametres"]["compte_id"] == compte.id
    assert compter(conn, "evenements", type="trancher_validation") == 0


def test_client_ne_peut_pas_valider(conn, orch, paiement_a_valider):
    verifier_refus(conn, orch, paiement_a_valider, orch.inscrire("Nour", SECRET))


def test_client_ne_peut_pas_valider_un_script(conn, orch, script_a_valider):
    verifier_refus(conn, orch, script_a_valider, orch.inscrire("Nour", SECRET))


def test_conseiller_ne_peut_pas_valider_un_script(conn, orch, script_a_valider):
    verifier_refus(conn, orch, script_a_valider, CONSEILLER)


def test_responsable_ne_peut_pas_valider_un_paiement(conn, orch, paiement_a_valider):
    verifier_refus(conn, orch, paiement_a_valider, RESPONSABLE)


def test_role_relu_dans_la_base(conn, orch, paiement_a_valider):
    """Un objet `Compte` modifié en mémoire ne donne aucun pouvoir."""
    compte = orch.inscrire("Nour", SECRET)
    faux = compte.model_copy(update={"role": Role.CONSEILLER})
    verifier_refus(conn, orch, paiement_a_valider, faux)


def test_compte_inconnu_ne_peut_pas_valider(conn, orch, paiement_a_valider):
    verifier_refus(
        conn, orch, paiement_a_valider, CONSEILLER.model_copy(update={"id": "inconnu"})
    )


def test_journal_dit_qui_a_decide(conn, orch, script_a_valider):
    orch.trancher(script_a_valider, True, RESPONSABLE)
    decideur = conn.execute("SELECT tranchee_par FROM validations").fetchone()[0]
    evenement = conn.execute(
        "SELECT contenu FROM evenements WHERE type = 'trancher_validation'"
    ).fetchone()
    assert decideur == json.loads(evenement[0])["compte_id"] == RESPONSABLE.id


def test_seul_le_responsable_demande_une_recommandation(conn, orch):
    for compte in (CONSEILLER, orch.inscrire("Nour", SECRET)):
        with pytest.raises(ActionInterdite):
            orch.demander_recommandation(compte)
    assert compter(conn, "alertes", regle=Regle.DROITS) == 2
    assert compter(conn, "evenements", type="lire_donnees") == 0, "refusé avant tout calcul"


def test_seul_un_client_ouvre_une_conversation(conn, orch):
    for compte in (CONSEILLER, RESPONSABLE):
        with pytest.raises(OperationInvalide):
            orch.demarrer(compte)
    assert compter(conn, "conversations") == 0


# --- Limites connues, corrigées par les comptes ---


def test_quatrieme_tentative_bloquee_dans_une_nouvelle_conversation(orch, conn, modeles):
    modeles.reponses["groq"] = json_sales(**ACCORD)
    compte = orch.inscrire("Nour", SECRET)
    for _ in range(3):
        tour = orch.recevoir(orch.demarrer(compte), "Je paie comptant.", StatutPaiement.REFUSE)
        assert tour.paiement == StatutPaiement.REFUSE
    tour = orch.recevoir(orch.demarrer(compte), "Je paie comptant.")
    assert (tour.paiement, tour.texte) == (StatutPaiement.BLOQUE, PAIEMENT_BLOQUE)
    assert compter(conn, "alertes", regle=Regle.TENTATIVES) == 1

    # Le compteur suit le compte, pas toute l'application.
    assert orch.recevoir(orch.demarrer(client(orch)), "Je paie comptant.").paiement == (
        StatutPaiement.REUSSI
    )


# --- Base ---


def test_ancienne_base_reconnue(tmp_path):
    """Une base d'avant les comptes : une explication, pas une erreur SQL au milieu d'une page."""
    with closing(sqlite3.connect(tmp_path / "vieille.db")) as c:
        c.execute("CREATE TABLE validations (id TEXT PRIMARY KEY)")
        with pytest.raises(BaseAncienne, match="data.seed"):
            initialiser(c)
        assert c.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0] == 2, "intacte"
    with closing(connecter(tmp_path / "vieille.db")) as c:
        recreer(c)  # ce que fait `python -m data.seed`
        initialiser(c)


def test_un_client_a_toujours_un_dossier(conn):
    """La base refuse un compte client sans client, ou un conseiller qui en serait un."""
    conn.execute("INSERT INTO clients (id, nom, source) VALUES ('c', 'C', 'demo')")
    for role, client_id in (("client", None), ("conseiller", "c")):
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO comptes (id, identifiant, role, client_id, cree_le)"
                " VALUES ('x', 'X', ?, ?, '2027-01-15')",
                (role, client_id),
            )
