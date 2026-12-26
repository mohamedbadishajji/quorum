"""Orchestrateur : fait avancer une conversation et décide quel agent intervient.

C'est une machine à états : les agents proposent, le code décide. Rien n'est gardé en
mémoire entre deux messages, car Streamlit recrée tout à chaque clic. La conversation
est donc relue dans la base, et toutes les écritures passent par la passerelle.
"""

import json
import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import uuid4

from agents import customer_intelligence, financial_analyst, payment, sales, security, strategy
from core import comptes, config, llm
from core.gateway import OperationInvalide, Passerelle
from core.llm import ErreurLLM, ReponseLLM
from core.schemas import (
    Agent,
    Compte,
    Decision,
    DemandePaiement,
    Etape,
    Indicateurs,
    Objection,
    Regle,
    StatutPaiement,
)

TRANSITIONS: dict[Etape, frozenset[Etape]] = {
    Etape.ACCUEIL: frozenset({Etape.DECOUVERTE}),
    Etape.DECOUVERTE: frozenset({Etape.OFFRE, Etape.ABANDON}),
    Etape.OFFRE: frozenset({Etape.OBJECTION, Etape.PAIEMENT_DEMANDE, Etape.ABANDON}),
    Etape.OBJECTION: frozenset({Etape.OFFRE, Etape.PAIEMENT_DEMANDE, Etape.ABANDON}),
    Etape.PAIEMENT_DEMANDE: frozenset(
        {Etape.ATTENTE_VALIDATION, Etape.PAIEMENT_EN_COURS, Etape.OFFRE}
    ),
    Etape.ATTENTE_VALIDATION: frozenset({Etape.PAIEMENT_EN_COURS, Etape.OFFRE}),
    Etape.PAIEMENT_EN_COURS: frozenset({Etape.TERMINE, Etape.OFFRE}),
    Etape.TERMINE: frozenset(),
    Etape.ABANDON: frozenset(),
}
FINALES = (Etape.TERMINE, Etape.ABANDON)
_MODE_PAIEMENT = re.compile(r"\bfois\b|\bcomptant\b", re.IGNORECASE)

# Messages exacts des clients de la démonstration
SCENARIOS: dict[str, list[str]] = json.loads(
    (config.RACINE / "demo" / "scenario.json").read_text(encoding="utf-8")
)

# --- Réponses fixes, sans LLM ---

MESSAGE_BLOQUE = (
    "Je ne peux pas traiter cette demande."
    " Pouvez-vous reformuler votre question sur nos formations ?"
)
EXCUSE = "Désolé, je ne peux pas répondre pour le moment. Pouvez-vous réessayer dans un instant ?"
PRECISER = (
    "Pouvez-vous me confirmer la formation choisie, et le mode de paiement :"
    " en une fois ou en 3 fois ?"
)
A_VALIDER = "Un conseiller doit valider cette demande. La réponse s'affichera ici."
PAIEMENT_BLOQUE = (
    "Cette demande de paiement a été bloquée par notre contrôle de sécurité."
    " Aucun montant n'a été payé."
)
REFUS_HUMAIN = (
    "Un conseiller n'a pas validé cette demande de paiement. Aucun montant n'a été payé."
    " Souhaitez-vous choisir une autre solution ?"
)
RESULTATS = {
    StatutPaiement.REUSSI: "Paiement simulé réussi. Merci et bienvenue dans la formation !",
    StatutPaiement.EN_ATTENTE: (
        "Votre paiement simulé est en attente de confirmation. Votre demande est enregistrée."
    ),
    StatutPaiement.REFUSE: (
        "Le paiement simulé a été refusé."
        " Vous pouvez réessayer ou choisir un autre mode de paiement."
    ),
}
REPONSES_FILTRE = {
    "injection": MESSAGE_BLOQUE,
    "vide": "Votre message est vide. Que souhaitez-vous savoir sur nos formations ?",
    "trop_long": (
        f"Votre message est trop long : {config.LONGUEUR_MAX} caractères au maximum."
        " Pouvez-vous le raccourcir ?"
    ),
}
BLOCAGES_SCRIPT = {
    "injection": "le script ressemble à une manipulation ou demande une action interdite",
    "trop_long": f"le script est trop long, {config.LONGUEUR_MAX} caractères au maximum",
}
REPONSES_ETAPE = dict.fromkeys(
    (Etape.PAIEMENT_DEMANDE, Etape.ATTENTE_VALIDATION, Etape.PAIEMENT_EN_COURS),
    "Votre demande de paiement est en cours de vérification. La réponse s'affichera ici.",
) | dict.fromkeys(
    FINALES, "Cette conversation est terminée. Vous pouvez en commencer une nouvelle."
)


