"""Pages Connexion et Inscription, et accès à chaque page selon le rôle."""

import sqlite3

import pytest

from conftest import CONSEILLER, RESPONSABLE, compter
from core import config, ui
from core.comptes import ECHEC
from core.db import recreer
from core.orchestrator import SCENARIOS, Orchestrateur
from core.schemas import Role
from test_pages import (
    ACCUEIL,
    CLIENT,
    CONNEXION,
    DASHBOARD,
    INSCRIPTION,
    MES_ACHATS,
    MON_COMPTE,
    VALIDATION,
    base,  # noqa: F401
    boutons,
    client1_en_attente,
    cliquer,
    composant,
    ecrire,
    en_memoire,
    fil,
    lire,  # noqa: F401
    ouvrir,
    tout,
)

SECRET = "cheval-agrafe-7"
MENUS = {
    None: ["Accueil", "Connexion", "Inscription"],
    Role.CLIENT: ["Accueil", "Client", "Mes achats"],
    Role.CONSEILLER: ["Accueil", "Validation"],
    Role.RESPONSABLE: ["Accueil", "Dashboard", "Validation"],
}


@pytest.fixture(autouse=True)
def mots_de_passe(monkeypatch):
    choisis = {Role.CONSEILLER: "conseil-de-test", Role.RESPONSABLE: "responsable-test"}
    monkeypatch.setattr(config, "MOTS_DE_PASSE", choisis)
    return choisis


def remplir(at, identifiant: str, mot_de_passe: str, bouton: str):
    at.text_input[0].set_value(identifiant)
    at.text_input[1].set_value(mot_de_passe)
    return cliquer(at, bouton)


def connecte(at) -> str | None:
    """Identifiant du compte ouvert dans cet onglet."""
    return at.session_state["compte_id"] if "compte_id" in at.session_state else None


def page(at) -> str:
    return composant(at, "enseigne") or composant(at, "portail") or ""


# --- Accès aux pages ---


@pytest.mark.parametrize("role", [None, *Role])
@pytest.mark.parametrize(
    "adresse,permis",
    [
        (CLIENT, {Role.CLIENT}),
        (VALIDATION, {Role.CONSEILLER, Role.RESPONSABLE}),
        (DASHBOARD, {Role.RESPONSABLE}),
        (MES_ACHATS, {Role.CLIENT}),
        (MON_COMPTE, set(Role)),
    ],
)
def test_page_fermee_sans_le_bon_role(lire, adresse, permis, role):  # noqa: F811
    """Chaque page, chaque rôle, même avec une adresse tapée à la main."""
    client1_en_attente()  # de quoi remplir chaque page
    compte = {
        None: None, Role.CONSEILLER: CONSEILLER, Role.RESPONSABLE: RESPONSABLE,
        Role.CLIENT: Orchestrateur(lire).essayer("Lina M."),
    }[role]  # fmt: skip
    avant = compter(lire, "evenements", emetteur="financial_analyst")
    at = ouvrir(adresse, compte)
    ouverte = {
        CLIENT: at.chat_input, DASHBOARD: at.metric, VALIDATION: "Alertes de" in tout(at),
        MES_ACHATS: "Aucun achat" in tout(at), MON_COMPTE: composant(at, "badge"),
    }[adresse]  # fmt: skip
    assert bool(ouverte) == (role in permis)
    if role not in permis:
        assert "réservée" in tout(at)
        assert "900 DT" not in tout(at) and not (at.metric or at.expander or at.chat_message)
        if Role.CLIENT not in permis:  # sinon, la page propose de jouer « Nour T. »
            assert "Nour T." not in tout(at)
        assert any("compte" in lien.label or "connecter" in lien.label for lien in at.page_link)
        assert compter(lire, "evenements", emetteur="financial_analyst") == avant


@pytest.mark.parametrize("role", [None, *Role])
def test_menu_de_chaque_role(lire, role):  # noqa: F811
    compte = {
        None: None, Role.CONSEILLER: CONSEILLER, Role.RESPONSABLE: RESPONSABLE,
        Role.CLIENT: Orchestrateur(lire).essayer("Lina M."),
    }[role]  # fmt: skip
    for adresse in (ACCUEIL, CONNEXION):
        at = ouvrir(adresse, compte)
        menu = [lien.label for lien in at.page_link][: len(MENUS[role])]
        assert menu == MENUS[role]
        assert len(at.sidebar) == 0


def test_validation_selon_le_role(lire):  # noqa: F811
    """Un bouton que la passerelle refuserait n'est pas affiché."""
    client1_en_attente()
    conseiller = tout(ouvrir(VALIDATION, CONSEILLER))
    responsable = tout(ouvrir(VALIDATION, RESPONSABLE))
    assert "Paiements à valider (1)" in conseiller and "Script de vente" not in conseiller
    assert "Script de vente à valider (0)" in responsable and "Paiements" not in responsable
    assert "Alertes de sécurité" in conseiller and "Alertes de sécurité" in responsable
    assert boutons(ouvrir(VALIDATION, RESPONSABLE)) == []


