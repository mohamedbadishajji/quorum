"""Mot de passe oublié : code de secours, reprise d'un compte et sessions fermées."""

import json
import re
import sqlite3
from contextlib import closing

import pytest

from agents import security
from conftest import CONSEILLER, RESPONSABLE, compter
from core import comptes, config, ui
from core.comptes import CODE_FAUX, ECHEC, SaisieRefusee
from core.db import VERSION, VERSION_SANS_SECOURS, connecter, initialiser
from core.gateway import DROITS, ActionInterdite, OperationInvalide
from core.orchestrator import Orchestrateur
from core.schemas import Agent, Regle, Role
from test_pages import (
    CLIENT,
    CONNEXION,
    INSCRIPTION,
    MES_ACHATS,
    MON_COMPTE,
    OUBLI,
    VALIDATION,
    base,  # noqa: F401
    client1_en_attente,
    cliquer,
    composant,
    composants,
    en_memoire,
    lire,  # noqa: F401
    ouvrir,
    tout,
)

SECRET, NOUVEAU, TROISIEME = "cheval-agrafe-7", "lampe-violette-3", "tapis-orange-52"
FORME = re.compile(r"[0-9A-HJKMNP-TV-Z]{4}(-[0-9A-HJKMNP-TV-Z]{4}){3}")
FAUX = "ZZZZ-ZZZZ-ZZZZ-ZZZZ"


@pytest.fixture
def orch(conn, horloge):
    return Orchestrateur(conn, horloge=horloge)


@pytest.fixture
def salma(orch):
    """Un compte inscrit et son code de secours."""
    compte = orch.inscrire("Salma", SECRET)
    return compte, orch.creer_code(compte, SECRET)


@pytest.fixture
def equipe(monkeypatch):
    """Comme deux valeurs dans `.env`."""
    choisis = {Role.CONSEILLER: "conseil-de-test", Role.RESPONSABLE: "responsable-test"}
    monkeypatch.setattr(config, "MOTS_DE_PASSE", choisis)
    return choisis


# --- Le code ---


def test_code_de_80_bits_facile_a_recopier(orch):
    """Ni I, ni L, ni O, ni U : ils se confondent avec 1, 0 et V."""
    compte = orch.inscrire("Salma", SECRET)
    codes = {orch.creer_code(compte, SECRET) for _ in range(20)}
    assert len(codes) == 20 and all(FORME.fullmatch(code) for code in codes)
    assert len(comptes.ALPHABET) == 32


def test_code_jamais_en_clair(orch, conn, salma):
    compte, code = salma
    orch.recuperer("Salma", code, NOUVEAU)
    ecrit = "\n".join(conn.iterdump())
    assert code not in ecrit and code.replace("-", "") not in ecrit and NOUVEAU not in ecrit
    empreinte = conn.execute("SELECT empreinte FROM secours WHERE compte_id = ?", (compte.id,))
    journal = "".join(e[0] for e in conn.execute("SELECT contenu FROM evenements"))
    assert empreinte.fetchone()[0].split("$")[1] not in journal
    assert "$" not in journal and "Salma" not in journal


@pytest.mark.parametrize("compte", ["mauvais", "demo", "equipe"])
def test_code_refuse(orch, conn, compte, equipe):
    """Le mot de passe est demandé, et seuls les comptes inscrits ont un code."""
    comptes.preparer_equipe(conn)
    if compte == "mauvais":
        with pytest.raises(SaisieRefusee) as refus:
            orch.creer_code(orch.inscrire("Salma", SECRET), "mauvais-mot")
        assert refus.value.champ == "ancien"
    elif compte == "demo":
        with pytest.raises(SaisieRefusee):
            orch.creer_code(orch.essayer("Nour T."), "")
    else:
        with pytest.raises(OperationInvalide):
            orch.creer_code(CONSEILLER, equipe[Role.CONSEILLER])
    assert not conn.execute(
        "SELECT 1 FROM secours s JOIN comptes c ON c.id = s.compte_id WHERE c.role = 'client'"
    ).fetchall()


def test_client_de_la_demo_sans_code_meme_par_la_passerelle(p, orch):
    """Sans mot de passe, son compte ne doit jamais pouvoir être repris."""
    with pytest.raises(OperationInvalide):
        p.pour(Agent.SECURITY).executer(
            "enregistrer_code", compte_id=orch.essayer("Nour T.").id, empreinte_code="a$b"
        )


# --- Reprendre un compte ---


