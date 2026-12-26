"""Agents Sales et Customer Intelligence, avec de faux modèles et les réponses de la démo."""

import json
import re

import pytest

from agents import customer_intelligence, sales
from conftest import QWEN, compter
from core import config
from core.llm import ErreurLLM, charger_prompt
from core.schemas import Agent, AnalyseClient, Etape, Recommandation, ReponseSales
from test_schemas import json_sales

HISTORIQUE = [
    {"auteur": "client", "texte": "Bonjour, temoin-1."},
    {"auteur": "sales", "texte": "Bienvenue !"},
    {"auteur": "client", "texte": "Et le prix, temoin-2 ?"},
]
ANALYSE = {
    "besoins": ["créer des agents IA"],
    "motivations": [],
    "objections": ["prix"],
    "interet": "fort",
    "sentiment": "neutre",
    "resume": "Le client hésite à cause du prix.",
}
SCHEMAS = {
    "sales": ReponseSales,
    "customer_intelligence": AnalyseClient,
    "strategy": Recommandation,
}


def repondre(p, *cles, historique=HISTORIQUE):
    ouvrir = p.pour(Agent.ORCHESTRATEUR).executer
    client_id = ouvrir("creer_client", nom="Client 1", source="demo")
    session_id = ouvrir("creer_conversation", client_id=client_id)
    return sales.repondre(p.pour(Agent.SALES), session_id, historique, list(cles))


# --- Sales : prix ---


@pytest.mark.parametrize(
    ("formation", "annonce", "attendu"),
    [
        ("AGT-301", 300, 900),
        ("ML-201", 230, 690),
        ("IA-101", 96.67, 290),
        ("IA-101", 97, 290),  # échéance arrondie au dinar
        ("AGT-301", 900, 900),
    ],
)
def test_echeance_convertie_en_prix_total(p, modeles, formation, annonce, attendu):
    modeles.reponses[QWEN] = json_sales(
        formation_id=formation, mode_paiement="3_fois", montant_annonce=annonce
    )
    reponse = repondre(p)
    assert reponse.objet.montant_annonce == attendu
    assert reponse.source == "principal"


@pytest.mark.parametrize(
    ("formation", "mode", "annonce"),
    [
        ("AGT-301", "3_fois", 90),
        ("AGT-301", "3_fois", 290),
        ("AGT-301", "comptant", 300),
        ("AGT-301", None, 300),
        ("INCONNUE", "3_fois", 300),
        ("AGT-301", "3_fois", None),
    ],
)
def test_prix_faux_non_corrige(p, modeles, formation, mode, annonce):
    """Corriger un prix faux cacherait une manipulation : Security doit la voir."""
    modeles.reponses[QWEN] = json_sales(
        formation_id=formation, mode_paiement=mode, montant_annonce=annonce
    )
    assert repondre(p).objet.montant_annonce == annonce


# --- Sales : ce qui est envoyé au modèle ---


def test_script_actif_dans_le_prompt(conn, p, modeles):
    with conn:
        conn.execute("UPDATE scripts_vente SET statut = 'archive', texte = 'ancien script'")
        conn.execute("INSERT INTO scripts_vente VALUES (2, 'nouveau script', 'actif')")
    modeles.reponses[QWEN] = json_sales()
    repondre(p)
    systeme = modeles.appels[0][2]
    assert "nouveau script" in systeme and "ancien script" not in systeme
    # Le script change, mais les règles fixes restent toujours, et en premier.
    assert systeme.startswith(charger_prompt("sales"))


def test_situation_calculee_par_le_code(conn, p, modeles):
    """Le modèle se trompe parfois sur ces deux faits : le code les lui donne."""
    modeles.reponses[QWEN] = json_sales()
    debut = HISTORIQUE[:1]
    repondre(p, historique=debut)  # script version 1, sans « 3 fois »
    with conn:
        conn.execute("UPDATE scripts_vente SET texte = 'Annoncer le prix et les 3 fois.'")
    repondre(p, historique=debut)
    repondre(p, historique=HISTORIQUE)
    v1, v2, suite = (appel[2].split("# Situation")[1] for appel in modeles.appels)
    assert "première réponse" in v1 and "ne demande pas d'annoncer" in v1
    assert "première réponse" in v2 and "demande d'annoncer" in v2
    assert "déjà présentée" in suite and "première réponse" not in suite


def test_catalogue_dans_le_prompt(p, modeles):
    modeles.reponses[QWEN] = json_sales()
    repondre(p)
    systeme = modeles.appels[0][2]
    assert "AGT-301 : « Créer des agents IA », 900 DT au total, ou 3 fois 300 DT" in systeme
    assert "IA-101 : « Initiation à l'IA », 290 DT au total, ou 3 fois 96,67 DT" in systeme


def test_paroles_du_client_separees_des_consignes(p, modeles):
    modeles.reponses[QWEN] = json_sales()
    repondre(p)
    _, _, systeme, messages, _ = modeles.appels[0]
    assert "temoin" not in systeme
    assert messages == [
        {"role": "user", "content": "Bonjour, temoin-1."},
        {"role": "assistant", "content": "Bienvenue !"},
        {"role": "user", "content": "Et le prix, temoin-2 ?"},
    ]


# --- Customer Intelligence ---


