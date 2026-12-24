"""Outils communs à tous les tests."""

import os

# Avant tout import du projet : un .env en mode "reel" ne doit jamais
# provoquer de vrais appels aux modèles pendant les tests.
os.environ["MODE_LLM"] = "enregistre"

from contextlib import closing
from datetime import datetime

import pytest

from core.db import connecter, initialiser

MAINTENANT = datetime(2027, 1, 15, 10, 0)


def compter(conn, table: str, **filtres) -> int:
    """Nombre de lignes d'une table, avec des filtres d'égalité."""
    condition = " AND ".join(f"{colonne} = ?" for colonne in filtres) or "1"
    sql = f"SELECT COUNT(*) FROM {table} WHERE {condition}"
    return conn.execute(sql, tuple(filtres.values())).fetchone()[0]


@pytest.fixture
def chemin_db(tmp_path):
    """Fichier d'une base temporaire déjà initialisée."""
    chemin = tmp_path / "test.db"
    with closing(connecter(chemin)) as c:
        initialiser(c)
    return chemin


@pytest.fixture
def conn(chemin_db):
    """Connexion en écriture à la base temporaire."""
    with closing(connecter(chemin_db)) as c:
        yield c
