"""Enregistrement des réponses de la démonstration, avec de faux modèles."""

import json
from pathlib import Path

import pytest

from core import config, llm
from core.llm import ErreurLLM
from demo import enregistrer

PREPAREES = Path(config.DOSSIER_REPONSES)
GARDEES = {
    "sales/client1_1", "sales/client1_2", "sales/client1_3", "sales/client3_1",
    "customer_intelligence/client1_objection", "customer_intelligence/client1_fin",
}  # fmt: skip


@pytest.fixture
def vrais(monkeypatch, tmp_path, conn_seed):
    """Faux modèles qui jouent bien la démo. `vrais[cle] = {...}` change une réponse."""
    changements = {}

    def appeler(modele, systeme, messages, schema):
        if schema["title"] == "ReponseSales":
            script = systeme.rsplit("# Script de vente", 1)[1].split("# Situation")[0]
            cle = f"client1_{sum(m['role'] == 'user' for m in messages)}"
            cle = "sales/" + ("client3_1" if "3 fois" in script else cle)
        else:
            ecrits = [m for m in json.loads(messages[0]["content"]) if m["auteur"] == "client"]
            moment = "fin" if len(ecrits) == 3 else "objection"
            cle = f"customer_intelligence/client1_{moment}"
        reponse = json.loads((PREPAREES / f"{cle}.json").read_text("utf-8"))
        change = changements.get(cle, {})
        if isinstance(change, Exception):
            raise change
        champ = "texte" if "texte" in reponse else "resume"
        return json.dumps(reponse | {champ: f"Vrai modèle, 900 DT, {cle}."} | change)

    for fournisseur in ("gemini", "groq"):
        monkeypatch.setitem(llm.ADAPTATEURS, fournisseur, appeler)
    monkeypatch.setattr(config, "MODE_LLM", "reel")
    # Une copie : la vraie démonstration ne doit jamais changer pendant un test.
    copie = tmp_path / "reponses"
    for fichier in PREPAREES.glob("*/*.json"):
        (copie / fichier.parent.name).mkdir(parents=True, exist_ok=True)
        (copie / fichier.parent.name / fichier.name).write_bytes(fichier.read_bytes())
    monkeypatch.setattr(config, "DOSSIER_REPONSES", copie)
    monkeypatch.setattr(config, "CHEMIN_DB", tmp_path / "application.db")
    monkeypatch.setattr(enregistrer.time, "sleep", lambda secondes: None)
    monkeypatch.setattr(enregistrer, "generer", conn_seed.backup)  # données déjà prêtes
    return changements


def contenu():
    return {
        f"{f.parent.name}/{f.stem}": f.read_bytes()
        for f in Path(config.DOSSIER_REPONSES).glob("*/*.json")
    }


# Sans « 3 fois » dans le texte, la version 2 du script ne montrerait rien.
TROIS_FOIS = {"texte": "900 DT, ou en 3 fois 300 DT."}


def test_garde_les_reponses_des_modeles(vrais):
    vrais["sales/client3_1"] = TROIS_FOIS
    avant = contenu()
    enregistrer.main()
    apres = contenu()
    assert {cle for cle in apres if apres[cle] != avant[cle]} == GARDEES
    assert "Vrai modèle" in json.loads(apres["sales/client1_2"])["texte"]
    assert b"\\u" not in apres["sales/client1_2"], "accents lisibles dans git diff"


def test_ne_touche_pas_la_base_de_l_application(vrais):
    vrais["sales/client3_1"] = TROIS_FOIS
    enregistrer.main()
    assert not Path(config.CHEMIN_DB).exists()


@pytest.mark.parametrize(
    ("cle", "change"),
    [
        ("sales/client1_2", ErreurLLM("quota")),  # la réponse préparée prend le relais
        ("customer_intelligence/client1_fin", ErreurLLM("quota")),
        ("sales/client1_1", {"mode_paiement": "3_fois"}),  # la version 2 n'apporte plus rien
        ("sales/client1_1", {"formation_id": "IA-101", "montant_annonce": 290}),
        ("sales/client1_2", {"objection_detectee": False}),
        ("sales/client1_2", {"mode_paiement": None}),
        ("sales/client1_3", {"action": "aucune"}),
        ("sales/client1_3", {"montant_annonce": 90}),  # bloqué par Security
        ("sales/client3_1", {}),  # « 3 fois » absent du texte
        ("customer_intelligence/client1_objection", {"objections": ["temps"]}),
        ("customer_intelligence/client1_fin", {"interet": "faible"}),
    ],
)
def test_demo_ratee_n_ecrit_rien(vrais, cle, change):
    vrais.update({"sales/client3_1": TROIS_FOIS} | {cle: change})
    avant = contenu()
    with pytest.raises(enregistrer.DemoRatee):
        enregistrer.main()
    assert contenu() == avant
