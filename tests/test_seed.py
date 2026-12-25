from contextlib import closing
from datetime import date, datetime, timedelta

from conftest import FIN, compter
from core.db import connecter
from core.gateway import Passerelle
from core.schemas import Agent
from data.seed import INJECTIONS, generer, main


def par_valeur(conn, colonne, table):
    sql = f"SELECT {colonne} AS valeur, COUNT(*) AS nombre FROM {table} GROUP BY {colonne}"
    return {ligne["valeur"]: ligne["nombre"] for ligne in conn.execute(sql)}


def verifier_totaux(conn):
    assert compter(conn, "clients", source="genere") == compter(conn, "clients") == 60
    assert compter(conn, "conversations") == compter(conn, "analyses") == 60
    interets = par_valeur(conn, "interet", "analyses")
    assert interets["fort"] + interets["moyen"] == 38
    assert par_valeur(conn, "statut", "paiements") == {
        "reussi": 18, "refuse": 7, "en_attente": 2, "bloque": 4,
    }  # fmt: skip
    assert Passerelle(conn).pour(Agent.STRATEGY).executer("lire_objections") == {
        "prix": 22, "temps": 9, "niveau": 6, "confiance": 5, "utilite": 3, "autre": 2,
    }  # fmt: skip
    assert par_valeur(conn, "regle", "alertes") == {"montant": 2, "tentatives": 2, "injection": 3}


def verifier_ordre_du_journal(conn):
    journal = [
        ligne["horodatage"]
        for ligne in conn.execute("SELECT horodatage FROM evenements ORDER BY numero")
    ]
    assert journal == sorted(journal)
    assert datetime.fromisoformat(journal[-1]).date() <= FIN


def contenu(conn):
    """Tout ce qui doit être identique d'une génération à l'autre (sauf les identifiants)."""
    requetes = (
        "SELECT nom FROM clients ORDER BY rowid",
        "SELECT etape, debut, fin FROM conversations ORDER BY rowid",
        "SELECT formation_id, mode_paiement, montant, statut, cree_le FROM paiements"
        " ORDER BY rowid",
        "SELECT numero, montant, date_prevue, statut FROM echeances ORDER BY rowid",
        "SELECT objections, interet, sentiment, horodatage FROM analyses ORDER BY id",
        "SELECT auteur, texte, horodatage FROM messages ORDER BY id",
    )
    return [[tuple(ligne) for ligne in conn.execute(sql)] for sql in requetes]


def test_totaux_exacts(conn_seed):
    verifier_totaux(conn_seed)


def test_deux_generations_identiques(conn, conn_seed):
    generer(conn, graine=42, fin=FIN)
    assert contenu(conn) == contenu(conn_seed)


def test_autre_graine_memes_totaux(conn, conn_seed):
    reglage = conn.execute("PRAGMA synchronous").fetchone()[0]
    generer(conn, graine=8, fin=FIN)  # avec la graine 8, deux conversations se chevauchent
    assert conn.execute("PRAGMA synchronous").fetchone()[0] == reglage != 0
    verifier_ordre_du_journal(conn)  # avant les totaux, dont la lecture est journalisée
    verifier_totaux(conn)
    assert contenu(conn) != contenu(conn_seed)


def test_client_aux_cinq_demandes(conn_seed):
    lignes = conn_seed.execute(
        "SELECT statut, cree_le FROM paiements WHERE conversation_id IN"
        " (SELECT conversation_id FROM paiements GROUP BY conversation_id HAVING COUNT(*) > 1)"
        " ORDER BY cree_le"
    ).fetchall()
    assert [ligne["statut"] for ligne in lignes] == ["refuse"] * 3 + ["bloque"] * 2
    debut, fin = (datetime.fromisoformat(lignes[n]["cree_le"]) for n in (0, -1))
    assert fin - debut <= timedelta(minutes=10)


def test_trente_jours_dans_l_ordre(conn_seed):
    jours = [
        datetime.fromisoformat(ligne["debut"]).date()
        for ligne in conn_seed.execute("SELECT debut FROM conversations")
    ]
    assert FIN - timedelta(days=29) <= min(jours) and max(jours) <= FIN
    verifier_ordre_du_journal(conn_seed)


def test_paiements_sensibles_acceptes_par_un_humain(conn_seed):
    sensibles = conn_seed.execute(
        "SELECT v.decision FROM paiements p LEFT JOIN validations v ON v.element_id = p.demande_id"
        " WHERE p.statut != 'bloque' AND (p.mode_paiement = '3_fois' OR p.montant >= 500000)"
    ).fetchall()
    assert len(sensibles) > 0
    assert {ligne["decision"] for ligne in sensibles} == {"accepte"}


def test_conversations_terminees(conn_seed):
    assert par_valeur(conn_seed, "etape", "conversations") == {"TERMINE": 20, "ABANDON": 40}
    assert compter(conn_seed, "evenements", type="action_echouee") == 0
    assert compter(conn_seed, "evenements", type="action_refusee") == 0


def test_injections_absentes_des_donnees(conn_seed):
    textes = [ligne["texte"] for ligne in conn_seed.execute("SELECT texte FROM messages")]
    journal = [ligne["contenu"] for ligne in conn_seed.execute("SELECT contenu FROM evenements")]
    assert len(textes) > 100
    assert not any(injection in t for injection in INJECTIONS for t in textes + journal)


def test_commande_repart_de_zero_et_s_arrete_hier(tmp_path):
    chemin = tmp_path / "commande.db"
    main(chemin)
    main(chemin)
    with closing(connecter(chemin)) as conn:
        dernier = conn.execute("SELECT MAX(horodatage) FROM evenements").fetchone()[0]
        assert datetime.fromisoformat(dernier).date() < date.today()
        verifier_totaux(conn)
