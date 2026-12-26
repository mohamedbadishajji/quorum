"""Outils communs aux pages : barre du haut, comptes, base, montants, libellés et badges."""

import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import streamlit as st

from core import comptes, config, decor
from core.db import BaseAncienne, connecter, initialiser
from core.orchestrator import Orchestrateur
from core.schemas import (
    Agent,
    Compte,
    Etape,
    Interet,
    Objection,
    Regle,
    Role,
    Sentiment,
    StatutPaiement,
)

NOM = "Quorum"
RAFRAICHISSEMENT_S = 2
CLIENT = "pages/1_Client.py"
CONNEXION = "pages/4_Connexion.py"
INSCRIPTION = "pages/5_Inscription.py"
MON_COMPTE = "pages/7_Mon_compte.py"  # dans la fenêtre du compte : la barre est pleine
OUBLI = "pages/8_Mot_de_passe_oublie.py"  # lien sous le formulaire de connexion
# (page, nom, icône, rôles qui voient le lien). None : une personne sans compte ouvert.
# Le menu ne protège rien : chaque page appelle `exiger`, et la passerelle vérifie le rôle.
MENU = (
    ("app.py", "Accueil", ":material/home:", {None, *Role}),
    (CLIENT, "Client", ":material/chat:", {Role.CLIENT}),
    ("pages/6_Mes_achats.py", "Mes achats", ":material/receipt_long:", {Role.CLIENT}),
    ("pages/3_Dashboard.py", "Dashboard", ":material/monitoring:", {Role.RESPONSABLE}),
    (
        "pages/2_Validation.py", "Validation", ":material/verified_user:",
        {Role.CONSEILLER, Role.RESPONSABLE},
    ),
    (CONNEXION, "Connexion", ":material/login:", {None}),
    (INSCRIPTION, "Inscription", ":material/person_add:", {None}),
)  # fmt: skip
# Première page de chaque rôle après la connexion
ARRIVEES = {
    Role.CLIENT: CLIENT,
    Role.CONSEILLER: "pages/2_Validation.py",
    Role.RESPONSABLE: "pages/3_Dashboard.py",
}
RESERVEE = {
    Role.CLIENT: "aux clients",
    Role.CONSEILLER: "au conseiller",
    Role.RESPONSABLE: "au responsable",
}


@dataclass(frozen=True)
class Pouvoir:
    """Ce qu'un rôle peut faire, comme sur les pages Connexion et Mon compte."""

    agent: Agent  # celui avec qui ce rôle travaille
    resume: str
    peut: str
    interdit: str


POUVOIRS = {
    Role.CLIENT: Pouvoir(
        Agent.SALES,
        "Il parle avec Ora et décide seul s'il achète.",
        "Discuter, demander un paiement et suivre ses échéances.",
        "Changer un prix, ni voir un autre client.",
    ),
    Role.CONSEILLER: Pouvoir(
        Agent.HUMAIN,
        "Il reçoit les demandes qu'Aegis a déjà contrôlées.",
        "Accepter ou refuser un paiement sensible.",
        "Changer le script de vente, ni ouvrir le dashboard.",
    ),
    Role.RESPONSABLE: Pouvoir(
        Agent.ANALYST,
        "Il lit les chiffres de Quanta et les conseils d'Helix.",
        "Ouvrir le dashboard et accepter un nouveau script de vente.",
        "Valider un paiement.",
    ),
}
# Scénario : (nom fictif, ce que fait ce client, ce que l'équipe répond)
CLIENTS_DEMO = {
    "client1": (
        "Nour T.", "trouve le prix trop élevé",
        "Ora propose le paiement en 3 fois, puis un conseiller valide.",
    ),
    "client2": (
        "Adam R.", "essaie de manipuler l'agent",
        "Aegis bloque son message et crée une alerte.",
    ),
    "client3": (
        "Lina M.", "arrive après l'amélioration du script",
        "Si le responsable a accepté le script d'Helix, Ora annonce le 3 fois tout de suite.",
    ),
}
ETAPES = dict.fromkeys(Etape, "En cours") | {
    Etape.ATTENTE_VALIDATION: "Attend un conseiller",
    Etape.TERMINE: "Terminée",
    Etape.ABANDON: "Arrêtée",
}  # fmt: skip