# --- Connexion ---


@pytest.mark.parametrize(
    "identifiant,cle,titre",
    [("conseiller", Role.CONSEILLER, "Validation"), ("Responsable", Role.RESPONSABLE, "Dashboard")],
)
def test_connexion_de_l_equipe(mots_de_passe, identifiant, cle, titre):
    at = remplir(ouvrir(CONNEXION), identifiant, mots_de_passe[cle], "Se connecter")
    assert connecte(at) == cle
    assert titre in page(at), "chaque rôle arrive sur sa page"


def test_mauvais_mot_de_passe_ou_pseudonyme_inconnu():
    for identifiant in ("conseiller", "personne", ""):
        at = remplir(ouvrir(CONNEXION), identifiant, "mauvais-mot", "Se connecter")
        assert [e.value for e in at.error] == [ECHEC]
        assert connecte(at) is None


def test_connexion_un_clic_pour_les_clients_de_la_demo(lire):  # noqa: F811
    for n, (nom, *_) in enumerate(ui.CLIENTS_DEMO.values(), start=1):
        at = cliquer(ouvrir(CONNEXION), f"Jouer {nom}")
        assert "formation" in page(at)
        compte = lire.execute("SELECT * FROM comptes WHERE id = ?", (connecte(at),)).fetchone()
        assert (compte["identifiant"], compte["role"]) == (nom, "client")
        cliquer(at, "Envoyer")
        assert fil(at)[0] == ("user", SCENARIOS[f"client{n}"][0])
    assert compter(lire, "comptes", role="client") == 3


def test_jamais_d_acces_rapide_pour_l_equipe():
    offerts = " ".join(boutons(ouvrir(CONNEXION))).lower()
    assert "conseiller" not in offerts and "responsable" not in offerts


def test_page_client_propose_les_clients_de_la_demo():
    """« Parler à Ora », sur l'accueil : un seul clic de plus suffit."""
    at = cliquer(ouvrir(CLIENT, None), "Jouer Nour T.")
    assert at.chat_input and "Nour T. trouve le prix" in tout(at)


def test_compte_ferme_sans_mot_de_passe(mots_de_passe):
    assert not ouvrir(CONNEXION).warning
    mots_de_passe |= {Role.CONSEILLER: "", Role.RESPONSABLE: "court"}
    texte = tout(ouvrir(CONNEXION))
    assert "MOT_DE_PASSE_CONSEILLER" in texte and "MOT_DE_PASSE_RESPONSABLE" in texte
    assert "court" not in texte.replace("trop court", "")


def test_deconnexion_vide_la_session(lire):  # noqa: F811
    """Le compte suivant ne voit rien du précédent."""
    at = cliquer(cliquer(ouvrir(CONNEXION), "Jouer Nour T."), "Envoyer")
    assert fil(at)
    cliquer(at, "Se déconnecter")
    assert connecte(at) is None and "chat" not in at.session_state
    cliquer(at, "Jouer Adam R.")
    assert fil(at) == []


def test_conversation_d_un_autre_jamais_montree(lire):  # noqa: F811
    """Ni à la première visite, ni si la session gardait une ancienne conversation."""
    premier = cliquer(cliquer(ouvrir(CONNEXION), "Jouer Nour T."), "Envoyer")
    autre = ouvrir(CLIENT, Orchestrateur(lire).essayer("Lina M."))
    assert fil(autre) == []
    autre.session_state["chat"].session_id = premier.session_state["chat"].session_id
    assert fil(autre.run()) == []


def test_changer_de_compte_sans_se_deconnecter(lire, mots_de_passe):  # noqa: F811
    at = cliquer(cliquer(ouvrir(CONNEXION), "Jouer Nour T."), "Envoyer")
    at.switch_page(CONNEXION).run()
    assert "Vous utilisez le compte « Nour T. »" in tout(at)
    remplir(at, "conseiller", mots_de_passe[Role.CONSEILLER], "Se connecter")
    assert connecte(at) == Role.CONSEILLER and "chat" not in at.session_state


def test_trois_onglets_trois_roles(mots_de_passe):
    client = cliquer(ouvrir(CONNEXION), "Jouer Nour T.")
    conseiller = remplir(
        ouvrir(CONNEXION), "conseiller", mots_de_passe[Role.CONSEILLER], "Se connecter"
    )
    for _ in SCENARIOS["client1"]:
        cliquer(client, "Envoyer")
    cliquer(conseiller.run(), "Accepter")
    assert "Réussi" in tout(client.run())


