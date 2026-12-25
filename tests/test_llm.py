"""Accès aux LLM, avec de faux modèles : aucun test n'utilise le réseau."""

import os
import subprocess
import sys

import pytest

from core import config, llm
from core.llm import ErreurLLM, charger_prompt, generer
from core.schemas import Agent, Modele

MESSAGES = [{"role": "user", "content": "C'est trop cher, témoin-client."}]


class Reponse(Modele):
    texte: str


class FauxModeles:
    """Remplace Gemini et Groq : renvoie un texte, ou lève une erreur."""

    def __init__(self):
        self.appels = []
        self.reponses = {}

    def adaptateur(self, fournisseur):
        def appeler(modele, systeme, messages, schema):
            self.appels.append((fournisseur, modele, systeme, messages, schema))
            reponse = self.reponses[fournisseur]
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

    def _enregistrer(cle, contenu, agent="sales"):
        (tmp_path / agent).mkdir(exist_ok=True)
        (tmp_path / agent / f"{cle}.json").write_text(contenu, encoding="utf-8")

    return _enregistrer


def demander(*cles, agent=Agent.SALES):
    return generer(agent, "Tu es Sales.", MESSAGES, Reponse, list(cles))


# --- Mode enregistré ---


def test_mode_enregistre_sans_reseau(modeles, enregistrer, monkeypatch):
    monkeypatch.setattr(config, "MODE_LLM", "enregistre")
    enregistrer("client1_1", '{"texte": "Bonjour, à bientôt."}')
    reponse = demander("client1_1")
    assert modeles.appels == []
    assert reponse.objet == Reponse(texte="Bonjour, à bientôt.")
    assert (reponse.source, reponse.modele) == ("enregistre", "client1_1")


def test_premiere_cle_trouvee_gagne(enregistrer):
    enregistrer("defaut_OFFRE", '{"texte": "défaut"}')
    assert demander("client1_2", "defaut_OFFRE").objet.texte == "défaut"
    enregistrer("client1_2", '{"texte": "exacte"}')
    assert demander("client1_2", "defaut_OFFRE").objet.texte == "exacte"


def test_reponses_rangees_par_agent(enregistrer):
    enregistrer("defaut", '{"texte": "analyse"}', agent="customer_intelligence")
    assert demander("defaut", agent=Agent.INTELLIGENCE).objet.texte == "analyse"
    with pytest.raises(ErreurLLM):
        demander("defaut", agent=Agent.SALES)


def test_enregistrement_invalide_cite_le_fichier(enregistrer):
    enregistrer("client1_1", '{"texte": 1}')
    with pytest.raises(ErreurLLM, match="invalide : sales/client1_1.json"):
        demander("client1_1")


# --- Mode réel ---


def test_principal_utilise_en_premier(modeles):
    modeles.reponses = {"gemini": '{"texte": "ok"}'}
    reponse = demander()
    assert (reponse.source, reponse.modele) == ("principal", "gemini-3.8-flash")
    schema = Reponse.model_json_schema()
    assert modeles.appels == [("gemini", "gemini-3.8-flash", "Tu es Sales.", MESSAGES, schema)]


def test_secours_si_principal_echoue(modeles):
    modeles.reponses = {"gemini": ErreurLLM("quota dépassé"), "groq": '{"texte": "ok"}'}
    reponse = demander()
    assert (reponse.source, reponse.modele) == ("secours", "qwen/qwen3.8-27b")
    assert [appel[0] for appel in modeles.appels] == ["gemini", "groq"]


@pytest.mark.parametrize(
    "invalide",
    ["", "Bonjour !", '{"texte": 1}', "{}", '{"texte": "ok", "remise": 90}'],
)
def test_json_invalide_passe_au_secours(modeles, invalide):
    modeles.reponses = {"gemini": invalide, "groq": '{"texte": "ok"}'}
    assert demander().source == "secours"


def test_tout_echoue_utilise_l_enregistrement(modeles, enregistrer):
    modeles.reponses = {"gemini": ErreurLLM("délai dépassé"), "groq": "pas du JSON"}
    enregistrer("client1_1", '{"texte": "préparée"}')
    reponse = demander("client1_1")
    assert (reponse.objet.texte, reponse.source) == ("préparée", "enregistre")
    assert len(modeles.appels) == 2


def test_aucune_reponse_leve_erreur(modeles, enregistrer):
    modeles.reponses = {"gemini": ErreurLLM("réseau"), "groq": ErreurLLM("réseau")}
    with pytest.raises(ErreurLLM):
        demander("absente")


def test_un_echec_laisse_une_trace_sans_le_texte_recu(modeles, caplog):
    """La trace dit pourquoi le modèle a échoué, sans recopier la conversation."""
    modeles.reponses = {"gemini": '{"texte": 1, "x": "témoin-client"}', "groq": '{"texte": "ok"}'}
    demander()
    assert "gemini-3.8-flash" in caplog.text
    assert "témoin-client" not in caplog.text


def test_modeles_pas_encore_branches(enregistrer, monkeypatch):
    monkeypatch.setattr(config, "MODE_LLM", "reel")
    enregistrer("defaut_OFFRE", '{"texte": "préparée"}')
    assert demander("defaut_OFFRE").source == "enregistre"


@pytest.mark.parametrize("mode", ["enregistre", "reel"])
def test_payment_n_a_pas_acces_aux_llm(modeles, enregistrer, monkeypatch, mode):
    monkeypatch.setattr(config, "MODE_LLM", mode)
    enregistrer("defaut", '{"texte": "ok"}', agent="payment")
    with pytest.raises(ValueError, match="payment"):
        demander("defaut", agent=Agent.PAYMENT)
    assert modeles.appels == []


# --- Réglage du mode ---


@pytest.mark.parametrize(("mode", "accepte"), [("reel", True), ("", True), ("réel", False)])
def test_mode_inconnu_refuse_au_demarrage(mode, accepte):
    """Une faute de frappe ne doit pas passer en mode enregistré sans prévenir."""
    resultat = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", "from core import config; print(config.MODE_LLM)"],
        cwd=config.RACINE,
        env=os.environ | {"MODE_LLM": mode},
        capture_output=True,
        encoding="utf-8",
    )
    if accepte:
        assert resultat.stdout.strip() == (mode or "enregistre")
    else:
        assert "MODE_LLM" in resultat.stderr and resultat.returncode != 0


# --- Prompts ---


def test_prompt_commun_puis_prompt_de_l_agent(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DOSSIER_PROMPTS", tmp_path)
    (tmp_path / "commun.md").write_text("Règles communes à tous.\n", encoding="utf-8")
    (tmp_path / "sales.md").write_text("Tu vends des formations.\n", encoding="utf-8")
    assert charger_prompt("sales") == "Règles communes à tous.\n\nTu vends des formations."
