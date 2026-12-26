"""Base SQLite : 14 tables et un journal qu'on ne peut que compléter.

Les tables sont en mode STRICT : une colonne INTEGER refuse un montant à virgule.
Les dates sont enregistrées au format ISO (2027-01-15T10:00:00).
Les agents n'utilisent pas ce module : ils passent par `core/gateway.py`.
"""

import sqlite3
import zlib
from enum import StrEnum
from pathlib import Path

from core.config import CHEMIN_DB
from core.schemas import (
    Etape,
    Interet,
    ModePaiement,
    Regle,
    Role,
    Sentiment,
    StatutPaiement,
)

# La version 1 n'annonce pas le paiement en 3 fois : c'est l'amélioration
# que Business Strategy proposera à partir des objections des clients.
SCRIPT_V1 = """\
1. Accueillir le client et lui demander son objectif.
2. Présenter la formation qui correspond à cet objectif, avec son prix.
3. Répondre à ses questions et à ses objections.
4. Quand il est d'accord, lui proposer de passer au paiement."""


def _parmi(valeurs: type[StrEnum]) -> str:
    """Liste SQL des valeurs permises, tirée des énumérations de `schemas.py`."""
    return "(" + ", ".join(f"'{v}'" for v in valeurs) + ")"


_TABLES = f"""
CREATE TABLE IF NOT EXISTS clients (
    id     TEXT PRIMARY KEY,
    nom    TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('genere', 'demo', 'inscrit'))
) STRICT;

-- cle : pseudonyme sans majuscules, nul pour un compte de démonstration
-- mot_de_passe : sel et empreinte, nul si personne ne peut s'y connecter
CREATE TABLE IF NOT EXISTS comptes (
    id             TEXT PRIMARY KEY,
    identifiant    TEXT NOT NULL,
    cle            TEXT UNIQUE,
    mot_de_passe   TEXT,
    role           TEXT NOT NULL CHECK (role IN {_parmi(Role)}),
    client_id      TEXT UNIQUE REFERENCES clients (id),
    echecs         INTEGER NOT NULL DEFAULT 0,
    bloque_jusqu_a TEXT,
    cree_le        TEXT NOT NULL,
    CHECK ((role = 'client') = (client_id IS NOT NULL))
) STRICT;

CREATE TABLE IF NOT EXISTS scripts_vente (
    version INTEGER PRIMARY KEY,
    texte   TEXT NOT NULL,
    statut  TEXT NOT NULL CHECK (statut IN ('propose', 'actif', 'archive'))
) STRICT;

CREATE UNIQUE INDEX IF NOT EXISTS un_seul_script_actif
    ON scripts_vente (statut) WHERE statut = 'actif';

CREATE TABLE IF NOT EXISTS conversations (
    id             TEXT PRIMARY KEY,
    client_id      TEXT NOT NULL REFERENCES clients (id),
    etape          TEXT NOT NULL CHECK (etape IN {_parmi(Etape)}),
    version_script INTEGER NOT NULL REFERENCES scripts_vente (version),
    scenario       TEXT,  -- client de la démonstration, pour ses réponses préparées
    debut          TEXT NOT NULL,
    fin            TEXT
) STRICT;

CREATE TABLE IF NOT EXISTS messages (
    id              INTEGER PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations (id),
    auteur          TEXT NOT NULL,
    texte           TEXT NOT NULL,
    horodatage      TEXT NOT NULL
) STRICT;

-- besoins, motivations et objections sont des listes JSON
CREATE TABLE IF NOT EXISTS analyses (
    id              INTEGER PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations (id),
    besoins         TEXT NOT NULL CHECK (json_valid(besoins)),
    motivations     TEXT NOT NULL CHECK (json_valid(motivations)),
    objections      TEXT NOT NULL CHECK (json_valid(objections)),
    interet         TEXT NOT NULL CHECK (interet IN {_parmi(Interet)}),
    sentiment       TEXT NOT NULL CHECK (sentiment IN {_parmi(Sentiment)}),
    resume          TEXT NOT NULL,
    horodatage      TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS paiements (
    demande_id      TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations (id),
    formation_id    TEXT NOT NULL,
    mode_paiement   TEXT NOT NULL CHECK (mode_paiement IN {_parmi(ModePaiement)}),
    montant         INTEGER NOT NULL,
    statut          TEXT NOT NULL CHECK (statut IN {_parmi(StatutPaiement)}),
    resultat_simule TEXT NOT NULL CHECK (resultat_simule IN ('reussi', 'refuse', 'en_attente')),
    cree_le         TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS echeances (
    demande_id  TEXT NOT NULL REFERENCES paiements (demande_id),
    numero      INTEGER NOT NULL,
    montant     INTEGER NOT NULL,
    date_prevue TEXT NOT NULL,
    statut      TEXT NOT NULL CHECK (statut IN ('payee', 'planifiee')),
    PRIMARY KEY (demande_id, numero)
) STRICT;

CREATE TABLE IF NOT EXISTS autorisations (
    id         TEXT PRIMARY KEY,
    demande_id TEXT NOT NULL UNIQUE REFERENCES paiements (demande_id),
    client_id  TEXT NOT NULL REFERENCES clients (id),
    montant    INTEGER NOT NULL,
    utilisee   INTEGER NOT NULL DEFAULT 0 CHECK (utilisee IN (0, 1))
) STRICT;

-- numero donne l'ordre exact des événements ; session_id est nul hors conversation
CREATE TABLE IF NOT EXISTS evenements (
    numero       INTEGER PRIMARY KEY,
    id           TEXT NOT NULL UNIQUE,
    horodatage   TEXT NOT NULL,
    session_id   TEXT,
    emetteur     TEXT NOT NULL,
    destinataire TEXT NOT NULL,
    type         TEXT NOT NULL,
    contenu      TEXT NOT NULL CHECK (json_valid(contenu))
) STRICT;

CREATE TRIGGER IF NOT EXISTS evenements_sans_modification
BEFORE UPDATE ON evenements
BEGIN SELECT RAISE(ABORT, 'journal protégé : modification interdite'); END;

CREATE TRIGGER IF NOT EXISTS evenements_sans_suppression
BEFORE DELETE ON evenements
BEGIN SELECT RAISE(ABORT, 'journal protégé : suppression interdite'); END;

-- INSERT OR REPLACE efface l'ancienne ligne sans déclencher BEFORE DELETE
CREATE TRIGGER IF NOT EXISTS evenements_sans_remplacement
BEFORE INSERT ON evenements
WHEN EXISTS (SELECT 1 FROM evenements WHERE id = NEW.id OR numero = NEW.numero)
BEGIN SELECT RAISE(ABORT, 'journal protégé : remplacement interdit'); END;

CREATE TABLE IF NOT EXISTS alertes (
    id           INTEGER PRIMARY KEY,
    regle        TEXT NOT NULL CHECK (regle IN {_parmi(Regle)}),
    gravite      TEXT NOT NULL CHECK (gravite IN ('moyenne', 'haute')),
    evenement_id TEXT NOT NULL REFERENCES evenements (id),
    statut       TEXT NOT NULL DEFAULT 'ouverte' CHECK (statut IN ('ouverte', 'traitee'))
) STRICT;

-- element_id désigne une demande de paiement ou une recommandation, selon le type
CREATE TABLE IF NOT EXISTS validations (
    id          TEXT PRIMARY KEY,
    type        TEXT NOT NULL CHECK (type IN ('paiement', 'script')),
    element_id  TEXT NOT NULL,
    decision    TEXT CHECK (decision IN ('accepte', 'refuse')),
    creee_le    TEXT NOT NULL,
    tranchee_le TEXT,
    tranchee_par TEXT REFERENCES comptes (id),
    UNIQUE (type, element_id)
) STRICT;

CREATE TABLE IF NOT EXISTS recommandations (
    id                       TEXT PRIMARY KEY,
    cible                    TEXT NOT NULL CHECK (cible IN ('script', 'offre', 'parcours')),
    constat                  TEXT NOT NULL,
    proposition              TEXT NOT NULL,
    indicateur_justificatif  TEXT NOT NULL,
    script_propose           TEXT,
    statut                   TEXT NOT NULL
        CHECK (statut IN ('proposee', 'acceptee', 'refusee', 'bloquee')),
    creee_le                 TEXT NOT NULL
) STRICT;
"""

