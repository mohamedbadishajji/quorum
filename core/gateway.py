"""Passerelle : seul chemin des agents vers les données et les actions.

Pour chaque action demandée, elle vérifie les droits de l'agent, exécute l'action
et l'écrit dans le journal, dans une même transaction : tout réussit ou rien.
Un refus de droits crée une alerte.

Elle protège contre un LLM manipulé ou une erreur de code, pas contre quelqu'un
qui modifierait le programme lui-même.
"""

import json
import sqlite3
from collections.abc import Callable, Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import uuid4

from pydantic import BaseModel
from pydantic_core import to_json

from core import config
from core.db import connecter
from core.schemas import (
    Agent,
    AnalyseClient,
    Compte,
    DemandePaiement,
    Echeance,
    Etape,
    Formation,
    Message,
    ModePaiement,
    Objection,
    Recommandation,
    Regle,
    ResultatPaiement,
    Role,
    StatutPaiement,
)

DROITS: dict[Agent, frozenset[str]] = {
    Agent.SALES: frozenset({"lire_catalogue", "lire_script", "demander_paiement"}),
    Agent.INTELLIGENCE: frozenset({"lire_conversation", "ecrire_analyse"}),
    Agent.PAYMENT: frozenset({"consommer_autorisation", "enregistrer_resultat"}),
    Agent.ANALYST: frozenset({"lire_donnees"}),
    Agent.STRATEGY: frozenset({"lire_objections", "lire_script_actif", "ecrire_recommandation"}),
    Agent.SECURITY: frozenset({
        "compter_tentatives", "creer_autorisation", "creer_validation",
        "bloquer_demande", "bloquer_recommandation", "creer_alerte",
        "chercher_compte", "noter_connexion", "changer_mot_de_passe",
        "enregistrer_code", "chercher_code", "reprendre_compte",
    }),
    Agent.HUMAIN: frozenset({"trancher_validation", "demander_recommandation"}),
    Agent.ORCHESTRATEUR: frozenset({
        "creer_client", "creer_compte", "creer_conversation", "changer_etape", "ecrire_message",
    }),
}  # fmt: skip

# Qui décide quoi : le conseiller ne change pas le script, le responsable n'encaisse rien.
ROLES_VALIDATION = {"paiement": Role.CONSEILLER, "script": Role.RESPONSABLE}

# Statuts qu'un paiement exécuté peut avoir
STATUTS_FINAUX = {StatutPaiement.REUSSI, StatutPaiement.REFUSE, StatutPaiement.EN_ATTENTE}

# Le journal est définitif : ni le texte des messages, ni ce qu'une analyse
# en résume, n'y sont recopiés.
# Un pseudonyme ou une empreinte non plus.
NON_JOURNALISES = {
    "texte", "besoins", "motivations", "resume", "nom", "identifiant",
    "empreinte", "empreinte_code", "empreinte_nouvelle",
}  # fmt: skip


class ActionInterdite(Exception):
    """L'agent, ou le compte de la personne, n'a pas le droit de faire cette action."""


class OperationInvalide(Exception):
    """L'agent a le droit, mais l'action est impossible dans l'état actuel des données."""


@dataclass(frozen=True)
class Acces:
    """Accès d'un seul agent. L'agent est fixé ici et ne peut plus changer."""

    passerelle: "Passerelle"
    agent: Agent

    def executer(self, action: str, /, **params) -> Any:
        return self.passerelle._executer(self.agent, action, params)