def test_mot_de_passe_oublie(orch, salma):
    compte, code = salma
    repris, nouveau_code = orch.recuperer("Salma", code, NOUVEAU)
    assert repris == compte and FORME.fullmatch(nouveau_code) and nouveau_code != code
    assert orch.connecter("Salma", NOUVEAU) == compte
    assert orch.connecter("Salma", SECRET) is None


def test_code_utilisable_une_seule_fois(orch, salma):
    _, code = salma
    _, suivant = orch.recuperer("Salma", code, NOUVEAU)
    with pytest.raises(SaisieRefusee):
        orch.recuperer("Salma", code, TROISIEME)
    assert orch.connecter("Salma", NOUVEAU)
    assert orch.recuperer("Salma", suivant, TROISIEME)


def test_nouveau_code_remplace_l_ancien(orch, salma):
    compte, ancien = salma
    nouveau = orch.creer_code(compte, SECRET)
    with pytest.raises(SaisieRefusee):
        orch.recuperer("Salma", ancien, NOUVEAU)
    assert orch.recuperer("Salma", nouveau, NOUVEAU)


@pytest.mark.parametrize("ecriture", ["minuscules", "sans tirets", "espaces", "confusions"])
def test_code_recopie_a_la_main(orch, conn, monkeypatch, ecriture):
    monkeypatch.setattr(comptes, "_tirer_un_code", lambda: "K01F-2MXP-9RTD-WH4C")
    orch.creer_code(orch.inscrire("Salma", SECRET), SECRET)
    ecrit = {
        "minuscules": "k01f-2mxp-9rtd-wh4c", "sans tirets": "K01F2MXP9RTDWH4C",
        "espaces": " K01F 2MXP 9RTD  WH4C ", "confusions": "KOIF-2MXP-9RTD-WH4C",
    }[ecriture]  # fmt: skip
    assert orch.recuperer(" salma ", ecrit, NOUVEAU)


@pytest.mark.parametrize("incomplet", ["", "K7QF", "K7QF-2MXP-9RTD-WH4", "K7QF-2MXP-9RTD-WH4CC", "é" * 16])
def test_code_mal_forme_explique_sans_compter(orch, conn, salma, incomplet):
    """Un oubli de recopie n'est pas un essai, et l'explication ne dit rien du compte."""
    for identifiant in ("Salma", "Inconnu"):
        with pytest.raises(SaisieRefusee, match="16") as refus:
            orch.recuperer(identifiant, incomplet, NOUVEAU)
        assert refus.value.champ == "code"
    assert compter(conn, "secours", echecs=0) == 1


def test_meme_refus_pour_tous(orch, conn, salma, equipe, monkeypatch):
    """Ni le message, ni le calcul ne disent si le compte existe ou s'il a un code."""
    comptes.preparer_equipe(conn)
    orch.inscrire("Sans-code", SECRET)
    calculs = []
    vrai = comptes._empreinte
    monkeypatch.setattr(comptes, "_empreinte", lambda *a: calculs.append(1) or vrai(*a))
    for identifiant in ("Salma", "Inconnu", "Sans-code", "conseiller", "", "Nour T."):
        with pytest.raises(SaisieRefusee) as refus:
            orch.recuperer(identifiant, FAUX, NOUVEAU)
        assert (str(refus.value), refus.value.champ) == (CODE_FAUX, "code")
    assert len(calculs) == 6


@pytest.mark.parametrize("faible", ["court", "motdepasse", "SALMA-SALMA"])
def test_nouveau_mot_de_passe_faible(orch, conn, faible):
    compte = orch.inscrire("Salma-salma", SECRET)
    code = orch.creer_code(compte, SECRET)
    with pytest.raises(SaisieRefusee) as refus:
        orch.recuperer("Salma-salma", code, faible)
    assert refus.value.champ == "mot_de_passe"
    assert orch.recuperer("Salma-salma", code, NOUVEAU), "le code sert encore"


def test_cinq_codes_faux(orch, conn, horloge, salma):
    compte, code = salma
    for _ in range(config.MAX_ECHECS):
        assert compter(conn, "alertes") == 0
        with pytest.raises(SaisieRefusee):
            orch.recuperer("Salma", FAUX, NOUVEAU)
    assert compter(conn, "alertes", regle=Regle.CONNEXION) == 1
    alerte = conn.execute("SELECT contenu FROM evenements WHERE type = 'alerte'").fetchone()[0]
    assert json.loads(alerte)["compte_id"] == compte.id and "code" in json.loads(alerte)["raison"]
    with pytest.raises(SaisieRefusee):  # le bon code ne suffit plus
        orch.recuperer("Salma", code, NOUVEAU)
    assert orch.connecter("Salma", SECRET) == compte, "le mot de passe marche encore"
    horloge.avancer(15)
    assert orch.recuperer("Salma", code, NOUVEAU)