# empreinte : du code de secours d'un client. Pour l'équipe, que `.env` dépanne, du mot de
# passe de `.env` déjà appliqué : voir `comptes.preparer_equipe`.
_SECOURS = """
CREATE TABLE IF NOT EXISTS secours (
    compte_id      TEXT PRIMARY KEY REFERENCES comptes (id),
    empreinte      TEXT NOT NULL,
    echecs         INTEGER NOT NULL DEFAULT 0,
    bloque_jusqu_a TEXT,
    cree_le        TEXT NOT NULL
) STRICT;
"""

SCHEMA = _TABLES + _SECOURS


# Change avec les tables ci-dessus, et s'enregistre dans le fichier : une base plus ancienne
# est reconnue au lieu de provoquer une erreur au milieu d'une page.
def _version(schema: str) -> int:
    return zlib.crc32(schema.encode()) & 0x7FFFFFFF


VERSION = _version(SCHEMA)
VERSION_SANS_SECOURS = _version(_TABLES)  # il lui manque seulement une table


class BaseAncienne(Exception):
    """La base a été créée avec d'autres tables."""


def connecter(chemin: str | Path = CHEMIN_DB, lecture_seule: bool = False) -> sqlite3.Connection:
    """Ouvre la base. En lecture seule, SQLite lui-même refuse toute écriture."""
    mode = "ro" if lecture_seule else "rwc"
    conn = sqlite3.connect(f"{Path(chemin).resolve().as_uri()}?mode={mode}", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def initialiser(conn: sqlite3.Connection) -> None:
    """Crée les tables d'une base vide. Sans effet sur une base déjà prête."""
    if not conn.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0]:
        _creer(conn)
        return
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version == VERSION_SANS_SECOURS:  # complétée, sans rien effacer
        with conn:
            conn.executescript(f"BEGIN IMMEDIATE;{_SECOURS}PRAGMA user_version = {VERSION};")
    elif version != VERSION:
        raise BaseAncienne("base d'une version plus ancienne : lancer python -m data.seed")


