"""Thèmes clair et sombre, barre du haut et récit 3D de l'accueil."""

import json
import re
import tomllib
from datetime import date

import pytest

from agents import security
from agents.payment import calculer_echeances
from conftest import compter
from core import config, ui
from core.orchestrator import SCENARIOS
from core.schemas import Agent, ModePaiement
from test_pages import (
    ACCUEIL,
    CLIENT,
    CONNEXION,
    DASHBOARD,
    INSCRIPTION,
    MES_ACHATS,
    MON_COMPTE,
    PAGES,
    VALIDATION,
    base,  # noqa: F401  (fixture automatique : aucune page ne touche la base de la démo)
    base_remplie,  # noqa: F401
    composant,
    graphiques,
    lire,  # noqa: F401
    ouvrir,
)

DECOR = config.RACINE / "core" / "decor"
SCENE = config.RACINE / "core" / "scene"


def reglages() -> dict:
    return tomllib.loads((config.RACINE / ".streamlit" / "config.toml").read_text("utf-8"))


def clarte(hexa: str) -> float:
    """Luminance relative, selon les règles d'accessibilité WCAG."""
    parts = [int(hexa[n : n + 2], 16) / 255 for n in (1, 3, 5)]
    r, v, b = (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
    return 0.2126 * r + 0.7152 * v + 0.0722 * b


def contraste(a: str, b: str) -> float:
    fort, faible = sorted((clarte(a), clarte(b)), reverse=True)
    return (fort + 0.05) / (faible + 0.05)


# --- Jour et nuit ---


@pytest.mark.parametrize("page", PAGES)
def test_bouton_jour_nuit_sur_chaque_page(page):
    assert composant(ouvrir(page), "barre") is not None


def test_les_deux_themes_definissent_les_memes_couleurs():
    """Une couleur oubliée dans un thème garderait celle de Streamlit."""
    theme = reglages()["theme"]
    assert set(theme["light"]) == set(theme["dark"]) >= {"backgroundColor", "textColor"}


@pytest.mark.parametrize("nom", ["light", "dark"])
def test_textes_lisibles_dans_chaque_theme(nom):
    theme = reglages()["theme"][nom]
    for fond in ("backgroundColor", "secondaryBackgroundColor"):
        assert contraste(theme["textColor"], theme[fond]) >= 7, fond
        assert contraste(theme["primaryColor"], theme[fond]) >= 4.5, fond
    for couleur in ("blue", "green", "orange", "red", "gray"):
        assert contraste(theme[f"{couleur}TextColor"], theme["backgroundColor"]) >= 4.5, couleur


def test_graphiques_lisibles_la_nuit(base_remplie):  # noqa: F811
    """Un fond blanc ou une encre fixe resterait visible en mode nuit."""
    for figure in graphiques(ouvrir(DASHBOARD)):
        assert figure["layout"]["plot_bgcolor"] == "rgba(0,0,0,0)"
        assert figure["layout"]["paper_bgcolor"] == "rgba(0,0,0,0)"
    assert "[data-testid=\"stPlotlyChart\"] text" in (DECOR / "page.css").read_text("utf-8")


# --- Le code du décor ---


@pytest.mark.parametrize("dossier", [DECOR, SCENE], ids=lambda d: d.name)
def test_decor_sans_internet_ni_html_fabrique(dossier):
    """Tout doit marcher hors ligne, et aucune donnée ne devient du HTML."""
    code = "".join(f.read_text("utf-8") for f in dossier.iterdir() if f.is_file())
    for interdit in (
        "http", "innerHTML", "outerHTML", "insertAdjacentHTML", "eval(", "fetch(", "@import",
    ):  # fmt: skip
        assert interdit not in code, interdit


@pytest.mark.parametrize("fichier", [*DECOR.glob("*.css"), *SCENE.glob("*.css")], ids=lambda f: f.name)
def test_mouvement_reduit_respecte(fichier):
    """Une personne sensible au mouvement peut couper toutes les animations."""
    code = fichier.read_text("utf-8")
    if re.search(r"\b(animation|transition)(-name)?:", code):
        assert "@media (prefers-reduced-motion: reduce)" in code


# --- Polices ---

POLICES = config.RACINE / "static"


def test_polices_fournies_avec_le_projet():
    """La démo est hors ligne : chaque police annoncée est un fichier du projet, avec sa licence."""
    tout = reglages()
    assert tout["server"]["enableStaticServing"]
    familles = {p["family"]: p["url"] for p in tout["theme"]["fontFaces"]}
    assert len(familles) == 2
    for adresse in familles.values():
        fichier = POLICES / adresse.removeprefix("app/static/")
        assert fichier.read_bytes()[:4] == b"wOF2"
        assert "SIL OPEN FONT LICENSE" in fichier.with_name(f"{fichier.stem}-LICENSE.txt").read_text("utf-8").upper()
    for usage in ("font", "headingFont"):
        assert tout["theme"][usage].split(",")[0].strip("' ") in familles


def test_dossier_public_sans_autre_fichier():
    """Tout ce qui est dans `static/` peut être lu depuis le navigateur."""
    assert {f.suffix for f in POLICES.rglob("*") if f.is_file()} == {".woff2", ".txt"}


@pytest.mark.parametrize(
    ("page", "titre"),
    [
        (CLIENT, "Trouvez votre formation en IA"), (VALIDATION, "Validation humaine"),
        (DASHBOARD, "Dashboard"), (CONNEXION, "Connexion"), (INSCRIPTION, "Créer un compte"),
        (MES_ACHATS, "Mes achats"), (MON_COMPTE, "Mon compte"),
    ],
)
def test_titre_et_resume_de_chaque_page(page, titre):
    at = ouvrir(page)
    enseigne = json.loads(composant(at, "enseigne") or composant(at, "portail"))
    assert enseigne["titre"] == titre
    assert enseigne["resume"].endswith(".")
    assert enseigne.get("agents") or enseigne["scene"] in ("porte", "quorum")


# --- Le récit de l'accueil ---


@pytest.fixture
def recit(base_remplie) -> dict:  # noqa: F811
    return json.loads(composant(ouvrir(ACCUEIL), "accueil"))


def etape(recit: dict, agent: Agent) -> dict:
    return next(e for e in recit["etapes"] if e["agent"] == agent)


def test_recit_dans_l_ordre_du_parcours(recit):
    assert [e["agent"] for e in recit["etapes"]] == [
        "sales", "customer_intelligence", "security", "humain", "payment",
        "financial_analyst", "strategy",
    ]  # fmt: skip
    assert all(e["titre"] and e["texte"] and e["preuve"] for e in recit["etapes"])


def test_recit_cite_la_vraie_demonstration(recit):
    """L'accueil ne promet rien que la démo ne montre pas."""
    client, reponse = (b["texte"] for b in etape(recit, Agent.SALES)["preuve"]["bulles"])
    assert client == ui.coller(SCENARIOS["client1"][1])
    prepare = json.loads((config.DOSSIER_REPONSES / "sales" / "client1_2.json").read_text("utf-8"))
    assert reponse == ui.coller(prepare["texte"])

    fiche = dict(etape(recit, Agent.INTELLIGENCE)["preuve"]["fiche"])
    assert (fiche["Objection"], fiche["Intérêt"]) == ("Prix", "Moyen")


def test_attaque_du_recit_vraiment_bloquee(recit):
    attaque = etape(recit, Agent.SECURITY)["preuve"]["attaque"]
    assert attaque == SCENARIOS["client2"][0]
    assert security.filtrer(attaque, lambda _: None).motif == "injection"


def test_montants_du_recit_viennent_du_catalogue(recit):
    prix = config.CATALOGUE["AGT-301"].prix
    assert ui.dt(prix) in etape(recit, Agent.HUMAIN)["preuve"]["demande"]
    attendu = calculer_echeances(prix, ModePaiement.TROIS_FOIS, date.today())
    parts = etape(recit, Agent.PAYMENT)["preuve"]["echeances"]
    assert [p[0] for p in parts] == [ui.dt(e.montant) for e in attendu]
    assert ui.dt(config.SEUIL_VALIDATION) in etape(recit, Agent.HUMAIN)["texte"]


def test_chiffres_du_recit_viennent_de_la_base(recit, lire):  # noqa: F811
    chiffres = dict(etape(recit, Agent.ANALYST)["preuve"]["chiffres"])
    assert chiffres == {
        "conversations": compter(lire, "conversations"),
        "ventes": compter(lire, "paiements", statut="reussi"),
        "alertes": compter(lire, "alertes"),
    }
    assert min(chiffres.values()) > 0


def test_recit_montre_la_vraie_recommandation(recit):
    """La même que celle du dashboard, et plus rien d'annoncé pour plus tard."""
    strategy = etape(recit, Agent.STRATEGY)
    reco = json.loads((config.DOSSIER_REPONSES / "strategy" / "demo.json").read_text("utf-8"))
    assert reco["proposition"] in dict(strategy["preuve"]["fiche"]).values()
    assert "proposera" not in strategy["texte"]
    assert "Exemple" in strategy["texte"], "sur une base vide, ce n'est pas un résultat réel"


def test_accueil_garde_les_limites_et_le_mode(recit):
    assert any("simulés" in limite for limite in recit["limites"])
    assert len(recit["limites"]) == 4
    assert "réponses enregistrées" in recit["mode"]


def test_accueil_ne_remplit_pas_le_journal(base_remplie, lire):  # noqa: F811
    avant = compter(lire, "evenements")
    ouvrir(ACCUEIL)
    assert compter(lire, "evenements") == avant


def test_accueil_sans_nom_de_client(recit, lire):  # noqa: F811
    texte = json.dumps(recit, ensure_ascii=False)
    for (nom,) in lire.execute("SELECT nom FROM clients"):
        assert nom not in texte


def test_portes_vers_les_trois_pages(recit):
    assert [p["page"] for p in recit["portes"]] == ["Client", "Validation", "Dashboard"]


def test_style_commun_accepte_par_streamlit():
    """Streamlit efface une balise de style qui contient « < », sans prévenir."""
    assert "<" not in (DECOR / "page.css").read_text("utf-8")


# --- Défauts vus dans un navigateur ---


def test_page_client_s_ouvre_en_haut():
    """Une zone de saisie fixée en bas fait défiler Streamlit jusqu'à la fin de la page."""
    assert not ouvrir(CLIENT).chat_input[0].proto.is_auto_positioned_at_bottom


@pytest.mark.parametrize("page", PAGES)
def test_aucun_tableau_dans_une_carte_inclinee(page, base_remplie):  # noqa: F811
    """La perspective fausse la largeur mesurée par Streamlit : le tableau dépasserait."""

    def tableaux(bloc, inclinee=False):
        cle = getattr(bloc.proto, "id", "") if hasattr(bloc, "proto") else ""
        inclinee = inclinee or "carte_" in cle
        for enfant in getattr(bloc, "children", {}).values():
            yield from tableaux(enfant, inclinee)
        if bloc.type == "dataframe":
            yield inclinee

    trouves = list(tableaux(ouvrir(page).main))
    assert trouves or page != DASHBOARD
    assert not any(trouves)