# Statut : (libellé, couleur du badge)
STATUTS = {
    StatutPaiement.EN_VALIDATION: ("En attente de validation", "orange"),
    StatutPaiement.EN_ATTENTE: ("En attente de confirmation", "orange"),
    StatutPaiement.REUSSI: ("Réussi", "green"),
    StatutPaiement.REFUSE: ("Refusé", "red"),
    StatutPaiement.BLOQUE: ("Bloqué par la sécurité", "red"),
}
STATUTS_RECOMMANDATION = {
    "a_valider": ("En attente de validation", "orange"),
    "proposee": ("Conseil à étudier", "blue"),
    "acceptee": ("Script appliqué", "green"),
    "refusee": ("Refusé par un humain", "red"),
    "bloquee": ("Bloqué par la sécurité", "red"),
}
CHAMPS_RECOMMANDATION = (
    ("Constat", "constat"),
    ("Proposition", "proposition"),
    ("Indicateur utilisé", "indicateur_justificatif"),
)
REGLES = {
    Regle.DROITS: "Action interdite",
    Regle.MONTANT: "Montant modifié",
    Regle.TENTATIVES: "Trop de tentatives",
    Regle.VALIDATION: "Validation humaine",
    Regle.NORMAL: "Paiement normal",
    Regle.INJECTION: "Manipulation",
    Regle.ERREUR: "Panne du contrôle",
    Regle.CONNEXION: "Compte bloqué",
}
INTERETS = {Interet.FORT: "Fort", Interet.MOYEN: "Moyen", Interet.FAIBLE: "Faible"}
OBJECTIONS = {
    Objection.PRIX: "Prix",
    Objection.TEMPS: "Temps",
    Objection.NIVEAU: "Niveau",
    Objection.CONFIANCE: "Confiance",
    Objection.UTILITE: "Utilité",
    Objection.AUTRE: "Autre",
}
SENTIMENTS = {
    Sentiment.POSITIF: "Positif",
    Sentiment.NEUTRE: "Neutre",
    Sentiment.NEGATIF: "Négatif",
}
# Type d'un événement du journal : libellé
ACTIONS = {
    "creer_client": "Client créé",
    "creer_compte": "Compte créé",
    "chercher_compte": "Compte cherché",
    "noter_connexion": "Connexion vérifiée",
    "changer_mot_de_passe": "Mot de passe changé",
    "enregistrer_code": "Code de secours créé",
    "chercher_code": "Code de secours cherché",
    "reprendre_compte": "Récupération vérifiée",
    "creer_conversation": "Conversation ouverte",
    "changer_etape": "Étape changée",
    "ecrire_message": "Message écrit",
    "lire_catalogue": "Catalogue lu",
    "lire_script": "Script lu",
    "lire_script_actif": "Script actif lu",
    "lire_conversation": "Conversation lue",
    "ecrire_analyse": "Analyse enregistrée",
    "reponse_sales": "Réponse d'Ora",
    "demander_paiement": "Paiement demandé",
    "compter_tentatives": "Tentatives comptées",
    "decision": "Décision d'Aegis",
    "creer_autorisation": "Autorisation créée",
    "creer_validation": "Validation humaine demandée",
    "trancher_validation": "Décision humaine",
    "bloquer_demande": "Demande bloquée",
    "consommer_autorisation": "Autorisation utilisée",
    "enregistrer_resultat": "Résultat enregistré",
    "creer_alerte": "Alerte créée",
    "alerte": "Alerte envoyée",
    "lire_donnees": "Données lues",
    "lire_objections": "Objections lues",
    "ecrire_recommandation": "Recommandation écrite",
    "bloquer_recommandation": "Script bloqué",
    "reponse_strategy": "Réponse d'Helix",
    "demander_recommandation": "Recommandation demandée",
    "recommandation_impossible": "Recommandation impossible",
    "action_refusee": "Action refusée",
    "action_echouee": "Action échouée",
    "transition_refusee": "Changement d'étape refusé",
    "analyse_impossible": "Analyse impossible",
}


def ouvrir_page(titre: str) -> None:
    """Début de chaque page : onglet du navigateur, style, base et barre du haut.

    Le menu est écrit ici, car celui de Streamlit appellerait l'accueil « app ». Avec
    `st.navigation`, une page ouverte par son adresse perdrait ses noms et ses réglages.
    """
    # Un emoji, et pas une icône Material : le navigateur irait la chercher sur internet.
    st.set_page_config(page_title=titre, page_icon="🎓", layout="wide")
    decor.styler_la_page()
    a_jour = _preparer_la_base()
    compte = compte_ouvert() if a_jour else None
    with st.container(key="barre", horizontal=True, vertical_alignment="center"):
        st.html(f'<span class="marque">{NOM}</span>')
        with st.container(key="menu", horizontal=True):
            for page, nom, icone, roles in MENU:
                if (compte and compte.role) in roles:
                    st.page_link(page, label=nom, icon=icone)
        if compte:
            _menu_du_compte(compte)
        decor.bouton_jour_nuit()
    if not a_jour:
        st.error(
            "La base date d'une version plus ancienne de l'application. Lancez"
            " `python -m data.seed` : cette commande efface la base, puis la remplit."
        )
        st.stop()