def recreer(conn: sqlite3.Connection) -> None:
    """Efface toutes les données, journal compris, et repart d'une base neuve.

    Les tables sont supprimées, pas le fichier : Windows le verrouille
    quand Streamlit est ouvert. Tout se passe dans une seule transaction :
    une erreur laisse l'ancienne base entière, et une page ouverte ailleurs
    ne voit jamais une base sans tables.
    """
    conn.commit()  # le PRAGMA suivant est ignoré pendant une transaction
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        _creer(conn, "".join(f'DROP TABLE IF EXISTS "{table["name"]}";' for table in tables))
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def _creer(conn: sqlite3.Connection, suppressions: str = "") -> None:
    with conn:
        conn.executescript(
            f"BEGIN IMMEDIATE;{suppressions}{SCHEMA}PRAGMA user_version = {VERSION};"
        )
        conn.execute(
            "INSERT INTO scripts_vente (version, texte, statut)"
            " SELECT 1, ?, 'actif' WHERE NOT EXISTS (SELECT 1 FROM scripts_vente)",
            (SCRIPT_V1,),
        )
        # Sans mot de passe : `core/comptes.py` les ouvre avec ceux de `.env`.
        conn.executemany(
            "INSERT OR IGNORE INTO comptes (id, identifiant, cle, role, cree_le)"
            " VALUES (?1, ?1, ?1, ?1, strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime'))",
            [(role,) for role in Role if role != Role.CLIENT],
        )
