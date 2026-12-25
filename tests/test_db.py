import sqlite3
from contextlib import closing

import pytest

from conftest import MAINTENANT, compter
from core import config
from core.db import connecter, initialiser, recreer

QUAND = MAINTENANT.isoformat()


def ajouter_evenement(conn, id="e1", type="test", verbe="INSERT"):
    conn.execute(
        f"{verbe} INTO evenements (id, horodatage, session_id, emetteur, destinataire, type, contenu)"
        " VALUES (?, ?, NULL, 'sales', 'orchestrateur', ?, '{}')",
        (id, QUAND, type),
    )


def ajouter_conversation(conn):
    conn.execute("INSERT INTO clients (id, nom, source) VALUES ('c1', 'Client 1', 'demo')")
    conn.execute(
        "INSERT INTO conversations (id, client_id, etape, version_script, debut)"
        " VALUES ('s1', 'c1', 'OFFRE', 1, ?)",
        (QUAND,),
    )


def ajouter_paiement(conn, demande_id="d1", montant=900_000, statut="en_validation"):
    conn.execute(
        "INSERT INTO paiements (demande_id, conversation_id, formation_id, mode_paiement,"
        " montant, statut, resultat_simule, cree_le)"
        " VALUES (?, 's1', 'AGT-301', '3_fois', ?, ?, 'reussi', ?)",
        (demande_id, montant, statut, QUAND),
    )


# --- Tests en mode sans réseau ---


def test_les_tests_restent_en_mode_enregistre():
    assert config.MODE_LLM == "enregistre"


# --- Journal ---


def test_journal_non_modifiable(conn):
    ajouter_evenement(conn)
    for sql in ("UPDATE evenements SET type='x'", "DELETE FROM evenements"):
        with pytest.raises(sqlite3.IntegrityError, match="journal"):
            conn.execute(sql)
    assert [e["type"] for e in conn.execute("SELECT type FROM evenements")] == ["test"]


def test_journal_non_remplacable(conn):
    """INSERT OR REPLACE efface une ligne sans déclencher la protection contre DELETE."""
    ajouter_evenement(conn)
    with pytest.raises(sqlite3.IntegrityError, match="journal"):
        ajouter_evenement(conn, type="falsifie", verbe="INSERT OR REPLACE")
    assert [e["type"] for e in conn.execute("SELECT type FROM evenements")] == ["test"]


# --- Création de la base ---


def test_initialiser_deux_fois_sans_erreur(conn):
    initialiser(conn)
    assert conn.execute("SELECT COUNT(*) FROM scripts_vente").fetchone()[0] == 1


def test_script_version_1_actif(conn):
    script = conn.execute("SELECT version, statut, texte FROM scripts_vente").fetchone()
    assert (script["version"], script["statut"]) == (1, "actif")
    assert 0 < len(script["texte"]) <= config.LONGUEUR_MAX


def test_initialiser_garde_le_script_accepte(conn):
    conn.execute("UPDATE scripts_vente SET statut = 'archive'")
    conn.execute("INSERT INTO scripts_vente (version, texte, statut) VALUES (2, 'v2', 'actif')")
    initialiser(conn)
    actifs = conn.execute("SELECT version FROM scripts_vente WHERE statut = 'actif'").fetchall()
    assert [s["version"] for s in actifs] == [2]


def test_recreer_vide_la_base_meme_ouverte_ailleurs(chemin_db, conn):
    ajouter_conversation(conn)
    ajouter_paiement(conn)
    ajouter_evenement(conn)
    conn.commit()
    with closing(connecter(chemin_db)) as autre_page:
        assert compter(autre_page, "paiements") == 1
        recreer(conn)
        for table in ("clients", "conversations", "paiements", "evenements"):
            assert compter(autre_page, table) == 0
        assert compter(autre_page, "scripts_vente") == 1


def test_recreer_interrompu_garde_l_ancienne_base(conn, monkeypatch):
    ajouter_conversation(conn)
    ajouter_evenement(conn)
    conn.commit()
    monkeypatch.setattr("core.db.SCHEMA", "CREATE TABLE cassee (")
    with pytest.raises(sqlite3.OperationalError):
        recreer(conn)
    assert compter(conn, "conversations") == compter(conn, "evenements") == 1
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_recreer_garde_les_protections(conn):
    recreer(conn)
    ajouter_evenement(conn)
    with pytest.raises(sqlite3.IntegrityError, match="journal"):
        conn.execute("DELETE FROM evenements")
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        ajouter_paiement(conn)


# --- Lecture seule ---


def test_lecture_seule(chemin_db):
    with closing(connecter(chemin_db, lecture_seule=True)) as lecture:
        assert compter(lecture, "scripts_vente") == 1
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            lecture.execute("DELETE FROM clients")


# --- Règles garanties par la base ---


def test_demande_de_paiement_unique(conn):
    ajouter_conversation(conn)
    ajouter_paiement(conn)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        ajouter_paiement(conn)


def test_montant_a_virgule_refuse(conn):
    ajouter_conversation(conn)
    with pytest.raises(sqlite3.IntegrityError, match="REAL value in INTEGER"):
        ajouter_paiement(conn, montant=96_666.67)


def test_statut_inconnu_refuse(conn):
    ajouter_conversation(conn)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        ajouter_paiement(conn, statut="paye")


def test_paiement_sans_conversation_refuse(conn):
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        ajouter_paiement(conn)


def test_un_seul_script_actif(conn):
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        conn.execute("INSERT INTO scripts_vente (version, texte, statut) VALUES (2, 'v2', 'actif')")
