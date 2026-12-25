import json

import pytest
from pydantic import ValidationError

from core import config
from core.schemas import (
    AnalyseClient,
    Etape,
    Formation,
    ModePaiement,
    Recommandation,
    ReponseSales,
)


def json_sales(**changements) -> str:
    """Réponse brute telle qu'un LLM la renverrait, avec des champs modifiables."""
    reponse = {
        "texte": "Vous pouvez payer en 3 fois 300 DT.",
        "etape_suggeree": "OFFRE",
        "objection_detectee": False,
        "action": "demander_paiement",
        "formation_id": "AGT-301",
        "mode_paiement": "3_fois",
        "montant_annonce": 900,
    }
    return json.dumps(reponse | changements)


def test_catalogue_en_millimes():
    assert config.CATALOGUE["AGT-301"].prix == 900_000
    assert config.CATALOGUE["IA-101"].prix == 290_000


def test_champ_inconnu_refuse():
    with pytest.raises(ValidationError):
        Formation(code="X", titre="X", prix=1, remise=90)


@pytest.mark.parametrize("modele", [ReponseSales, AnalyseClient, Recommandation])
def test_schemas_compatibles_mode_strict(modele):
    s = modele.model_json_schema()
    assert s["additionalProperties"] is False
    assert set(s["required"]) == set(s["properties"])


def test_reponse_sales_lue_depuis_le_json_d_un_llm():
    r = ReponseSales.model_validate_json(json_sales())
    assert r.etape_suggeree is Etape.OFFRE
    assert r.mode_paiement is ModePaiement.TROIS_FOIS
    assert r.montant_annonce == 900


def test_reponse_sales_sans_offre():
    r = ReponseSales.model_validate_json(
        json_sales(action="aucune", formation_id=None, mode_paiement=None, montant_annonce=None)
    )
    assert (r.formation_id, r.mode_paiement, r.montant_annonce) == (None, None, None)


@pytest.mark.parametrize("montant", ["1e999", "NaN"])
def test_montant_infini_refuse(montant):
    """Un tel nombre ferait planter la conversion en millimes."""
    with pytest.raises(ValidationError):
        ReponseSales.model_validate_json(json_sales().replace("900", montant))


@pytest.mark.parametrize("etape", ["PAIEMENT_DEMANDE", "PAIEMENT_EN_COURS", "TERMINE"])
def test_sales_ne_peut_pas_suggerer_une_etape_de_paiement(etape):
    with pytest.raises(ValidationError):
        ReponseSales.model_validate_json(json_sales(etape_suggeree=etape))
