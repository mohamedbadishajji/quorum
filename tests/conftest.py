"""Outils communs à tous les tests."""

import os
import shutil

# Avant tout import du projet : un .env en mode "reel" ne doit jamais
# provoquer de vrais appels aux modèles pendant les tests.
os.environ["MODE_LLM"] = "enregistre"
# Les mots de passe du propriétaire ne servent jamais aux tests.
os.environ["MOT_DE_PASSE_CONSEILLER"] = os.environ["MOT_DE_PASSE_RESPONSABLE"] = ""

from contextlib import closing
from datetime import date, datetime, timedelta

import pytest

from core import comptes, config, llm
from core.db import connecter, initialiser
from core.gateway import Passerelle
from core.schemas import Agent, Compte, DemandePaiement, ModePaiement, Role, StatutPaiement
from data.seed import generer

MAINTENANT = datetime(2027, 1, 15, 10, 0)
FIN = date(2027, 1, 14)  # dernier jour des données de test
QWEN = "qwen/qwen3.8-27b"  # modèle principal de Sales

CONSEILLER, RESPONSABLE = (
    Compte(id=role, identifiant=role, role=role, client_id=None)
    for role in (Role.CONSEILLER, Role.RESPONSABLE)
)


def client(orch, nom: str = "Client 1") -> Compte:
    """Un nouveau client, comme un clic sur la page Connexion."""
    return orch.essayer(nom)


def compter(conn, table: str, **filtres) -> int:
    """Nombre de lignes d'une table, avec des filtres d'égalité."""
    condition = " AND ".join(f"{colonne} = ?" for colonne in filtres) or "1"
    sql = f"SELECT COUNT(*) FROM {table} WHERE {condition}"
    return conn.execute(sql, tuple(filtres.values())).fetchone()[0]


@pytest.fixture
def chemin_db(tmp_path):
    """Fichier d'une base temporaire déjà initialisée."""
    chemin = tmp_path / "test.db"
    with closing(connecter(chemin)) as c:
        initialiser(c)
    return chemin


@pytest.fixture
def conn(chemin_db):
    """Connexion en écriture à la base temporaire."""
    with closing(connecter(chemin_db)) as c:
        yield c


class Horloge:
    """Horloge des tests : elle n'avance que si on le demande."""

    def __init__(self):
        self.maintenant = MAINTENANT

    def __call__(self) -> datetime:
        return self.maintenant

    def avancer(self, minutes: int) -> None:
        self.maintenant += timedelta(minutes=minutes)


@pytest.fixture
def horloge():
    return Horloge()


@pytest.fixture
def p(conn, horloge):
    """Passerelle vers la base temporaire."""
    return Passerelle(conn, horloge)


@pytest.fixture
def ouvrir(p):
    """Ouvre une conversation et renvoie (session_id, client_id)."""

    def _ouvrir(nom="Client 1"):
        acces = p.pour(Agent.ORCHESTRATEUR)
        client_id = acces.executer("creer_client", nom=nom, source="demo")
        return acces.executer("creer_conversation", client_id=client_id), client_id

    return _ouvrir


@pytest.fixture
def demander(p, ouvrir):
    """Crée une demande de paiement, comme le fera Sales."""

    def _demander(
        id="d1",
        formation="AGT-301",
        montant=900_000,
        mode=ModePaiement.TROIS_FOIS,
        conversation=None,
    ):
        session_id, client_id = conversation or ouvrir()
        demande = DemandePaiement(
            id=id,
            client_id=client_id,
            formation_id=formation,
            mode_paiement=mode,
            montant_annonce=montant,
        )
        p.pour(Agent.SALES).executer(
            "demander_paiement",
            session_id=session_id,
            demande=demande,
            resultat_simule=StatutPaiement.REUSSI,
        )
        return demande

    return _demander


@pytest.fixture(autouse=True)
def mots_de_passe_rapides(monkeypatch):
    """Le vrai calcul est lent exprès : les tests en font des centaines."""
    monkeypatch.setitem(comptes.COUT, "n", 2)


@pytest.fixture(autouse=True)
def sans_cles(request, monkeypatch):
    """Aucun test ne peut utiliser le quota du propriétaire, sauf ceux marqués `reel`."""
    llm._en_panne.clear()
    if "reel" not in request.keywords:
        monkeypatch.setattr(config, "GEMINI_API_KEY", "")
        monkeypatch.setattr(config, "GROQ_API_KEY", "")


class FauxModeles:
    """Remplace Gemini et Groq : renvoie un texte, ou lève une erreur.

    `reponses` se remplit par fournisseur, ou par modèle quand deux agents ont le même.
    """

    def __init__(self):
        self.appels = []
        self.reponses = {}

    def adaptateur(self, fournisseur):
        def appeler(modele, systeme, messages, schema):
            self.appels.append((fournisseur, modele, systeme, messages, schema))
            reponse = self.reponses.get(modele) or self.reponses[fournisseur]
            if isinstance(reponse, Exception):
                raise reponse
            return reponse

        return appeler


@pytest.fixture
def modeles(monkeypatch):
    """Mode réel, où Gemini et Groq sont remplacés par de faux modèles."""
    faux = FauxModeles()
    monkeypatch.setattr(config, "MODE_LLM", "reel")
    for fournisseur in ("gemini", "groq"):
        monkeypatch.setitem(llm.ADAPTATEURS, fournisseur, faux.adaptateur(fournisseur))
    return faux


@pytest.fixture
def enregistrer(tmp_path, monkeypatch):
    """Écrit une réponse préparée dans un dossier temporaire."""
    monkeypatch.setattr(config, "DOSSIER_REPONSES", tmp_path)

    def _enregistrer(cle, contenu, agent="strategy"):
        (tmp_path / agent).mkdir(exist_ok=True)
        (tmp_path / agent / f"{cle}.json").write_text(contenu, encoding="utf-8")

    return _enregistrer


@pytest.fixture(scope="session")
def chemin_seed(tmp_path_factory):
    """Base remplie une seule fois pour tous les tests : la génération est lente."""
    chemin = tmp_path_factory.mktemp("seed") / "seed.db"
    with closing(connecter(chemin)) as c:
        initialiser(c)
        generer(c, graine=42, fin=FIN)
    return chemin


@pytest.fixture
def conn_seed(tmp_path, chemin_seed):
    """Copie des données de test, que chaque test peut modifier sans gêner les autres."""
    copie = shutil.copy(chemin_seed, tmp_path / "copie.db")
    with closing(connecter(copie)) as c:
        yield c