class Passerelle:
    def __init__(self, conn: sqlite3.Connection, horloge: Callable[[], datetime] = datetime.now):
        self._conn = conn
        self._horloge = horloge

    def pour(self, agent: Agent) -> Acces:
        return Acces(self, Agent(agent))

    def journaliser(
        self,
        session_id: str | None,
        emetteur: Agent,
        destinataire: Agent,
        type: str,
        contenu: dict,
    ) -> str:
        """Ajoute un événement au journal et renvoie son identifiant."""
        with self._conn:
            return self._evenement(session_id, emetteur, destinataire, type, contenu)

    # --- Mécanisme commun ---

    def _executer(self, agent: Agent, action: str, params: dict) -> Any:
        session_id = params.get("session_id")
        visibles = {
            k: v.model_dump(exclude=NON_JOURNALISES) if isinstance(v, BaseModel) else v
            for k, v in params.items()
            if k not in NON_JOURNALISES
        }

        try:
            if action not in DROITS[agent]:
                raise ActionInterdite(f"{agent} n'a pas le droit de faire « {action} »")
            with self._conn:
                self._evenement(session_id, agent, Agent.ORCHESTRATEUR, action, visibles)
                return getattr(self, f"_{action}")(**params)
        except ActionInterdite:
            with self._conn:
                evenement_id = self._evenement(
                    session_id, agent, Agent.SECURITY, "action_refusee",
                    {"action": action, "parametres": visibles},
                )  # fmt: skip
                self._alerte(Regle.DROITS, evenement_id)
            raise
        except Exception as erreur:
            self.journaliser(
                session_id, agent, Agent.ORCHESTRATEUR, "action_echouee",
                {"action": action, "erreur": f"{type(erreur).__name__} : {erreur}"},
            )  # fmt: skip
            raise

    def _evenement(self, session_id, emetteur, destinataire, type, contenu) -> str:
        message = Message(
            id=uuid4().hex,
            horodatage=self._horloge(),
            session_id=session_id,
            emetteur=emetteur,
            destinataire=destinataire,
            type=type,
            contenu=contenu,
        )
        self._conn.execute(
            "INSERT INTO evenements (id, horodatage, session_id, emetteur, destinataire, type,"
            " contenu) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                message.id, message.horodatage.isoformat(), message.session_id, message.emetteur,
                message.destinataire, message.type,
                to_json(message.contenu, fallback=str, inf_nan_mode="null").decode(),
            ),
        )  # fmt: skip
        return message.id

    def _alerte(self, regle: Regle, evenement_id: str) -> None:
        self._conn.execute(
            "INSERT INTO alertes (regle, gravite, evenement_id) VALUES (?, 'haute', ?)",
            (regle, evenement_id),
        )

    def _maintenant(self) -> str:
        return self._horloge().isoformat()

    def _ligne(self, sql: str, *valeurs) -> sqlite3.Row | None:
        return self._conn.execute(sql, valeurs).fetchone()

    def _paiement(self, demande_id: str) -> sqlite3.Row:
        paiement = self._ligne(
            "SELECT p.*, c.client_id FROM paiements p"
            " JOIN conversations c ON c.id = p.conversation_id WHERE p.demande_id = ?",
            demande_id,
        )
        if paiement is None:
            raise OperationInvalide("demande de paiement inconnue")
        return paiement

    def _paiement_a_decider(self, demande_id: str) -> sqlite3.Row:
        paiement = self._paiement(demande_id)
        if paiement["statut"] != StatutPaiement.EN_VALIDATION:
            raise OperationInvalide(f"demande déjà traitée : {paiement['statut']}")
        return paiement

    def _paiement_non_bloque(self, demande_id: str) -> sqlite3.Row:
        """Le veto reste possible jusqu'au dernier moment, même après une autorisation."""
        paiement = self._paiement(demande_id)
        if paiement["statut"] == StatutPaiement.BLOQUE:
            raise OperationInvalide("demande bloquée par Security")
        return paiement

    def _exiger_role(self, compte_id: str, role: Role) -> None:
        """Le rôle est relu dans la base : celui que donne une page ne compte pas."""
        compte = self._ligne("SELECT role FROM comptes WHERE id = ?", compte_id)
        if compte is None or compte["role"] != role:
            raise ActionInterdite(f"action réservée au rôle « {role} »")

    def _changer_statut(self, demande_id: str, statut: StatutPaiement) -> None:
        self._conn.execute(
            "UPDATE paiements SET statut = ? WHERE demande_id = ?", (statut, demande_id)
        )

    # --- Sales ---

    def _lire_catalogue(self) -> list[Formation]:
        return list(config.CATALOGUE.values())

    def _lire_script(self, session_id: str) -> dict:
        """Script de la conversation. Elle garde sa version, même si une autre devient active."""
        script = self._ligne(
            "SELECT s.version, s.texte FROM conversations c"
            " JOIN scripts_vente s ON s.version = c.version_script WHERE c.id = ?",
            session_id,
        )
        if script is None:
            raise OperationInvalide("conversation inconnue")
        return dict(script)

    def _demander_paiement(
        self, session_id: str, demande: DemandePaiement, resultat_simule: StatutPaiement
    ) -> None:
        formation = config.CATALOGUE.get(demande.formation_id)
        if formation is None:
            raise OperationInvalide("formation absente du catalogue")
        conversation = self._ligne("SELECT client_id FROM conversations WHERE id = ?", session_id)
        if conversation is None or conversation["client_id"] != demande.client_id:
            raise OperationInvalide("la demande ne correspond pas au client de la conversation")
        self._conn.execute(
            "INSERT INTO paiements (demande_id, conversation_id, formation_id, mode_paiement,"
            " montant, statut, resultat_simule, cree_le) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                demande.id, session_id, demande.formation_id, demande.mode_paiement,
                formation.prix,  # jamais le montant annoncé
                StatutPaiement.EN_VALIDATION, resultat_simule, self._maintenant(),
            ),
        )  # fmt: skip

    # --- Customer Intelligence ---

    def _lire_conversation(self, session_id: str) -> list[dict]:
        lignes = self._conn.execute(
            "SELECT auteur, texte FROM messages WHERE conversation_id = ? ORDER BY id",
            (session_id,),
        )
        return [dict(ligne) for ligne in lignes]

    def _ecrire_analyse(self, session_id: str, analyse: AnalyseClient) -> None:
        self._conn.execute(
            "INSERT INTO analyses (conversation_id, besoins, motivations, objections, interet,"
            " sentiment, resume, horodatage) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                session_id, json.dumps(analyse.besoins, ensure_ascii=False),
                json.dumps(analyse.motivations, ensure_ascii=False), json.dumps(analyse.objections),
                analyse.interet, analyse.sentiment, analyse.resume, self._maintenant(),
            ),
        )  # fmt: skip

    # --- Security & Fraud ---

    def _compter_tentatives(self, client_id: str, depuis: datetime) -> int:
        """Demandes du client depuis cette date, quel que soit leur statut."""
        return self._ligne(
            "SELECT COUNT(*) FROM paiements p JOIN conversations c ON c.id = p.conversation_id"
            " WHERE c.client_id = ? AND p.cree_le >= ?",
            client_id, depuis.isoformat(),
        )[0]  # fmt: skip

    def _creer_autorisation(self, demande_id: str) -> str:
        paiement = self._paiement_a_decider(demande_id)
        validation = self._ligne(
            "SELECT decision FROM validations WHERE type = 'paiement' AND element_id = ?",
            demande_id,
        )
        if validation is not None and validation["decision"] != "accepte":
            raise OperationInvalide("validation humaine en attente")
        autorisation_id = uuid4().hex
        self._conn.execute(
            "INSERT INTO autorisations (id, demande_id, client_id, montant) VALUES (?, ?, ?, ?)",
            (autorisation_id, demande_id, paiement["client_id"], paiement["montant"]),
        )
        return autorisation_id

    def _creer_validation(self, type: str, element_id: str) -> str:
        if type == "paiement":
            self._paiement_a_decider(element_id)
            if self._ligne("SELECT 1 FROM autorisations WHERE demande_id = ?", element_id):
                raise OperationInvalide("demande déjà autorisée : elle peut seulement être bloquée")
        elif self._ligne(
            "SELECT 1 FROM recommandations"
            " WHERE id = ? AND statut = 'proposee' AND script_propose IS NOT NULL",
            element_id,
        ) is None:  # fmt: skip
            raise OperationInvalide("aucun script à valider dans cette recommandation")
        elif self._ligne(
            "SELECT 1 FROM validations v JOIN recommandations r ON r.id = v.element_id"
            " WHERE v.type = 'script' AND v.decision IS NULL AND r.statut = 'proposee'"
        ):  # fmt: skip
            # Acceptés l'un après l'autre, le deuxième effacerait le premier sans le dire.
            raise OperationInvalide("un autre script attend déjà une décision")
        validation_id = uuid4().hex
        self._conn.execute(
            "INSERT INTO validations (id, type, element_id, creee_le) VALUES (?, ?, ?, ?)",
            (validation_id, type, element_id, self._maintenant()),
        )
        return validation_id

    def _bloquer_demande(self, demande_id: str) -> None:
        self._paiement_a_decider(demande_id)
        self._changer_statut(demande_id, StatutPaiement.BLOQUE)

    def _bloquer_recommandation(self, recommandation_id: str, raison: str) -> None:
        """`raison` est gardée dans le journal, puis affichée par les pages."""
        bloquees = self._conn.execute(
            "UPDATE recommandations SET statut = 'bloquee' WHERE id = ? AND statut = 'proposee'",
            (recommandation_id,),
        )
        if bloquees.rowcount == 0:
            raise OperationInvalide("recommandation inconnue ou déjà traitée")

    def _creer_alerte(
        self,
        regle: Regle,
        raison: str,
        session_id: str | None = None,
        demande_id: str | None = None,
        compte_id: str | None = None,
    ) -> None:
        contenu = {"regle": regle, "raison": raison}
        if compte_id is not None:
            contenu["compte_id"] = compte_id
        if demande_id is not None:
            contenu["demande_id"] = demande_id
            paiement = self._ligne(
                "SELECT conversation_id FROM paiements WHERE demande_id = ?", demande_id
            )
            # Demande introuvable : l'alerte est créée quand même, sans conversation.
            session_id = paiement["conversation_id"] if paiement else None
        evenement_id = self._evenement(
            session_id, Agent.SECURITY, Agent.HUMAIN, "alerte", contenu
        )
        self._alerte(regle, evenement_id)

    def _chercher_compte(self, identifiant: str) -> dict | None:
        """Contient l'empreinte du mot de passe : à comparer, jamais à afficher."""
        compte = self._ligne(
            "SELECT id, identifiant, role, client_id, mot_de_passe FROM comptes WHERE cle = ?",
            identifiant.casefold(),
        )
        return compte and dict(compte)

    def _noter_connexion(self, compte_id: str | None, juste: bool) -> bool:
        """Compte les échecs et dit si la connexion est acceptée.

        Le blocage est vérifié ici, dans la même transaction que le compteur : beaucoup
        d'essais lancés en même temps ne donnent pas plus de chances.
        """
        compte = self._ligne("SELECT echecs, bloque_jusqu_a FROM comptes WHERE id = ?", compte_id)
        if compte is None or self._est_bloque(compte):
            return False
        echecs, fin = 0, None
        if not juste:
            echecs, fin = self._compter_echec(compte, compte_id, "mots de passe faux : compte bloqué")
        self._conn.execute(
            "UPDATE comptes SET echecs = ?, bloque_jusqu_a = ? WHERE id = ?",
            (echecs, fin, compte_id),
        )
        return juste

    def _est_bloque(self, ligne: sqlite3.Row) -> bool:
        return (ligne["bloque_jusqu_a"] or "") > self._maintenant()

    def _compter_echec(
        self, ligne: sqlite3.Row, compte_id: str, raison: str
    ) -> tuple[int, str | None]:
        """Nouveau nombre d'échecs et fin du blocage. Le dernier permis crée une alerte."""
        echecs = ligne["echecs"] + 1
        if echecs < config.MAX_ECHECS:
            return echecs, None
        self._creer_alerte(
            Regle.CONNEXION,
            f"{config.MAX_ECHECS} {raison} {config.DUREE_BLOCAGE.seconds // 60} minutes",
            compte_id=compte_id,
        )
        return 0, (self._horloge() + config.DUREE_BLOCAGE).isoformat()

    def _changer_mot_de_passe(self, compte_id: str, empreinte: str) -> None:
        """Pas un compte sans mot de passe : client de la démo, ou équipe fermée dans `.env`."""
        change = self._conn.execute(
            "UPDATE comptes SET mot_de_passe = ? WHERE id = ? AND mot_de_passe IS NOT NULL",
            (empreinte, compte_id),
        )
        if not change.rowcount:
            raise OperationInvalide("ce compte n'a pas de mot de passe à changer")

    def _enregistrer_code(self, compte_id: str, empreinte_code: str) -> None:
        """Code de secours d'un client inscrit. Il remplace le précédent."""
        cree = self._conn.execute(
            "INSERT OR REPLACE INTO secours (compte_id, empreinte, cree_le) SELECT id, ?, ?"
            " FROM comptes WHERE id = ? AND role = 'client' AND mot_de_passe IS NOT NULL",
            (empreinte_code, self._maintenant(), compte_id),
        )
        if not cree.rowcount:
            raise OperationInvalide("ce compte ne peut pas avoir de code de secours")

    def _chercher_code(self, identifiant: str) -> dict | None:
        """Contient l'empreinte du code : à comparer, jamais à afficher."""
        compte = self._ligne(
            "SELECT c.id, c.identifiant, c.role, c.client_id, s.empreinte FROM comptes c"
            " JOIN secours s ON s.compte_id = c.id WHERE c.cle = ? AND c.role = 'client'",
            identifiant.casefold(),
        )
        return compte and dict(compte)

    def _reprendre_compte(
        self,
        compte_id: str | None,
        juste: bool,
        empreinte_code: str | None = None,
        empreinte: str | None = None,
        empreinte_nouvelle: str | None = None,
    ) -> bool:
        """Change le mot de passe si le code est juste, et remplace ce code.

        Tout est vérifié ici, dans une même transaction : le blocage, et le fait que
        `empreinte_code` est toujours le code du compte. Il ne sert donc qu'une fois. Un
        compte bloqué par des mots de passe faux est débloqué : la personne a son code.
        """
        secours = self._ligne(
            "SELECT s.echecs, s.bloque_jusqu_a FROM secours s JOIN comptes c ON c.id = s.compte_id"
            " WHERE c.id = ? AND c.role = 'client' AND s.empreinte = ?",
            compte_id, empreinte_code,
        )  # fmt: skip
        if secours is None or self._est_bloque(secours):
            return False
        if not juste:
            echecs, fin = self._compter_echec(
                secours, compte_id, "codes de secours faux : récupération bloquée"
            )
            self._conn.execute(
                "UPDATE secours SET echecs = ?, bloque_jusqu_a = ? WHERE compte_id = ?",
                (echecs, fin, compte_id),
            )
            return False
        self._changer_mot_de_passe(compte_id, empreinte)
        self._conn.execute(
            "UPDATE comptes SET echecs = 0, bloque_jusqu_a = NULL WHERE id = ?", (compte_id,)
        )
        self._enregistrer_code(compte_id, empreinte_nouvelle)
        return True

    # --- Payment ---

    def _consommer_autorisation(self, autorisation_id: str, demande: DemandePaiement) -> None:
        paiement = self._paiement_non_bloque(demande.id)
        cle = (autorisation_id, demande.id, demande.client_id, demande.montant_annonce)
        condition = "id = ? AND demande_id = ? AND client_id = ? AND montant = ?"
        consommee = self._conn.execute(
            f"UPDATE autorisations SET utilisee = 1 WHERE {condition} AND utilisee = 0", cle
        )
        if consommee.rowcount == 1:
            return
        # Double clic : la même autorisation revient pour une demande déjà payée.
        # On laisse passer, car `enregistrer_resultat` renverra le premier résultat.
        connue = self._ligne(f"SELECT 1 FROM autorisations WHERE {condition}", *cle)
        if connue is None or paiement["statut"] not in STATUTS_FINAUX:
            raise OperationInvalide("autorisation absente, déjà utilisée ou d'une autre demande")

    def _enregistrer_resultat(self, resultat: ResultatPaiement) -> ResultatPaiement:
        """Enregistre le résultat une seule fois. Ensuite, renvoie toujours le premier."""
        paiement = self._paiement_non_bloque(resultat.demande_id)
        if paiement["statut"] in STATUTS_FINAUX:
            return self._resultat_enregistre(paiement)
        if self._ligne(
            "SELECT 1 FROM autorisations WHERE demande_id = ? AND utilisee = 1",
            resultat.demande_id,
        ) is None:  # fmt: skip
            raise OperationInvalide("aucune autorisation de Security pour cette demande")

        total = paiement["montant"]
        nombre = config.NB_ECHEANCES if paiement["mode_paiement"] == ModePaiement.TROIS_FOIS else 1
        if resultat.statut == StatutPaiement.REFUSE:
            total = nombre = 0
        if (
            resultat.statut not in STATUTS_FINAUX
            or resultat.montant != paiement["montant"]
            or len(resultat.echeances) != nombre
            or sum(e.montant for e in resultat.echeances) != total
        ):
            raise OperationInvalide("résultat incohérent avec la demande")

        self._changer_statut(resultat.demande_id, resultat.statut)
        self._conn.executemany(
            "INSERT INTO echeances (demande_id, numero, montant, date_prevue, statut)"
            " VALUES (?, ?, ?, ?, ?)",
            [
                (resultat.demande_id, e.numero, e.montant, e.date_prevue.isoformat(), e.statut)
                for e in resultat.echeances
            ],
        )
        return resultat

    def _resultat_enregistre(self, paiement: sqlite3.Row) -> ResultatPaiement:
        echeances = self._conn.execute(
            "SELECT numero, montant, date_prevue, statut FROM echeances"
            " WHERE demande_id = ? ORDER BY numero",
            (paiement["demande_id"],),
        )
        return ResultatPaiement(
            demande_id=paiement["demande_id"],
            statut=paiement["statut"],
            montant=paiement["montant"],
            echeances=[Echeance(**e) for e in echeances],
        )

    # --- Financial Analyst ---

    def _lire_donnees(self, requete: str, parametres: Sequence = ()) -> list[dict]:
        """Exécute une requête sur une connexion que SQLite ouvre en lecture seule."""
        chemin = self._ligne("PRAGMA database_list")["file"]
        with closing(connecter(chemin, lecture_seule=True)) as lecture:
            return [dict(ligne) for ligne in lecture.execute(requete, parametres)]

    # --- Business Strategy ---

    def _lire_objections(self) -> dict[Objection, int]:
        """Nombre de conversations par catégorie. Aucun texte de client n'en sort."""
        lignes = self._conn.execute(
            "SELECT o.value AS categorie, COUNT(DISTINCT a.conversation_id) AS nombre"
            " FROM analyses a, json_each(a.objections) o GROUP BY o.value"
        )
        nombres = {ligne["categorie"]: ligne["nombre"] for ligne in lignes}
        return {categorie: nombres.get(categorie, 0) for categorie in Objection}

    def _lire_script_actif(self) -> dict:
        return dict(self._ligne("SELECT version, texte FROM scripts_vente WHERE statut = 'actif'"))

    def _ecrire_recommandation(self, recommandation: Recommandation) -> str:
        r = recommandation
        recommandation_id = uuid4().hex
        self._conn.execute(
            "INSERT INTO recommandations (id, cible, constat, proposition,"
            " indicateur_justificatif, script_propose, statut, creee_le)"
            " VALUES (?, ?, ?, ?, ?, ?, 'proposee', ?)",
            (
                recommandation_id, r.cible, r.constat, r.proposition,
                r.indicateur_justificatif, r.script_propose, self._maintenant(),
            ),
        )  # fmt: skip
        return recommandation_id

    # --- Humain ---

    def _demander_recommandation(self, compte_id: str) -> None:
        """Vérifie seulement le rôle et garde la demande dans le journal."""
        self._exiger_role(compte_id, Role.RESPONSABLE)

    def _trancher_validation(
        self, validation_id: str, accepte: bool, compte_id: str
    ) -> dict | None:
        """Renvoie l'élément tranché, ou None s'il l'était déjà (double clic)."""
        validation = self._ligne(
            "SELECT type, element_id, decision FROM validations WHERE id = ?", validation_id
        )
        if validation is None:
            raise OperationInvalide("validation inconnue")
        self._exiger_role(compte_id, ROLES_VALIDATION[validation["type"]])
        if validation["decision"] is not None:
            return None
        self._conn.execute(
            "UPDATE validations SET decision = ?, tranchee_le = ?, tranchee_par = ? WHERE id = ?",
            ("accepte" if accepte else "refuse", self._maintenant(), compte_id, validation_id),
        )
        element_id = validation["element_id"]
        if validation["type"] == "script":
            self._trancher_script(element_id, accepte)
        elif not accepte and self._paiement(element_id)["statut"] == StatutPaiement.EN_VALIDATION:
            self._changer_statut(element_id, StatutPaiement.REFUSE)
        return {"type": validation["type"], "element_id": element_id}

    def _trancher_script(self, recommandation_id: str, accepte: bool) -> None:
        tranchees = self._conn.execute(
            "UPDATE recommandations SET statut = ? WHERE id = ? AND statut = 'proposee'",
            ("acceptee" if accepte else "refusee", recommandation_id),
        )
        # Un script bloqué par Security entre-temps n'est jamais activé.
        if accepte and tranchees.rowcount == 1:
            self._conn.execute("UPDATE scripts_vente SET statut = 'archive' WHERE statut = 'actif'")
            self._conn.execute(
                "INSERT INTO scripts_vente (version, texte, statut)"
                " SELECT (SELECT MAX(version) + 1 FROM scripts_vente), script_propose, 'actif'"
                " FROM recommandations WHERE id = ?",
                (recommandation_id,),
            )

    # --- Orchestrateur ---

    def _creer_client(self, nom: str, source: str) -> str:
        client_id = uuid4().hex
        self._conn.execute(
            "INSERT INTO clients (id, nom, source) VALUES (?, ?, ?)", (client_id, nom, source)
        )
        return client_id

    def _creer_compte(self, identifiant: str, empreinte: str | None = None) -> Compte:
        """Crée toujours un client : aucun paramètre ne permet de choisir un autre rôle.

        Sans empreinte, c'est un compte de démonstration : son nom peut servir plusieurs
        fois, et personne ne s'y connecte avec un mot de passe.
        """
        cle = identifiant.casefold() if empreinte else None
        if cle and self._ligne("SELECT 1 FROM comptes WHERE cle = ?", cle):
            raise OperationInvalide("pseudonyme déjà pris")
        compte = Compte(
            id=uuid4().hex,
            identifiant=identifiant,
            role=Role.CLIENT,
            client_id=self._creer_client(identifiant, "inscrit" if empreinte else "demo"),
        )
        self._conn.execute(
            "INSERT INTO comptes (id, identifiant, cle, mot_de_passe, role, client_id, cree_le)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                compte.id, identifiant, cle, empreinte, compte.role, compte.client_id,
                self._maintenant(),
            ),
        )  # fmt: skip
        return compte

    def _creer_conversation(self, client_id: str | None, scenario: str | None = None) -> str:
        if self._ligne("SELECT 1 FROM clients WHERE id = ?", client_id) is None:
            raise OperationInvalide("client inconnu")
        session_id = uuid4().hex
        self._conn.execute(
            "INSERT INTO conversations (id, client_id, etape, version_script, scenario, debut)"
            " SELECT ?, ?, ?, version, ?, ? FROM scripts_vente WHERE statut = 'actif'",
            (session_id, client_id, Etape.ACCUEIL, scenario, self._maintenant()),
        )
        return session_id

    def _changer_etape(self, session_id: str, etape: Etape) -> None:
        fin = self._maintenant() if etape in (Etape.TERMINE, Etape.ABANDON) else None
        modifiees = self._conn.execute(
            "UPDATE conversations SET etape = ?, fin = ? WHERE id = ?", (etape, fin, session_id)
        )
        if modifiees.rowcount == 0:
            raise OperationInvalide("conversation inconnue")

    def _ecrire_message(self, session_id: str, auteur: str, texte: str) -> None:
        self._conn.execute(
            "INSERT INTO messages (conversation_id, auteur, texte, horodatage)"
            " VALUES (?, ?, ?, ?)",
            (session_id, auteur, texte, self._maintenant()),
        )