def test_mot_de_passe_oublie_apres_la_connexion(mots_de_passe):
    """Ni dans la session, ni dans l'état du champ que Streamlit garde en mémoire."""
    faux = remplir(ouvrir(CONNEXION), "conseiller", "un-mot-faux", "Se connecter")
    assert "un-mot-faux" in en_memoire(faux), "le champ le garde encore pour l'afficher"
    at = remplir(faux, "conseiller", mots_de_passe[Role.CONSEILLER], "Se connecter")
    assert mots_de_passe[Role.CONSEILLER] not in en_memoire(at)
    assert "un-mot-faux" not in en_memoire(at)


# --- Inscription ---


def test_inscription_puis_retour(lire):  # noqa: F811
    at = remplir(ouvrir(INSCRIPTION), "Salma", SECRET, "Créer mon compte")
    cliquer(at, "J'ai noté mon code")
    assert at.chat_input, "connecté tout de suite, sur la page Client"
    ecrire(at, "Bonjour, je débute.")
    cliquer(at, "Se déconnecter")
    cliquer(ouvrir(CLIENT), "Envoyer")  # un autre client écrit entre-temps

    remplir(at, "salma", SECRET, "Se connecter")
    assert ("user", "Bonjour, je débute.") in fil(at), "sa conversation reprend"
    assert compter(lire, "conversations") == 2


@pytest.mark.parametrize(
    "identifiant,mot_de_passe,explication",
    [
        ("nour@exemple.tn", SECRET, "e-mail"),
        ("Salma", "court", "8 caractères"),
        ("Conseiller", SECRET, "déjà pris"),
        ("", "", "pseudonyme"),
    ],
)
def test_inscription_refusee_avec_une_explication(lire, identifiant, mot_de_passe, explication):  # noqa: F811
    at = remplir(ouvrir(INSCRIPTION), identifiant, mot_de_passe, "Créer mon compte")
    assert explication in at.error[0].value
    assert connecte(at) is None and compter(lire, "comptes", role="client") == 0


def test_double_clic_sur_l_inscription(lire):  # noqa: F811
    """Streamlit relance la page : le compte à peine créé n'est pas annoncé « déjà pris »."""
    at = ouvrir(INSCRIPTION)
    etat = at.session_state["inscription"]

    class PremierClic:
        """Il termine pendant que le deuxième attend son tour."""

        def __enter__(self):
            orch = ui.orchestrateur()
            etat.compte, etat.identifiant = orch.inscrire("Salma", SECRET), "Salma"
            etat.code = orch.creer_code(etat.compte, SECRET)

        def __exit__(self, *erreur):
            return None

    etat.verrou = PremierClic()
    remplir(at, "Salma", SECRET, "Créer mon compte")
    assert not at.error and etat.code in composant(at, "code")
    cliquer(at, "J'ai noté mon code")
    assert connecte(at) == etat.compte.id
    assert compter(lire, "comptes", role="client") == 1


def test_inscription_ne_demande_aucune_donnee_personnelle():
    at = ouvrir(INSCRIPTION)
    assert [champ.label for champ in at.text_input] == ["Pseudonyme", "Mot de passe"]
    texte = tout(at)
    assert "autre site" in texte and "nom" in texte


def test_gestionnaire_de_mots_de_passe():
    """Le navigateur reconnaît les champs, et masque le mot de passe."""
    for adresse, attendu in ((CONNEXION, "current-password"), (INSCRIPTION, "new-password")):
        nom, secret = ouvrir(adresse).text_input
        assert nom.proto.autocomplete == "username"
        assert secret.proto.autocomplete == attendu
        assert secret.proto.type == secret.proto.PASSWORD


# --- Base ---


def test_base_ancienne_expliquee(base):  # noqa: F811
    with sqlite3.connect(base) as c:
        c.execute("CREATE TABLE validations (id TEXT PRIMARY KEY)")
    c.close()
    for adresse in (ACCUEIL, CLIENT, CONNEXION):
        assert "python -m data.seed" in ouvrir(adresse, None).error[0].value


def test_compte_disparu_avec_la_base(lire):  # noqa: F811
    at = cliquer(ouvrir(CONNEXION), "Jouer Nour T.")
    recreer(lire)
    at.run()
    assert not at.exception and not at.chat_input
    assert "Connexion" in [lien.label for lien in at.page_link]


def test_alerte_de_connexion_visible(lire, mots_de_passe):  # noqa: F811
    orch = Orchestrateur(lire)
    orch.inscrire("Salma", SECRET)
    for _ in range(5):
        orch.connecter("Salma", "mauvais-mot")
    alerte = ouvrir(VALIDATION, CONSEILLER).dataframe[0].value.iloc[0]
    assert alerte["Type"] == "Compte bloqué" and "15 minutes" in alerte["Détail"]
    assert alerte["Compte"] == "Salma"