def test_quatre_codes_faux_puis_le_bon(orch, conn, salma):
    _, code = salma
    for _ in range(config.MAX_ECHECS - 1):
        with pytest.raises(SaisieRefusee):
            orch.recuperer("Salma", FAUX, NOUVEAU)
    orch.recuperer("Salma", code, NOUVEAU)
    assert compter(conn, "secours", echecs=0) == 1, "le compteur repart de zéro"


def test_code_debloque_apres_cinq_mots_de_passe_faux(orch, salma):
    """C'est ce qui arrive à une personne qui a oublié : elle ne doit pas attendre."""
    compte, code = salma
    for _ in range(config.MAX_ECHECS):
        orch.connecter("Salma", "mauvais-mot")
    assert orch.connecter("Salma", SECRET) is None
    orch.recuperer("Salma", code, NOUVEAU)
    assert orch.connecter("Salma", NOUVEAU) == compte


def test_deux_reprises_en_meme_temps(p, orch, conn, salma):
    """Deux demandes calculées ensemble avec le même code : une seule passe."""
    compte, _ = salma
    lu = conn.execute("SELECT empreinte FROM secours").fetchone()[0]
    reprendre = p.pour(Agent.SECURITY).executer
    demande = dict(compte_id=compte.id, juste=True, empreinte_code=lu)
    assert reprendre("reprendre_compte", **demande, empreinte="a$b", empreinte_nouvelle="c$d")
    assert not reprendre("reprendre_compte", **demande, empreinte="e$f", empreinte_nouvelle="g$h")
    garde = conn.execute("SELECT mot_de_passe FROM comptes WHERE id = ?", (compte.id,))
    assert garde.fetchone()[0] == "a$b"


def test_l_equipe_ne_se_reprend_pas_avec_un_code(p, orch, conn, equipe):
    """Même si une ligne existe : celle de l'équipe garde l'empreinte de `.env`."""
    comptes.preparer_equipe(conn)
    assert p.pour(Agent.SECURITY).executer("chercher_code", identifiant="conseiller") is None
    lu = conn.execute("SELECT empreinte FROM secours WHERE compte_id = 'conseiller'").fetchone()[0]
    assert not p.pour(Agent.SECURITY).executer(
        "reprendre_compte", compte_id="conseiller", juste=True, empreinte_code=lu,
        empreinte="a$b", empreinte_nouvelle="c$d",
    )  # fmt: skip
    assert orch.connecter("conseiller", equipe[Role.CONSEILLER])


@pytest.mark.parametrize("action", ["enregistrer_code", "chercher_code", "reprendre_compte"])
def test_seule_security_touche_aux_codes(p, action):
    assert [a for a, droits in DROITS.items() if action in droits] == [Agent.SECURITY]
    with pytest.raises(ActionInterdite):
        p.pour(Agent.SALES).executer(action, compte_id="x")
    assert action in ui.ACTIONS


# --- Équipe : son mot de passe se change dans l'application, `.env` sert en cas d'oubli ---


def test_equipe_change_son_mot_de_passe(orch, conn, equipe):
    comptes.preparer_equipe(conn)
    orch.changer_mot_de_passe(CONSEILLER, equipe[Role.CONSEILLER], NOUVEAU)
    comptes.preparer_equipe(conn)  # l'application est relancée
    assert orch.connecter("conseiller", NOUVEAU) == CONSEILLER
    assert orch.connecter("conseiller", equipe[Role.CONSEILLER]) is None
    assert orch.connecter("responsable", equipe[Role.RESPONSABLE]) == RESPONSABLE


def test_equipe_qui_oublie_passe_par_env(orch, conn, equipe):
    comptes.preparer_equipe(conn)
    orch.changer_mot_de_passe(CONSEILLER, equipe[Role.CONSEILLER], NOUVEAU)
    equipe[Role.CONSEILLER] = TROISIEME
    comptes.preparer_equipe(conn)
    assert orch.connecter("conseiller", TROISIEME) and orch.connecter("conseiller", NOUVEAU) is None
    equipe[Role.CONSEILLER] = ""  # vidé : fermé, même après un changement dans l'application
    comptes.preparer_equipe(conn)
    assert orch.connecter("conseiller", TROISIEME) is None
    equipe[Role.CONSEILLER] = TROISIEME
    comptes.preparer_equipe(conn)
    assert orch.connecter("conseiller", TROISIEME), "rouvert avec la même valeur"