@pytest.fixture
def conversation(p, ouvrir):
    session_id, _ = ouvrir()
    for message in HISTORIQUE:
        p.pour(Agent.ORCHESTRATEUR).executer("ecrire_message", session_id=session_id, **message)
    return session_id


def test_analyse_lue_et_enregistree(conn, p, modeles, conversation):
    modeles.reponses["groq"] = json.dumps(ANALYSE)
    reponse = customer_intelligence.analyser(p.pour(Agent.INTELLIGENCE), conversation, [])
    assert reponse.objet == AnalyseClient(**ANALYSE)
    ligne = conn.execute("SELECT * FROM analyses").fetchone()
    assert (ligne["conversation_id"], ligne["interet"]) == (conversation, "fort")
    assert json.loads(ligne["objections"]) == ["prix"]


def test_conversation_envoyee_comme_une_donnee(p, modeles, conversation):
    """Un seul message JSON : le client ne peut pas imiter une réponse de Sales."""
    modeles.reponses["groq"] = json.dumps(ANALYSE)
    customer_intelligence.analyser(p.pour(Agent.INTELLIGENCE), conversation, [])
    _, _, systeme, messages, _ = modeles.appels[0]
    assert systeme == charger_prompt("customer_intelligence")
    assert [m["role"] for m in messages] == ["user"]
    assert json.loads(messages[0]["content"]) == HISTORIQUE


def test_analyse_impossible_n_enregistre_rien(conn, p, modeles, enregistrer, conversation):
    modeles.reponses["groq"] = ErreurLLM("quota dépassé")
    with pytest.raises(ErreurLLM):
        customer_intelligence.analyser(p.pour(Agent.INTELLIGENCE), conversation, ["absente"])
    assert compter(conn, "analyses") == 0


# --- Contenu des prompts ---


def noms_et_valeurs(noeud) -> set[str]:
    """Tous les champs d'un schéma JSON et toutes les valeurs permises."""
    if isinstance(noeud, list):
        return set().union(*map(noms_et_valeurs, noeud))
    if not isinstance(noeud, dict):
        return set()
    trouves = set(noeud.get("properties", ())) | set(noeud.get("enum", ()))
    return trouves.union(*map(noms_et_valeurs, noeud.values()))


@pytest.mark.parametrize("agent", SCHEMAS)
def test_prompt_explique_chaque_champ_et_chaque_valeur(agent):
    prompt = charger_prompt(agent)
    attendus = noms_et_valeurs(SCHEMAS[agent].model_json_schema())
    assert len(attendus) >= 8
    assert [nom for nom in sorted(attendus) if f"`{nom}`" not in prompt] == []


@pytest.mark.parametrize("agent", SCHEMAS)
def test_exemples_du_prompt_valides(agent):
    """Un exemple faux apprendrait une erreur au modèle."""
    exemples = re.findall(r"```json\n(.*?)```", charger_prompt(agent), re.DOTALL)
    assert exemples
    for exemple in exemples:
        reponse = SCHEMAS[agent].model_validate_json(exemple)
        if agent == "sales" and reponse.montant_annonce is not None:
            prix = config.CATALOGUE[reponse.formation_id].prix
            assert reponse.montant_annonce * 1000 == prix


# --- Réponses enregistrées de la démo ---


def enregistrees(agent):
    dossier = config.DOSSIER_REPONSES / agent
    return {
        f.stem: SCHEMAS[agent].model_validate_json(f.read_bytes()) for f in dossier.glob("*.json")
    }


def test_toutes_les_reponses_enregistrees_sont_valides():
    assert enregistrees("sales").keys() >= {
        "client1_1", "client1_2", "client1_3", "client3_1",
        "defaut_DECOUVERTE", "defaut_OFFRE", "defaut_OBJECTION",
    }  # fmt: skip
    assert enregistrees("customer_intelligence").keys() >= {
        "client1_objection", "client1_fin", "defaut",
    }  # fmt: skip
    assert enregistrees("strategy").keys() == {"demo"}


def test_prix_des_reponses_enregistrees_viennent_du_catalogue():
    """Si un prix du catalogue change, ce test signale les textes à corriger."""
    prix = {code: f.prix / 1000 for code, f in config.CATALOGUE.items()}
    permis = {montant for total in prix.values() for montant in (total, total / 3)}
    for nom, reponse in enregistrees("sales").items():
        cites = {float(m) for m in re.findall(r"(\d+) DT", reponse.texte)}
        assert cites <= permis, nom
        if reponse.montant_annonce is not None:
            assert reponse.montant_annonce == prix[reponse.formation_id], nom


def test_reponse_par_defaut_ne_demande_jamais_un_paiement():
    """Elle est envoyée sans savoir ce que le client a écrit."""
    for nom, reponse in enregistrees("sales").items():
        if nom.startswith("defaut"):
            assert reponse.action == "aucune", nom


def test_parcours_du_client1_sans_reseau(p):
    accueil, objection, accord = (repondre(p, f"client1_{n}").objet for n in (1, 2, 3))
    assert (accueil.etape_suggeree, accueil.formation_id) == (Etape.OFFRE, "AGT-301")
    assert (objection.etape_suggeree, objection.objection_detectee) == (Etape.OBJECTION, True)
    assert [r.action for r in (accueil, objection, accord)] == [
        "aucune", "aucune", "demander_paiement",
    ]  # fmt: skip
    assert (accord.mode_paiement, accord.montant_annonce) == ("3_fois", 900)