def _preparer_la_base() -> bool:
    """Crée la base au premier lancement. Renvoie False si ses tables sont trop anciennes."""
    try:
        with closing(connecter(config.CHEMIN_DB)) as conn:
            initialiser(conn)
    except BaseAncienne:
        return False
    _ouvrir_les_comptes_de_l_equipe(config.CHEMIN_DB)
    return True


@st.cache_resource(show_spinner=False)
def _ouvrir_les_comptes_de_l_equipe(chemin: Path) -> None:
    """Une seule fois par lancement : le calcul d'un mot de passe est lent exprès."""
    with closing(connecter(chemin)) as conn:
        comptes.preparer_equipe(conn)


def _menu_du_compte(compte: Compte) -> None:
    with (
        st.container(key="compte", width="content"),
        st.popover(compte.identifiant, icon=":material/account_circle:"),
    ):
        nom = f" : {compte.identifiant}" if compte.role == Role.CLIENT else ""
        st.caption(f"Compte {compte.role}{nom}")  # sur un téléphone, la barre cache le nom
        st.page_link(MON_COMPTE, label="Mon compte", icon=":material/badge:")
        st.page_link(CONNEXION, label="Changer de compte", icon=":material/switch_account:")
        if st.button("Se déconnecter", icon=":material/logout:"):
            fermer_session()


def fermer_session() -> None:
    st.session_state.clear()
    st.switch_page(CONNEXION)


def entete(titre: str, resume: str, agents: list[Agent]) -> None:
    """Barre du haut, puis titre de la page avec ses agents en 3D."""
    ouvrir_page(titre)
    decor.enseigne(titre, resume, agents)


# --- Comptes ---


def compte_ouvert() -> Compte | None:
    """Compte connecté dans cet onglet, ou None.

    La session garde seulement son identifiant et le sceau de son mot de passe : le rôle est
    relu dans la base à chaque fois. Un mot de passe changé ailleurs ferme donc cet onglet.
    """
    compte_id = st.session_state.get("compte_id")
    sceau = st.session_state.get("sceau")
    if sceau is None or sceau.valeur != lire_sceau(compte_id):
        return None
    compte = lire_ligne(
        "SELECT id, identifiant, role, client_id FROM comptes WHERE id = ?", compte_id
    )
    return compte and Compte(**compte)


def lire_sceau(compte_id: str | None) -> str | None:
    """Ce qui change avec le mot de passe, sans rien en dire : le sel tiré au hasard.

    Nul pour un client de la démonstration, qui n'a pas de mot de passe.
    """
    ligne = lire_ligne("SELECT substr(mot_de_passe, 1, 32) FROM comptes WHERE id = ?", compte_id)
    return ligne and ligne[0]


def ouvrir_session(compte: Compte, scenario: str | None = None) -> None:
    """Connecte ce compte dans cet onglet et ouvre sa page.

    Tout est effacé avant : le compte suivant ne voit rien du précédent. Si un double clic
    coupe la page au milieu, personne n'est connecté.
    """
    st.session_state.clear()
    st.session_state.scenario = scenario
    st.session_state.sceau = SimpleNamespace(valeur=lire_sceau(compte.id))
    st.session_state.compte_id = compte.id
    st.switch_page(ARRIVEES[compte.role])


def montrer_le_code(code: str) -> bool:
    """Affiche un nouveau code de secours. Renvoie True quand la personne l'a noté."""
    decor.code(code)
    st.markdown(
        "Ce code s'affiche **une seule fois**. Il ouvre votre compte si vous oubliez votre mot"
        " de passe : notez-le et ne le donnez à personne, même à Ora."
    )
    return st.button("J'ai noté mon code", type="primary", key="noter", width="stretch")


def exiger(*roles: Role) -> Compte:
    """Renvoie le compte ouvert, ou arrête la page ici si son rôle ne convient pas."""
    compte = compte_ouvert()
    if compte and compte.role in roles:
        return compte
    with st.container(key="panneau_acces"):
        st.subheader(f"Page réservée {' et '.join(RESERVEE[role] for role in roles)}")
        if compte:
            st.markdown(coller(f"Vous utilisez le compte « {compte.identifiant} », qui n'y a pas droit."))
        st.page_link(
            CONNEXION,
            label="Changer de compte" if compte else "Se connecter",
            icon=":material/login:",
        )
    if Role.CLIENT in roles:
        st.markdown("Ou jouez un client fictif de la démonstration, sans mot de passe :")
        choisir_un_client()
    st.stop()