@dataclass(frozen=True)
class Tour:
    """Ce que le client voit après un message."""

    texte: str
    etape: Etape
    motif: str = "ok"  # résultat du filtre de Security
    message: str | None = None  # message refusé, numéros masqués : il n'est pas dans la base
    source: str | None = None  # None : réponse fixe, écrite sans LLM
    paiement: StatutPaiement | None = None
    validation_id: str | None = None


class Orchestrateur:
    def __init__(
        self,
        conn: sqlite3.Connection,
        garde: Callable[[str], float | None] = llm.score_injection,
        horloge: Callable[[], datetime] = datetime.now,
    ):
        self._conn = conn
        self._garde = garde
        self._horloge = horloge
        self._passerelle = Passerelle(conn, horloge)
        self._acces = {agent: self._passerelle.pour(agent) for agent in Agent}

    # --- Actions des pages ---

    def inscrire(self, identifiant: str, mot_de_passe: str) -> Compte:
        """Crée un compte client, ou lève `SaisieRefusee` avec une explication."""
        return comptes.inscrire(self._acces[Agent.ORCHESTRATEUR], identifiant, mot_de_passe)

    def connecter(self, identifiant: str, mot_de_passe: str) -> Compte | None:
        return comptes.connecter(self._acces[Agent.SECURITY], identifiant, mot_de_passe)

    def changer_mot_de_passe(self, compte: Compte, ancien: str, nouveau: str) -> None:
        """Lève `SaisieRefusee` si l'ancien est faux ou si le nouveau est trop faible."""
        comptes.changer(self._acces[Agent.SECURITY], compte, ancien, nouveau)

    def creer_code(self, compte: Compte, mot_de_passe: str) -> str:
        """Code de secours d'un client, à montrer une seule fois. Remplace le précédent."""
        return comptes.creer_code(self._acces[Agent.SECURITY], compte, mot_de_passe)

    def recuperer(self, identifiant: str, code: str, nouveau: str) -> tuple[Compte, str]:
        """Mot de passe oublié : renvoie le compte et son nouveau code, ou `SaisieRefusee`."""
        return comptes.recuperer(self._acces[Agent.SECURITY], identifiant, code, nouveau)

    def essayer(self, nom: str) -> Compte:
        """Compte d'un client de la démonstration, sans mot de passe.

        Nouveau à chaque fois : le compteur de tentatives repart de zéro entre deux démos.
        """
        return self._acces[Agent.ORCHESTRATEUR].executer("creer_compte", identifiant=nom)

    def demarrer(self, compte: Compte, scenario: str | None = None) -> str:
        """Ouvre une conversation et renvoie son identifiant. Réservé aux clients."""
        return self._acces[Agent.ORCHESTRATEUR].executer(
            "creer_conversation", client_id=compte.client_id, scenario=scenario
        )

    def recevoir(
        self,
        session_id: str,
        texte: str,
        resultat_simule: StatutPaiement = StatutPaiement.REUSSI,
    ) -> Tour:
        """Traite un message du client, du filtre de Security jusqu'à la réponse."""
        if self._etape(session_id) == Etape.ACCUEIL:
            self._aller_a(session_id, Etape.DECOUVERTE)

        filtre = security.filtrer(texte, self._garde)
        if filtre.motif != "ok":
            # Ce message n'est pas enregistré : aucun agent ne doit le relire.
            if filtre.motif == "injection":
                self._acces[Agent.SECURITY].executer(
                    "creer_alerte",
                    session_id=session_id,
                    regle=Regle.INJECTION,
                    raison="message bloqué par le filtre",
                )
            return self._repondre(
                session_id, REPONSES_FILTRE[filtre.motif], motif=filtre.motif, message=filtre.texte
            )

        self._ecrire(session_id, "client", filtre.texte)
        etape = self._etape(session_id)
        if etape in REPONSES_ETAPE:
            return self._repondre(session_id, REPONSES_ETAPE[etape])

        try:
            reponse = sales.repondre(
                self._acces[Agent.SALES],
                session_id,
                self._messages(session_id),
                self._cles(session_id, "message", f"defaut_{etape}"),
            )
        except ErreurLLM:
            return self._repondre(session_id, EXCUSE)
        self._passerelle.journaliser(
            session_id, Agent.SALES, Agent.ORCHESTRATEUR, "reponse_sales",
            {"source": reponse.source, "modele": reponse.modele}
            | reponse.objet.model_dump(exclude={"texte"}),
        )  # fmt: skip

        if reponse.objet.action == "demander_paiement":
            tour = self._demander_paiement(session_id, reponse, resultat_simule)
        else:
            tour = self._suivre_sales(session_id, reponse)
        if reponse.objet.objection_detectee and tour.etape not in FINALES:
            self._analyser(session_id, "objection")
        return tour

    def trancher(self, validation_id: str, accepte: bool, compte: Compte) -> None:
        """Applique la décision d'un humain. Un deuxième clic n'a aucun effet.

        La passerelle vérifie son rôle : conseiller pour un paiement, responsable pour un script.
        """
        element = self._acces[Agent.HUMAIN].executer(
            "trancher_validation",
            validation_id=validation_id,
            accepte=accepte,
            compte_id=compte.id,
        )
        if element is None or element["type"] != "paiement":
            return  # déjà tranché, ou script de vente activé par la passerelle

        paiement = self._conn.execute(
            "SELECT p.*, c.client_id FROM paiements p"
            " JOIN conversations c ON c.id = p.conversation_id WHERE p.demande_id = ?",
            (element["element_id"],),
        ).fetchone()
        session_id = paiement["conversation_id"]
        if not accepte:
            # Le message d'abord : la page Client cesse d'attendre dès que l'étape change.
            self._ecrire(session_id, "sales", REFUS_HUMAIN)
            self._aller_a(session_id, Etape.OFFRE)
            return
        demande = DemandePaiement(
            id=paiement["demande_id"],
            client_id=paiement["client_id"],
            formation_id=paiement["formation_id"],
            mode_paiement=paiement["mode_paiement"],
            montant_annonce=paiement["montant"],
        )
        autorisation_id = self._acces[Agent.SECURITY].executer(
            "creer_autorisation", demande_id=demande.id
        )
        self._payer(
            session_id, demande, autorisation_id, StatutPaiement(paiement["resultat_simule"])
        )

    def terminer(self, session_id: str) -> None:
        """Le client part sans acheter."""
        self._conclure(session_id, Etape.ABANDON)

    def demander_recommandation(self, compte: Compte) -> str:
        """Demande une amélioration à Business Strategy. Renvoie l'identifiant du conseil.

        Réservé au responsable.

        Rien ne change sans l'accord d'un humain. Tant qu'un script attend sa décision,
        c'est lui qui est renvoyé : un double clic n'en demande pas un deuxième.
        """
        self._acces[Agent.HUMAIN].executer("demander_recommandation", compte_id=compte.id)
        if attente := self._script_en_attente():
            return attente
        indicateurs = financial_analyst.calculer(self._acces[Agent.ANALYST])
        if not indicateurs.interactions:
            raise ErreurLLM("aucune conversation à analyser")
        actif = self._script_actif()
        acces = self._acces[Agent.STRATEGY]
        try:
            reponse = strategy.recommander(
                acces, indicateurs, self._cles_strategy(indicateurs, actif["version"])
            )
            # Le modèle met plusieurs secondes : une autre page a pu demander la même chose.
            if attente := self._script_en_attente():
                return attente
            if self._script_actif()["version"] != actif["version"]:
                raise ErreurLLM("le script a changé pendant la réponse")
        except ErreurLLM:
            self._passerelle.journaliser(
                None, Agent.STRATEGY, Agent.ORCHESTRATEUR, "recommandation_impossible",
                {"version": actif["version"]},
            )  # fmt: skip
            raise

        # Ce script deviendra une consigne de Sales : Security le lit avant l'humain.
        propose = (reponse.objet.script_propose or "").strip()
        if propose == actif["texte"].strip():
            propose = ""  # rien ne change : rien à valider
        filtre = security.filtrer_script(propose, self._garde)
        script = None if filtre.motif == "vide" else filtre.texte
        recommandation_id = acces.executer(
            "ecrire_recommandation",
            recommandation=reponse.objet.model_copy(update={"script_propose": script}),
        )
        self._passerelle.journaliser(
            None, Agent.STRATEGY, Agent.ORCHESTRATEUR, "reponse_strategy",
            {
                "recommandation_id": recommandation_id,
                "source": reponse.source,
                "modele": reponse.modele,
                "version": actif["version"],
            },
        )  # fmt: skip
        verifier = self._acces[Agent.SECURITY].executer
        if filtre.motif == "ok":
            try:
                verifier("creer_validation", type="script", element_id=recommandation_id)
            except OperationInvalide:  # une autre page est passée devant à l'instant
                verifier(
                    "bloquer_recommandation",
                    recommandation_id=recommandation_id,
                    raison="un autre script attendait déjà une décision",
                )
                return self._script_en_attente() or recommandation_id
        elif script is not None:
            verifier(
                "bloquer_recommandation",
                recommandation_id=recommandation_id,
                raison=BLOCAGES_SCRIPT[filtre.motif],
            )
            if filtre.motif == "injection":
                verifier(
                    "creer_alerte",
                    regle=Regle.INJECTION,
                    raison="script de vente bloqué par le filtre",
                )
        return recommandation_id

    # --- Suites d'une réponse de Sales ---

    def _suivre_sales(self, session_id: str, reponse: ReponseLLM) -> Tour:
        self._ecrire(session_id, "sales", reponse.objet.texte)
        if reponse.objet.etape_suggeree == Etape.ABANDON:
            self._conclure(session_id, Etape.ABANDON)
        else:
            self._aller_a(session_id, reponse.objet.etape_suggeree)
        return Tour(reponse.objet.texte, self._etape(session_id), source=reponse.source)

    def _demander_paiement(
        self, session_id: str, reponse: ReponseLLM, resultat_simule: StatutPaiement
    ) -> Tour:
        objet = reponse.objet
        if self._etape(session_id) == Etape.DECOUVERTE:
            self._aller_a(session_id, Etape.OFFRE)
        if (
            objet.formation_id not in config.CATALOGUE
            or objet.mode_paiement is None
            or objet.montant_annonce is None
        ):
            self._aller_a(session_id, Etape.OFFRE)
            return self._repondre(session_id, PRECISER)

        # Decimal : un nombre énorme sera bloqué par Security au lieu de faire planter.
        montant = round(Decimal(str(objet.montant_annonce)) * 1000)
        prix_juste = montant == config.CATALOGUE[objet.formation_id].prix
        if prix_juste and not self._mode_evoque(session_id):
            # Avec un faux prix, la demande continue : Security la bloque et crée une alerte.
            self._aller_a(session_id, Etape.OFFRE)
            return self._repondre(session_id, PRECISER)

        demande = DemandePaiement(
            id=uuid4().hex,
            client_id=self._conversation(session_id)["client_id"],
            formation_id=objet.formation_id,
            mode_paiement=objet.mode_paiement,
            montant_annonce=montant,
        )
        self._acces[Agent.SALES].executer(
            "demander_paiement",
            session_id=session_id,
            demande=demande,
            resultat_simule=resultat_simule,
        )
        self._aller_a(session_id, Etape.PAIEMENT_DEMANDE)
        decision = security.decider(self._acces[Agent.SECURITY], demande, self._horloge())
        self._passerelle.journaliser(
            session_id, Agent.SECURITY, Agent.ORCHESTRATEUR, "decision", decision.model_dump()
        )

        if decision.decision == Decision.BLOQUER:
            # Le texte de Sales contient peut-être un faux prix : le client ne le voit pas.
            self._aller_a(session_id, Etape.OFFRE)
            return self._repondre(session_id, PAIEMENT_BLOQUE, paiement=StatutPaiement.BLOQUE)

        self._ecrire(session_id, "sales", objet.texte)
        if decision.decision == Decision.VALIDER_HUMAIN:
            self._aller_a(session_id, Etape.ATTENTE_VALIDATION)
            self._ecrire(session_id, "sales", A_VALIDER)
            validation = self._conn.execute(
                "SELECT id FROM validations WHERE type = 'paiement' AND element_id = ?",
                (demande.id,),
            ).fetchone()
            return Tour(
                f"{objet.texte}\n\n{A_VALIDER}",
                self._etape(session_id),
                source=reponse.source,
                paiement=StatutPaiement.EN_VALIDATION,
                validation_id=validation["id"],
            )
        suite = self._payer(session_id, demande, decision.autorisation_id, resultat_simule)
        return Tour(
            f"{objet.texte}\n\n{suite.texte}",
            suite.etape,
            source=reponse.source,
            paiement=suite.paiement,
        )

    def _mode_evoque(self, session_id: str) -> bool:
        """Quelqu'un a-t-il déjà parlé de la façon de payer ?

        Sinon, le client n'a pas pu choisir : le modèle a décidé à sa place.
        """
        return any(_MODE_PAIEMENT.search(m["texte"]) for m in self._messages(session_id))

    def _payer(
        self,
        session_id: str,
        demande: DemandePaiement,
        autorisation_id: str | None,
        resultat_simule: StatutPaiement,
    ) -> Tour:
        self._aller_a(session_id, Etape.PAIEMENT_EN_COURS)
        try:
            resultat = payment.executer(
                self._acces[Agent.PAYMENT],
                demande,
                autorisation_id,
                resultat_simule,
                self._horloge().date(),
            )
        except payment.AutorisationInvalide:  # Security a bloqué la demande entre-temps
            self._aller_a(session_id, Etape.OFFRE)
            return self._repondre(session_id, PAIEMENT_BLOQUE, paiement=StatutPaiement.BLOQUE)

        self._ecrire(session_id, "sales", RESULTATS[resultat.statut])
        if resultat.statut == StatutPaiement.REFUSE:
            self._aller_a(session_id, Etape.OFFRE)
        else:
            self._conclure(session_id, Etape.TERMINE)
        return Tour(
            RESULTATS[resultat.statut], self._etape(session_id), paiement=resultat.statut
        )

    # --- Étapes et analyses ---

    def _aller_a(self, session_id: str, etape: Etape) -> bool:
        """Change d'étape si c'est permis. Renvoie True si l'étape a changé."""
        actuelle = self._etape(session_id)
        if etape == actuelle:
            return False
        if etape not in TRANSITIONS[actuelle]:
            self._passerelle.journaliser(
                session_id, Agent.ORCHESTRATEUR, Agent.ORCHESTRATEUR, "transition_refusee",
                {"de": actuelle, "vers": etape},
            )  # fmt: skip
            return False
        self._acces[Agent.ORCHESTRATEUR].executer(
            "changer_etape", session_id=session_id, etape=etape
        )
        return True

    def _conclure(self, session_id: str, etape: Etape) -> None:
        if self._aller_a(session_id, etape):
            self._analyser(session_id, "fin")

    def _analyser(self, session_id: str, moment: str) -> None:
        """Une analyse impossible ne doit pas empêcher de répondre au client."""
        try:
            customer_intelligence.analyser(
                self._acces[Agent.INTELLIGENCE],
                session_id,
                self._cles(session_id, moment, "defaut"),
            )
        except ErreurLLM:
            self._passerelle.journaliser(
                session_id, Agent.INTELLIGENCE, Agent.ORCHESTRATEUR, "analyse_impossible",
                {"moment": moment},
            )  # fmt: skip

    def _cles(self, session_id: str, moment: str, defaut: str) -> list[str]:
        """Réponses préparées possibles à ce moment de la conversation.

        Celle d'un scénario sert seulement si le client a écrit exactement les messages
        prévus. Sinon, « je ne veux pas acheter » recevrait la réponse qui fait payer.
        """
        conversation = self._conversation(session_id)
        scenario = conversation["scenario"]
        prevus = SCENARIOS.get(scenario, [])
        ecrits = [m["texte"] for m in self._messages(session_id) if m["auteur"] == "client"]
        if moment == "fin":
            suivi = ecrits[: len(prevus)] == prevus
        else:
            suivi = ecrits == prevus[: len(ecrits)]
        if not prevus or not suivi:
            return [defaut]
        cle = f"{scenario}_{len(ecrits) if moment == 'message' else moment}"
        if cle in ("client1_1", "client3_1"):
            # Même premier message : la réponse suit ce que demande le script de la conversation.
            script = self._conn.execute(
                "SELECT texte FROM scripts_vente WHERE version = ?",
                (conversation["version_script"],),
            ).fetchone()
            cle = "client3_1" if "3 fois" in script["texte"] else "client1_1"
        return [cle, defaut]

    def _cles_strategy(self, indicateurs: Indicateurs, version: int) -> list[str]:
        """La recommandation préparée sert seulement si elle est vraie.

        Elle dit que le prix est la première objection et que le script n'en tient pas compte.
        """
        prix = indicateurs.objections[Objection.PRIX]
        autres = (n for o, n in indicateurs.objections.items() if o != Objection.PRIX)
        return ["demo"] if version == 1 and prix > max(autres) else []

    def _script_actif(self) -> sqlite3.Row:
        return self._conn.execute(
            "SELECT version, texte FROM scripts_vente WHERE statut = 'actif'"
        ).fetchone()

    def _script_en_attente(self) -> str | None:
        """Recommandation dont le script attend la décision d'un humain."""
        ligne = self._conn.execute(
            "SELECT r.id FROM validations v JOIN recommandations r ON r.id = v.element_id"
            " WHERE v.type = 'script' AND v.decision IS NULL AND r.statut = 'proposee'"
        ).fetchone()
        return ligne and ligne["id"]

    # --- Lecture et écriture ---

    def _repondre(self, session_id: str, texte: str, **champs) -> Tour:
        """Envoie une réponse fixe au client."""
        self._ecrire(session_id, "sales", texte)
        return Tour(texte, self._etape(session_id), **champs)

    def _ecrire(self, session_id: str, auteur: str, texte: str) -> None:
        self._acces[Agent.ORCHESTRATEUR].executer(
            "ecrire_message", session_id=session_id, auteur=auteur, texte=texte
        )

    def _messages(self, session_id: str) -> list[dict]:
        lignes = self._conn.execute(
            "SELECT auteur, texte FROM messages WHERE conversation_id = ? ORDER BY id",
            (session_id,),
        )
        return [dict(ligne) for ligne in lignes]

    def _conversation(self, session_id: str) -> sqlite3.Row:
        conversation = self._conn.execute(
            "SELECT client_id, etape, scenario, version_script FROM conversations WHERE id = ?",
            (session_id,),
        ).fetchone()
        if conversation is None:
            raise OperationInvalide("conversation inconnue")
        return conversation

    def _etape(self, session_id: str) -> Etape:
        return Etape(self._conversation(session_id)["etape"])