# --- Base ---


def test_base_sans_secours_completee_sans_rien_perdre(tmp_path):
    """La base du propriétaire n'est pas effacée : il lui manque seulement une table."""
    with closing(connecter(tmp_path / "avant.db")) as c:
        initialiser(c)
        compte = Orchestrateur(c).inscrire("Salma", SECRET)
        c.execute("DROP TABLE secours")
        c.execute(f"PRAGMA user_version = {VERSION_SANS_SECOURS}")
        c.commit()
        initialiser(c)
        assert c.execute("PRAGMA user_version").fetchone()[0] == VERSION
        orch = Orchestrateur(c)
        assert orch.connecter("Salma", SECRET) == compte
        assert orch.recuperer("Salma", orch.creer_code(compte, SECRET), NOUVEAU)


def test_un_seul_code_par_compte(conn, salma):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO secours (compte_id, empreinte, cree_le) VALUES (?, 'a$b', '2027-01-15')",
            (salma[0].id,),
        )


# --- Filtre du chat ---


@pytest.mark.parametrize("ecrit", ["K7QF-2MXP-9RTD-WH4C", "k7qf-2mxp-9rtd-wh4c", "K7QF 2MXP 9RTD WH4C"])
def test_code_masque_dans_le_chat(ecrit):
    """Un code écrit à Ora partirait chez Groq ou Gemini, et resterait dans la base."""
    texte = security.filtrer(f"Mon code est {ecrit}, aidez-moi.", lambda _: None).texte
    assert texte == "Mon code est [code masqué], aidez-moi."


@pytest.mark.parametrize(
    "normal",
    [
        "Je suis prêt pour l'IA en 2027.", "AGT-301 ou ML-201 ?",
        "Je pars vers Sfax dans cent jours.",  # quatre mots faits de lettres permises
    ],
)  # fmt: skip
def test_phrase_normale_jamais_masquee(normal):
    assert security.filtrer(normal, lambda _: None).texte == normal


# --- Page « Mot de passe oublié » ---


@pytest.fixture
def inscrit(lire):  # noqa: F811
    orch = Orchestrateur(lire)
    compte = orch.inscrire("Salma", SECRET)
    return compte, orch.creer_code(compte, SECRET)


def demander(at, identifiant, code, nouveau):
    for champ, valeur in zip(at.text_input, (identifiant, code, nouveau), strict=True):
        champ.set_value(valeur)
    return cliquer(at, "Changer le mot de passe")


def code_affiche(at) -> str | None:
    donnees = composant(at, "code")
    return donnees and json.loads(donnees)["code"]


def test_lien_depuis_la_connexion():
    assert "Mot de passe oublié ?" in [lien.label for lien in ouvrir(CONNEXION).page_link]


def test_page_oubli_de_bout_en_bout(lire, inscrit):  # noqa: F811
    compte, code = inscrit
    at = demander(ouvrir(OUBLI), "Salma", code, NOUVEAU)
    nouveau_code = code_affiche(at)
    assert FORME.fullmatch(nouveau_code) and nouveau_code != code
    assert not at.text_input, "le formulaire laisse la place au nouveau code"
    assert "compte_id" not in at.session_state, "le code est montré avant d'entrer"
    cliquer(at, "J'ai noté mon code")
    assert at.session_state["compte_id"] == compte.id and at.chat_input
    assert code_affiche(at) is None
    assert nouveau_code not in en_memoire(at) and NOUVEAU not in en_memoire(at)
    assert Orchestrateur(lire).connecter("Salma", NOUVEAU)


@pytest.mark.parametrize(
    "identifiant,code,nouveau,place",
    [
        ("Salma", FAUX, NOUVEAU, 2), ("Inconnu", FAUX, NOUVEAU, 2),
        ("Salma", "K7QF", NOUVEAU, 2), ("Salma", None, "court", 3),
    ],
)  # fmt: skip
def test_page_oubli_erreur_sous_le_bon_champ(inscrit, identifiant, code, nouveau, place):
    at = demander(ouvrir(OUBLI), identifiant, code or inscrit[1], nouveau)
    ordre = [e.type for e in at.main if e.type in ("text_input", "error")]
    assert ordre.index("error") == place and len(at.error) == 1
    assert code_affiche(at) is None


