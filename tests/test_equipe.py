"""Noms et voix des agents."""

import json
import re

import pytest

from core import config, equipe
from core.llm import charger_prompt
from core.schemas import Agent
from test_pages import (
    ACCUEIL,
    CLIENT,
    DASHBOARD,
    DEMANDER,
    RECO,
    base,  # noqa: F401  (fixture automatique : aucune page ne touche la base de la démo)
    base_remplie,  # noqa: F401
    client1_en_attente,
    cliquer,
    composant,
    fil,
    lire,  # noqa: F401
    ouvrir,
    ouvrir_validation,
)

SIX = set(Agent) - {Agent.HUMAIN, Agent.ORCHESTRATEUR}
DECOR = config.RACINE / "core" / "decor"


def paroles(at) -> dict[str, list[str]]:
    """Ce que chaque bouton d'écoute de la page ferait dire, par nom d'agent."""
    dites = {}
    for c in at.get("bidi_component"):
        if c.proto.component_name == "voix":
            recu = json.loads(c.proto.json)
            dites.setdefault(recu["nom"], []).append(" ".join(recu["phrases"]))
    return dites


# --- Noms ---


def test_les_six_agents_ont_un_nom_different():
    assert set(equipe.EQUIPE) == SIX
    noms = [m.nom for m in equipe.EQUIPE.values()]
    assert len({nom[0] for nom in noms}) == 6, "deux noms avec la même initiale se confondent"
    assert all(m.sens.endswith(".") for m in equipe.EQUIPE.values())


def test_le_role_officiel_reste_visible():
    """Le jury cherche les six agents du cahier des charges."""
    assert equipe.AGENTS[Agent.SALES] == "Ora (Sales)"
    assert equipe.AGENTS[Agent.SECURITY] == "Aegis (Security & Fraud)"
    assert set(equipe.AGENTS) == set(Agent)


@pytest.mark.parametrize("agent", [Agent.SALES, Agent.INTELLIGENCE, Agent.STRATEGY])
def test_chaque_modele_connait_son_nom(agent):
    membre = equipe.EQUIPE[agent]
    assert f"Tu es {membre.nom}, l'agent {membre.role}" in charger_prompt(agent)


def test_ora_dit_qu_elle_est_un_assistant_ia():
    """Le client doit savoir dès le premier message qu'il parle à une machine."""
    for cle in ("client1_1", "client3_1", "defaut_DECOUVERTE"):
        texte = json.loads((config.DOSSIER_REPONSES / "sales" / f"{cle}.json").read_text("utf-8"))["texte"]
        assert "Ora" in texte and "assistant IA" in texte, cle


# --- Texte préparé pour l'oreille ---


@pytest.mark.parametrize(
    ("ecrit", "dit"),
    [
        ("Elle coûte 900 DT.", ["Elle coûte 900 dinars."]),
        ("Revenu : 12\u202f290 DT.", ["Revenu : 12290 dinars."]),
        ("Je suis un assistant IA.", ["Je suis un assistant I A."]),
        ("Bonjour ! Ça va ?\n\nOui.", ["Bonjour !", "Ça va ?", "Oui."]),
        ("Aegis et Helix.", ["Égis et Hélix."]),
        ("", []),
        ("  \n ", []),
    ],
)
def test_texte_pour_l_oreille(ecrit, dit):
    assert equipe.phrases(ecrit) == dit


def test_chaque_agent_a_sa_voix():
    voix = [equipe.paroles(agent, "Bonjour.") for agent in SIX]
    assert len({(v["rang"], v["hauteur"], v["vitesse"]) for v in voix}) == 6
    for v in voix:
        assert 0.7 <= v["hauteur"] <= 1.3 and 0.85 <= v["vitesse"] <= 1.2, "compréhensible"


# --- Boutons d'écoute ---


def test_chaque_reponse_d_ora_peut_etre_ecoutee():
    at = cliquer(cliquer(ouvrir(CLIENT), "Envoyer"), "Envoyer")
    reponses = [texte for auteur, texte in fil(at) if auteur == "assistant"]
    assert paroles(at)["Ora"] == [" ".join(equipe.phrases(texte)) for texte in reponses]
    assert len(reponses) == 2


def test_denar_lit_le_resultat_du_paiement(lire):  # noqa: F811
    at = client1_en_attente()
    assert "Denar" not in paroles(at), "rien n'est encore payé"
    cliquer(ouvrir_validation(), "Accepter")
    at.run()
    (dit,) = paroles(at)["Denar"]
    assert "réussi" in dit and dit.count("300 dinars") == 3


def test_aegis_resume_ce_qui_attend():
    (dit,) = paroles(ouvrir_validation())["Aegis"]
    assert "Aucun paiement" in dit
    client1_en_attente()
    (dit,) = paroles(ouvrir_validation())["Aegis"]
    assert "Créer des agents I A" in dit and "900 dinars en 3 fois" in dit


def test_quanta_iris_et_helix_parlent_sur_le_dashboard(base_remplie):  # noqa: F811
    at = ouvrir(DASHBOARD)
    dites = paroles(at)
    assert "60 conversations" in dites["Quanta"][0] and "12290 dinars" in dites["Quanta"][0]
    assert "simulé" in dites["Quanta"][0]
    assert "prix" in dites["Iris"][0].lower() and "22" in dites["Iris"][0]
    assert "Helix" not in dites, "aucun conseil pour l'instant"
    (conseil,) = paroles(cliquer(at, DEMANDER))["Helix"]
    assert RECO["proposition"] in conseil


def test_chaque_agent_se_presente_sur_l_accueil(base_remplie):  # noqa: F811
    recit = json.loads(composant(ouvrir(ACCUEIL), "accueil"))
    for etape in recit["etapes"]:
        if etape["agent"] == Agent.HUMAIN:
            assert "voix" not in etape
            continue
        membre = equipe.EQUIPE[Agent(etape["agent"])]
        assert (etape["nom"], etape["role"]) == (membre.nom, membre.role)
        dit = " ".join(etape["voix"]["phrases"])
        assert dit.startswith(" ".join(equipe.phrases(f"Je suis {membre.nom}. {membre.sens}")))


# --- Le script de la voix ---


def test_la_voix_reste_sur_l_appareil_et_se_demande():
    """Certaines voix de Chrome et d'Edge envoient le texte à un serveur."""
    code = (DECOR / "voix.js").read_text("utf-8")
    assert "localService" in code
    (appel,) = re.findall(r".*\.speak\(.*", code)
    assert "speak" not in (DECOR / "accueil.js").read_text("utf-8")
    assert '"click"' in code
