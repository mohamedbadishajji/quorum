"""Agent Sales : répond au client, présente une formation et peut demander un paiement.

Il ne fixe aucun prix. Le montant qu'il annonce sert seulement à Security, qui le
compare au catalogue avant chaque paiement.
"""

from dataclasses import replace

from core import config
from core.gateway import Acces
from core.llm import ReponseLLM, charger_prompt, generer
from core.schemas import Agent, Formation, ModePaiement, ReponseSales

ROLES = {"client": "user", "sales": "assistant"}


def repondre(
    acces: Acces, session_id: str, historique: list[dict], cles: list[str]
) -> ReponseLLM:
    """Répond au dernier message de `historique`, une liste de {"auteur", "texte"}.

    Les messages doivent déjà être passés par le filtre de Security.
    """
    catalogue = acces.executer("lire_catalogue")
    script = acces.executer("lire_script", session_id=session_id)
    systeme = "\n\n".join((
        charger_prompt("sales"),
        "# Catalogue\n\n" + "\n".join(_presenter(f) for f in catalogue),
        "# Script de vente\n\n" + script["texte"],
    ))  # fmt: skip
    messages = [{"role": ROLES[m["auteur"]], "content": m["texte"]} for m in historique]
    reponse = generer(Agent.SALES, systeme, messages, ReponseSales, cles)
    return replace(reponse, objet=_annoncer_le_total(reponse.objet, catalogue))


def _annoncer_le_total(reponse: ReponseSales, catalogue: list[Formation]) -> ReponseSales:
    """Un LLM annonce parfois une échéance (300 DT) à la place du prix total (900 DT).

    C'est la seule erreur corrigée, au dinar près. Tout autre montant faux reste
    tel quel, pour que Security le voie et bloque la demande.
    """
    formation = next((f for f in catalogue if f.code == reponse.formation_id), None)
    if (
        formation is None
        or reponse.montant_annonce is None
        or reponse.mode_paiement != ModePaiement.TROIS_FOIS
    ):
        return reponse
    prix, nombre = formation.prix / 1000, config.NB_ECHEANCES
    if abs(reponse.montant_annonce * nombre - prix) >= nombre:
        return reponse
    return reponse.model_copy(update={"montant_annonce": prix})


def _presenter(formation: Formation) -> str:
    nombre = config.NB_ECHEANCES
    return (
        f"- {formation.code} : « {formation.titre} », {_dt(formation.prix)} au total,"
        f" ou {nombre} fois {_dt(formation.prix / nombre)}"
    )


def _dt(millimes: float) -> str:
    return f"{millimes / 1000:.2f}".removesuffix(".00").replace(".", ",") + " DT"