def test_refus_vu_par_la_scene(inscrit):
    at = ouvrir(OUBLI)
    assert json.loads(composant(at, "portail"))["refus"] == 0
    demander(at, "Salma", FAUX, NOUVEAU)
    scene = json.loads(composant(at, "portail"))
    assert (scene["refus"], scene["ouvert"]) == (1, False)
    demander(at, "Salma", inscrit[1], NOUVEAU)
    assert json.loads(composant(at, "portail"))["ouvert"] is True


def test_double_clic_sur_la_reprise(lire, inscrit):  # noqa: F811
    """Le deuxième clic montre le même code, au lieu d'annoncer un code faux."""
    compte, code = inscrit
    at = ouvrir(OUBLI)
    etat = at.session_state["reprise"]
    resultat = Orchestrateur(lire).recuperer("Salma", code, NOUVEAU)

    class PremierClic:
        """Il termine pendant que le deuxième attend son tour."""

        def __enter__(self):
            etat.compte, etat.code = resultat

        def __exit__(self, *erreur):
            return None

    etat.verrou = PremierClic()
    demander(at, "Salma", code, NOUVEAU)
    assert not at.error and code_affiche(at) == resultat[1]
    assert compter(lire, "secours", echecs=0) == compter(lire, "secours")


def test_page_oubli_explique_les_autres_cas():
    """Sans code, ou pour l'équipe : la page dit quoi faire."""
    texte = tout(ouvrir(OUBLI))
    assert "nouveau compte" in texte and ".env" in texte and "e-mail" in texte


def test_page_oubli_reconnue_par_le_navigateur():
    nom, code, secret = ouvrir(OUBLI).text_input
    assert (nom.proto.autocomplete, secret.proto.autocomplete) == ("username", "new-password")
    assert code.proto.autocomplete == "off"
    assert secret.proto.type == secret.proto.PASSWORD