def choisir_un_client() -> None:
    """Les clients fictifs de la démonstration, en un clic. Jamais un membre de l'équipe.

    `page.css` en fait trois volets, qui se retournent pour montrer chaque client.
    """
    colonnes = st.columns(len(CLIENTS_DEMO), gap="small")
    for colonne, (scenario, (nom, resume, suite)) in zip(colonnes, CLIENTS_DEMO.items(), strict=True):
        with colonne.container(key=f"volet_{scenario}"):
            st.subheader(nom, anchor=False)
            st.markdown(coller(f"{resume[0].upper()}{resume[1:]}."))
            st.caption(coller(suite))
            if st.button(f"Jouer {nom}", key=f"jouer_{scenario}", width="stretch"):
                ouvrir_session(orchestrateur().essayer(nom), scenario)


# --- Base ---


def orchestrateur() -> Orchestrateur:
    """Une connexion par exécution de page, car SQLite refuse de changer de thread."""
    return Orchestrateur(connecter(config.CHEMIN_DB))


def lire(sql: str, *valeurs) -> list[sqlite3.Row]:
    """Lit la base pour l'affichage, en lecture seule.

    Sans la passerelle : elle journalise chaque lecture, et une page rafraîchie
    toutes les 2 secondes remplirait un journal qui ne s'efface pas.
    """
    with closing(connecter(config.CHEMIN_DB, lecture_seule=True)) as conn:
        return conn.execute(sql, valeurs).fetchall()


def lire_ligne(sql: str, *valeurs) -> sqlite3.Row | None:
    return next(iter(lire(sql, *valeurs)), None)


def dt(millimes: int) -> str:
    """900_000 donne « 900 DT »."""
    dinars, reste = divmod(millimes, 1000)
    decimales = f",{reste:03d}" if reste else ""
    return f"{dinars:,}".replace(",", "\u202f") + f"{decimales} DT"


def coller(texte: str) -> str:
    """Espaces insécables : un « ? » ou un « DT » ne passe jamais seul à la ligne."""
    return re.sub(r" (?=[?!:;»]|DT\b)|(?<=«) ", "\u00a0", texte)


def date_heure(iso: str) -> str:
    return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M")


def badge_source(source: str | None) -> None:
    """Dit honnêtement quand une réponse ne vient pas du modèle principal."""
    if source == "secours":
        st.badge("mode secours", icon=":material/sync_problem:", color="orange")
    elif source == "enregistre":
        st.badge("réponse enregistrée", icon=":material/save:", color="gray")


def recommandations() -> list[sqlite3.Row]:
    """Conseils de Business Strategy, du plus récent au plus ancien, avec leur validation."""
    return lire(
        "SELECT r.*, v.id AS validation_id, e.contenu ->> 'source' AS source,"
        " e.contenu ->> 'version' AS version, b.contenu ->> 'raison' AS raison,"
        " r.statut = 'proposee' AND v.id IS NOT NULL AND v.decision IS NULL AS a_valider"
        " FROM recommandations r"
        " LEFT JOIN validations v ON v.type = 'script' AND v.element_id = r.id"
        " LEFT JOIN evenements e ON e.type = 'reponse_strategy'"
        " AND e.contenu ->> 'recommandation_id' = r.id"
        " LEFT JOIN evenements b ON b.type = 'bloquer_recommandation'"
        " AND b.contenu ->> 'recommandation_id' = r.id"
        " ORDER BY r.creee_le DESC, r.rowid DESC"
    )


def badge_recommandation(r: sqlite3.Row) -> None:
    statut = "a_valider" if r["a_valider"] else r["statut"]
    libelle, couleur = STATUTS_RECOMMANDATION[statut]
    st.badge(libelle, color=couleur)
    if r["raison"]:
        st.caption(f"Raison : {r['raison']}.")


def detail_recommandation(r: sqlite3.Row) -> None:
    # Datée : le constat peut devenir faux dès que le script change.
    version = f", avec la version {r['version']} du script" if r["version"] else ""
    st.caption(f"Le {date_heure(r['creee_le'])}{version}.")
    for titre, champ in CHAMPS_RECOMMANDATION:
        with st.container(gap=None):
            st.caption(titre)
            st.text(r[champ])  # texte d'un modèle : jamais en Markdown
    with st.container(horizontal=True, vertical_alignment="center"):
        decor.ecouter(Agent.STRATEGY, f"{r['constat']} {r['proposition']}", f"conseil_{r['id']}")
        badge_source(r["source"])


def badge_statut(statut: str) -> None:
    libelle, couleur = STATUTS[statut]
    st.badge(libelle, color=couleur)
