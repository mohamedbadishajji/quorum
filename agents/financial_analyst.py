"""Agent Financial Analyst : calcule les indicateurs en SQL, sans aucun modèle de langage.

Il lit seulement : sa connexion refuse toute écriture. Aucune requête ne demande
les paroles des clients.
"""

from collections import Counter
from collections.abc import Iterable
from datetime import date, timedelta
from enum import StrEnum

from core.gateway import Acces
from core.schemas import (
    Indicateurs,
    Interet,
    Jour,
    Objection,
    Regle,
    Sentiment,
    StatutPaiement,
    VersionScript,
)

# ?1 est la version du script de vente. Vide, elle garde toutes les conversations.
VERSION = "(?1 IS NULL OR c.version_script = ?1)"

# Une conversation peut avoir plusieurs analyses : la dernière donne l'intérêt et le sentiment.
CONVERSATIONS = f"""
SELECT date(c.debut) AS jour, a.interet, a.sentiment,
       EXISTS (SELECT 1 FROM paiements p
               WHERE p.conversation_id = c.id AND p.statut = 'reussi') AS convertie
FROM conversations c
LEFT JOIN analyses a ON a.id = (SELECT MAX(id) FROM analyses WHERE conversation_id = c.id)
WHERE {VERSION}
"""

OBJECTIONS = f"""
SELECT o.value AS cle, COUNT(DISTINCT c.id) AS nombre
FROM conversations c JOIN analyses a ON a.conversation_id = c.id, json_each(a.objections) o
WHERE {VERSION} GROUP BY o.value
"""

PAIEMENTS = f"""
SELECT p.statut AS cle, COUNT(*) AS nombre
FROM paiements p JOIN conversations c ON c.id = p.conversation_id
WHERE {VERSION} GROUP BY p.statut
"""

# Un paiement en attente a déjà des échéances prévues : seuls les paiements réussis comptent.
VENTES = f"""
SELECT jour, COUNT(*) AS ventes, SUM(encaisse) AS encaisse, SUM(engage) AS engage
FROM (SELECT MIN(e.date_prevue) AS jour, SUM(e.montant) AS engage,
             SUM(CASE e.statut WHEN 'payee' THEN e.montant ELSE 0 END) AS encaisse
      FROM echeances e JOIN paiements p ON p.demande_id = e.demande_id
      JOIN conversations c ON c.id = p.conversation_id
      WHERE p.statut = 'reussi' AND {VERSION} GROUP BY p.demande_id)
GROUP BY jour
"""

# Une alerte sans conversation n'a pas de version : elle compte seulement dans le total.
ALERTES = f"""
SELECT a.regle AS cle, COUNT(*) AS nombre
FROM alertes a JOIN evenements e ON e.id = a.evenement_id
LEFT JOIN conversations c ON c.id = e.session_id
WHERE {VERSION} GROUP BY a.regle
"""

# LEFT JOIN : une version toute neuve apparaît avec 0 conversation.
VERSIONS = """
SELECT s.version, s.statut = 'actif' AS active, COUNT(DISTINCT c.id) AS conversations,
       COUNT(DISTINCT p.conversation_id) AS ventes
FROM scripts_vente s LEFT JOIN conversations c ON c.version_script = s.version
LEFT JOIN paiements p ON p.conversation_id = c.id AND p.statut = 'reussi'
WHERE (?1 IS NULL OR s.version = ?1) GROUP BY s.version ORDER BY s.version
"""


def calculer(acces: Acces, version_script: int | None = None) -> Indicateurs:
    """Calcule tous les indicateurs, ou ceux d'une seule version du script de vente.

    Chaque appel ajoute ses lectures au journal : ne pas l'appeler à chaque
    rafraîchissement d'une page.
    """

    def lire(requete: str) -> list[dict]:
        requete = " ".join(requete.split())  # une seule ligne, lisible dans le journal
        return acces.executer("lire_donnees", requete=requete, parametres=(version_script,))

    def repartir(categories: type[StrEnum], requete: str) -> dict:
        return _completer(categories, {ligne["cle"]: ligne["nombre"] for ligne in lire(requete)})

    conversations = lire(CONVERSATIONS)
    ventes = {date.fromisoformat(v.pop("jour")): v for v in lire(VENTES)}
    total = len(conversations)
    return Indicateurs(
        interactions=total,
        interesses=sum(c["interet"] in (Interet.FORT, Interet.MOYEN) for c in conversations),
        taux_conversion=_part(sum(c["convertie"] for c in conversations), total),
        objections=repartir(Objection, OBJECTIONS),
        paiements=repartir(StatutPaiement, PAIEMENTS),
        revenu_encaisse=sum(v["encaisse"] for v in ventes.values()),
        revenu_engage=sum(v["engage"] for v in ventes.values()),
        satisfaction=_completer(Sentiment, Counter(c["sentiment"] for c in conversations)),
        alertes=repartir(Regle, ALERTES),
        par_version=[
            VersionScript(**v, taux_conversion=_part(v["ventes"], v["conversations"]))
            for v in lire(VERSIONS)
        ],
        par_jour=_par_jour(Counter(date.fromisoformat(c["jour"]) for c in conversations), ventes),
    )


def _part(nombre: int, total: int) -> float | None:
    return nombre / total if total else None


def _completer(categories: Iterable[StrEnum], nombres: dict) -> dict:
    """Garde l'ordre des catégories et met 0 quand il n'y a rien."""
    return {categorie: nombres.get(categorie, 0) for categorie in categories}


def _par_jour(conversations: Counter, ventes: dict[date, dict]) -> list[Jour]:
    jours = conversations.keys() | ventes.keys()
    if not jours:
        return []
    debut = min(jours)
    vide = {"ventes": 0, "encaisse": 0, "engage": 0}
    return [
        Jour(jour=jour, conversations=conversations[jour], **ventes.get(jour, vide))
        for jour in (debut + timedelta(days=n) for n in range((max(jours) - debut).days + 1))
    ]