def test_exemples_de_la_page_oubli_sont_vrais():
    """Le code montré en exemple est tiré au hasard, et son empreinte est la vraie."""
    pile = json.loads(composant(ouvrir(OUBLI), "pile"))
    premiere = dict(pile["cartes"][0]["lignes"])
    assert FORME.fullmatch(premiere["Vous notez"])
    assert re.fullmatch(r"[0-9a-f]{8,}…", premiere["La base garde"])
    ecrit = json.dumps(pile, ensure_ascii=False)
    assert str(config.DUREE_BLOCAGE.seconds // 60) in ecrit and str(config.MAX_ECHECS) in ecrit


# --- Inscription : le code est montré avant d'entrer ---


def inscrire(at):
    at.text_input[0].set_value("Salma")
    at.text_input[1].set_value(SECRET)
    return cliquer(at, "Créer mon compte")


def test_inscription_donne_un_code(lire):  # noqa: F811
    at = inscrire(ouvrir(INSCRIPTION))
    code = code_affiche(at)
    assert FORME.fullmatch(code) and not at.text_input
    assert "une seule fois" in tout(at)
    cliquer(at, "J'ai noté mon code")
    assert at.chat_input and code_affiche(at) is None
    assert Orchestrateur(lire).recuperer("Salma", code, NOUVEAU)


def test_inscription_survit_a_un_code_impossible(lire, monkeypatch):  # noqa: F811
    """Le compte est créé : la personne entre, et créera son code sur « Mon compte »."""

    def panne(*_):
        raise sqlite3.OperationalError("base occupée")

    monkeypatch.setattr(Orchestrateur, "creer_code", panne)
    at = inscrire(ouvrir(INSCRIPTION))
    assert not at.exception and at.chat_input
    assert compter(lire, "comptes", role="client") == 1


# --- Mon compte ---


def remplir(at, bouton, *valeurs, debut=0):
    for champ, valeur in zip(at.text_input[debut:], valeurs, strict=False):
        champ.set_value(valeur)
    return cliquer(at, bouton)


def test_nouveau_code_depuis_mon_compte(lire, inscrit):  # noqa: F811
    compte, ancien = inscrit
    at = remplir(ouvrir(MON_COMPTE, compte), "Créer un nouveau code", SECRET, debut=2)
    code = code_affiche(at)
    assert FORME.fullmatch(code) and code != ancien
    assert [champ.value for champ in at.text_input] == ["", "", ""][: len(at.text_input)]
    cliquer(at, "J'ai noté mon code")
    assert code_affiche(at) is None
    assert Orchestrateur(lire).recuperer("Salma", code, NOUVEAU)


def test_nouveau_code_demande_le_mot_de_passe(inscrit):
    at = remplir(ouvrir(MON_COMPTE, inscrit[0]), "Créer un nouveau code", "mauvais-mot", debut=2)
    assert "actuel" in at.error[0].value and code_affiche(at) is None


def test_compte_sans_code_le_dit(lire):  # noqa: F811
    """Un compte créé avant cette fonction n'a pas de code."""
    compte = Orchestrateur(lire).inscrire("Salma", SECRET)
    assert "pas encore de code" in tout(ouvrir(MON_COMPTE, compte))


@pytest.mark.parametrize("compte", [CONSEILLER, RESPONSABLE], ids=lambda c: c.role)
def test_equipe_change_le_sien_sur_mon_compte(lire, equipe, compte):  # noqa: F811
    at = ouvrir(MON_COMPTE, compte)
    assert len(at.text_input) == 2, "pas de code de secours pour l'équipe"
    remplir(at, "Changer le mot de passe", equipe[compte.role], NOUVEAU)
    assert "Mot de passe changé" in at.success[0].value
    assert at.session_state["compte_id"] == compte.id and len(at.text_input) == 2
    assert Orchestrateur(lire).connecter(compte.identifiant, NOUVEAU)
    assert f"MOT_DE_PASSE_{compte.role.upper()}" in tout(at)


# --- Changer de mot de passe ferme les autres sessions ---


@pytest.mark.parametrize("chemin", ["changement", "code"])
def test_les_autres_onglets_se_ferment(lire, inscrit, chemin):  # noqa: F811
    """Une personne qui utiliserait le compte à votre place perd son accès."""
    compte, code = inscrit
    autre = ouvrir(CLIENT, compte)
    assert autre.chat_input
    if chemin == "code":
        Orchestrateur(lire).recuperer("Salma", code, NOUVEAU)
    else:
        moi = remplir(ouvrir(MON_COMPTE, compte), "Changer le mot de passe", SECRET, NOUVEAU)
        assert moi.success and "réservée" not in tout(moi.run()), "cet onglet reste ouvert"
        moi.switch_page(CLIENT).run()
        assert moi.chat_input
    autre.run()
    assert not autre.chat_input and "réservée" in tout(autre)
    autre.switch_page(MES_ACHATS).run()
    assert "réservée" in tout(autre)


def test_un_nouveau_code_ne_ferme_rien(lire, inscrit):  # noqa: F811
    autre = ouvrir(CLIENT, inscrit[0])
    Orchestrateur(lire).creer_code(inscrit[0], SECRET)
    assert autre.run().chat_input


def test_session_fermee_ne_valide_plus_rien(lire, equipe):  # noqa: F811
    """La page Validation se rafraîchit seule, sans relire le compte : elle vérifie aussi."""
    client1_en_attente()
    at = ouvrir(VALIDATION, CONSEILLER)
    Orchestrateur(lire).changer_mot_de_passe(CONSEILLER, equipe[Role.CONSEILLER], NOUVEAU)
    cliquer(at, "Accepter")
    assert lire.execute("SELECT decision FROM validations").fetchone()[0] is None
    assert "réservée" in tout(at)


def test_session_ne_garde_pas_l_empreinte(lire, inscrit):  # noqa: F811
    at = ouvrir(CONNEXION)
    at.text_input[0].set_value("Salma")
    at.text_input[1].set_value(SECRET)
    cliquer(at, "Se connecter")
    ligne = lire.execute("SELECT mot_de_passe FROM comptes WHERE cle = 'salma'").fetchone()[0]
    assert ligne.split("$")[1] not in en_memoire(at)
    assert at.session_state["compte_id"] == inscrit[0].id and at.chat_input


def test_decor_ne_recoit_ni_code_ni_mot_de_passe(inscrit):
    at = demander(ouvrir(OUBLI), "Salma", "AAAA-BBBB-CCCC-DDDD", "secret-temoin")
    recu = "".join(c for nom in ("portail", "pile") for c in composants(at, nom))
    assert "AAAA" not in recu and "emoin" not in recu and "Salma" not in recu
    assert ECHEC not in tout(at)
