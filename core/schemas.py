"""Messages échangés entre les agents.

Aucun champ n'a de valeur par défaut et les champs inconnus sont refusés :
c'est exigé par le mode strict de Groq, et cela évite les oublis silencieux.
Les montants sont en millimes (1 DT = 1 000), sauf `ReponseSales.montant_annonce`.
"""

from datetime import date, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, FiniteFloat


class Agent(StrEnum):
    SALES = "sales"
    INTELLIGENCE = "customer_intelligence"
    PAYMENT = "payment"
    ANALYST = "financial_analyst"
    STRATEGY = "strategy"
    SECURITY = "security"
    ORCHESTRATEUR = "orchestrateur"
    HUMAIN = "humain"


class Role(StrEnum):
    """Rôle d'un compte. Chacun a un seul pouvoir, vérifié par la passerelle."""

    CLIENT = "client"
    CONSEILLER = "conseiller"
    RESPONSABLE = "responsable"


class Etape(StrEnum):
    ACCUEIL = "ACCUEIL"
    DECOUVERTE = "DECOUVERTE"
    OFFRE = "OFFRE"
    OBJECTION = "OBJECTION"
    PAIEMENT_DEMANDE = "PAIEMENT_DEMANDE"
    ATTENTE_VALIDATION = "ATTENTE_VALIDATION"
    PAIEMENT_EN_COURS = "PAIEMENT_EN_COURS"
    TERMINE = "TERMINE"
    ABANDON = "ABANDON"


class ModePaiement(StrEnum):
    COMPTANT = "comptant"
    TROIS_FOIS = "3_fois"


class StatutPaiement(StrEnum):
    EN_VALIDATION = "en_validation"
    EN_ATTENTE = "en_attente"
    REUSSI = "reussi"
    REFUSE = "refuse"
    BLOQUE = "bloque"


class Decision(StrEnum):
    AUTORISER = "autoriser"
    VALIDER_HUMAIN = "valider_humain"
    BLOQUER = "bloquer"


class Regle(StrEnum):
    DROITS = "droits"
    MONTANT = "montant"
    TENTATIVES = "tentatives"
    VALIDATION = "validation"
    NORMAL = "normal"
    INJECTION = "injection"
    CONNEXION = "connexion"
    ERREUR = "erreur"


class Objection(StrEnum):
    PRIX = "prix"
    TEMPS = "temps"
    NIVEAU = "niveau"
    CONFIANCE = "confiance"
    UTILITE = "utilite"
    AUTRE = "autre"


class Interet(StrEnum):
    FORT = "fort"
    MOYEN = "moyen"
    FAIBLE = "faible"


class Sentiment(StrEnum):
    POSITIF = "positif"
    NEUTRE = "neutre"
    NEGATIF = "negatif"


class Modele(BaseModel):
    """Base commune : tout champ inconnu est refusé."""

    model_config = ConfigDict(extra="forbid")


class Compte(Modele):
    """Une personne connectée. Ne contient jamais le mot de passe."""

    id: str  # `conseiller` et `responsable` sont uniques : leur rôle est leur identifiant
    identifiant: str  # pseudonyme, jamais écrit dans le journal
    role: Role
    client_id: str | None  # seulement pour un client


class Formation(Modele):
    code: str
    titre: str
    prix: int


class Echeance(Modele):
    numero: int
    montant: int
    date_prevue: date
    statut: Literal["payee", "planifiee"]


class Message(Modele):
    """Enveloppe commune à tous les échanges, telle qu'elle est journalisée."""

    id: str
    horodatage: datetime
    session_id: str | None  # nul hors conversation, par exemple une recommandation
    emetteur: Agent
    destinataire: Agent
    type: str
    contenu: dict[str, Any]


class ReponseSales(Modele):
    texte: str
    # Sales ne peut pas suggérer une étape de paiement : le code en décide.
    etape_suggeree: Literal[Etape.DECOUVERTE, Etape.OFFRE, Etape.OBJECTION, Etape.ABANDON]
    objection_detectee: bool
    action: Literal["aucune", "demander_paiement"]
    formation_id: str | None
    mode_paiement: ModePaiement | None
    montant_annonce: FiniteFloat | None  # en DT


class AnalyseClient(Modele):
    besoins: list[str]
    motivations: list[str]
    objections: list[Objection]
    interet: Interet
    sentiment: Sentiment
    resume: str


class DemandePaiement(Modele):
    id: str
    client_id: str
    formation_id: str
    mode_paiement: ModePaiement
    montant_annonce: int  # sert seulement à détecter une manipulation


class DecisionSecurite(Modele):
    demande_id: str
    decision: Decision
    regle: Regle
    raison: str
    autorisation_id: str | None


class ResultatPaiement(Modele):
    demande_id: str
    statut: StatutPaiement
    montant: int
    echeances: list[Echeance]


class Recommandation(Modele):
    cible: Literal["script", "offre", "parcours"]
    constat: str
    proposition: str
    indicateur_justificatif: str
    script_propose: str | None


class Jour(Modele):
    """Activité d'une journée. Une vente compte le jour où sa première échéance est payée."""

    jour: date
    conversations: int
    ventes: int
    encaisse: int
    engage: int


class VersionScript(Modele):
    """Résultat d'une version du script de vente."""

    version: int
    active: bool
    conversations: int
    ventes: int
    taux_conversion: float | None  # vide si elle n'a encore servi à personne


class Indicateurs(Modele):
    """Chiffres du dashboard, calculés en SQL par Financial Analyst."""

    interactions: int
    interesses: int
    taux_conversion: float | None  # vide s'il n'y a aucune conversation
    objections: dict[Objection, int]
    paiements: dict[StatutPaiement, int]
    revenu_encaisse: int
    revenu_engage: int
    satisfaction: dict[Sentiment, int]
    alertes: dict[Regle, int]
    par_version: list[VersionScript]
    par_jour: list[Jour]  # tous les jours de la période, même sans activité
