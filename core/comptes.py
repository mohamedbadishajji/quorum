"""Comptes : inscription, connexion et mots de passe.

Un compte a un pseudonyme et un mot de passe, sans e-mail ni téléphone. La base garde
seulement une empreinte du mot de passe, impossible à relire. Le journal, qui ne s'efface
pas, garde l'identifiant technique du compte et jamais le pseudonyme.

L'inscription crée toujours un client. Les comptes du conseiller et du responsable existent
dès la création de la base ; leurs mots de passe viennent de `.env`. Aucun agent et aucune
page ne peut en créer un autre, ni changer un rôle.
"""

import hashlib
import hmac
import re
import secrets
import sqlite3
import unicodedata

from core import config
from core.equipe import EQUIPE
from core.gateway import Acces, OperationInvalide
from core.schemas import Compte, Role

# Réglages conseillés par l'OWASP. Le calcul est lent exprès, pour ralentir une attaque.
COUT = {"n": 2**14, "r": 8, "p": 5}

# Lettres latines, chiffres et tirets : rien qui puisse servir de mise en forme à l'écran.
# Au moins une lettre : un numéro de téléphone n'est pas un pseudonyme.
# Le navigateur utilise le même motif sur la page Inscription (`core/decor/portail.js`).
PSEUDONYME = re.compile(r"(?=.*[A-Za-zÀ-ÖØ-öø-ÿ])[0-9A-Za-zÀ-ÖØ-öø-ÿ-]{3,20}")
# Un client qui s'appellerait « Aegis » pourrait tromper le conseiller qui lit sa demande.
_RESERVES = {nom.casefold() for nom in (*Role, *(m.nom for m in EQUIPE.values()), "Quorum")}
_TROP_CONNUS = {
    "12345678", "123456789", "1234567890", "password", "password1", "motdepasse", "motdepasse1",
    "azertyui", "azertyuiop", "qwertyui", "qwertyuiop", "azerty123", "qwerty123",
}  # fmt: skip

ECHEC = (
    "Pseudonyme ou mot de passe incorrect."
    f" Après {config.MAX_ECHECS} échecs, un compte est bloqué"
    f" {config.DUREE_BLOCAGE.seconds // 60} minutes."
)


ANCIEN_FAUX = (
    "Ce n'est pas votre mot de passe actuel."
    f" Après {config.MAX_ECHECS} échecs, un compte est bloqué"
    f" {config.DUREE_BLOCAGE.seconds // 60} minutes."
)


class SaisieRefusee(Exception):
    """Le message explique à la personne ce qu'elle doit changer, et `champ` dit où."""

    def __init__(self, message: str, champ: str = "identifiant"):
        super().__init__(message)
        self.champ = champ  # "identifiant", "mot_de_passe" ou "ancien"


def inscrire(acces: Acces, identifiant: str, mot_de_passe: str) -> Compte:
    """Crée un compte client. Le rôle ne se choisit pas."""
    identifiant = _nettoyer(identifiant)
    if "@" in identifiant:
        raise SaisieRefusee("N'écrivez pas votre adresse e-mail : inventez un pseudonyme.")
    if identifiant and set(identifiant) <= set("0123456789-"):
        raise SaisieRefusee("Ajoutez au moins une lettre : un numéro n'est pas accepté.")
    if not PSEUDONYME.fullmatch(identifiant):
        raise SaisieRefusee(
            "Choisissez un pseudonyme de 3 à 20 caractères : lettres, chiffres et tirets."
        )
    if refus := _refus(mot_de_passe, identifiant):
        raise SaisieRefusee(refus, "mot_de_passe")
    try:
        if identifiant.casefold() in _RESERVES:
            raise OperationInvalide("pseudonyme réservé")
        return acces.executer(
            "creer_compte", identifiant=identifiant, empreinte=_hacher(mot_de_passe)
        )
    except OperationInvalide as erreur:
        raise SaisieRefusee("Ce pseudonyme est déjà pris.") from erreur


def connecter(acces: Acces, identifiant: str, mot_de_passe: str) -> Compte | None:
    """Renvoie le compte, ou None sans dire pourquoi.

    Un pseudonyme inconnu demande le même calcul qu'un mauvais mot de passe : ni la réponse
    ni sa durée ne disent si un compte existe.
    """
    trouve = acces.executer("chercher_compte", identifiant=_nettoyer(identifiant)) or {}
    enregistre = trouve.pop("mot_de_passe", None)
    juste = _verifier(mot_de_passe, enregistre)
    accepte = acces.executer("noter_connexion", compte_id=trouve.get("id"), juste=juste)
    return Compte(**trouve) if accepte else None


def changer(acces: Acces, compte: Compte, ancien: str, nouveau: str) -> None:
    """Change le mot de passe d'un client, qui doit écrire l'ancien.

    Un ancien mot de passe faux compte comme un échec de connexion : une session laissée
    ouverte ne permet pas de le deviner.
    """
    if refus := _refus(nouveau, compte.identifiant):
        raise SaisieRefusee(refus, "mot_de_passe")
    if nouveau == ancien:
        raise SaisieRefusee("Choisissez un mot de passe différent de l'actuel.", "mot_de_passe")
    if connecter(acces, compte.identifiant, ancien) != compte:
        raise SaisieRefusee(ANCIEN_FAUX, "ancien")
    acces.executer("changer_mot_de_passe", compte_id=compte.id, empreinte=_hacher(nouveau))


def exemple_d_empreinte() -> str:
    """Vraie empreinte d'un mot de passe au hasard, aussitôt oublié. Pour la page Inscription."""
    return _hacher(secrets.token_hex(8)).partition("$")[2]


def preparer_equipe(conn: sqlite3.Connection) -> None:
    """Applique les mots de passe de `.env` aux comptes du conseiller et du responsable.

    Sans la passerelle, et c'est voulu : aucun agent n'a ce droit. Un mot de passe inchangé
    ne touche à rien, donc relancer l'application ne débloque pas un compte.
    """
    fermes = equipe_fermee()
    for role, mot_de_passe in config.MOTS_DE_PASSE.items():
        ligne = conn.execute("SELECT mot_de_passe FROM comptes WHERE id = ?", (role,)).fetchone()
        if role not in fermes and _verifier(mot_de_passe, ligne[0]):
            continue
        empreinte = None if role in fermes else _hacher(mot_de_passe)
        with conn:
            conn.execute(
                "UPDATE comptes SET mot_de_passe = ?, echecs = 0, bloque_jusqu_a = NULL"
                " WHERE id = ?",
                (empreinte, role),
            )


def equipe_fermee() -> list[Role]:
    """Rôles sans mot de passe utilisable dans `.env` : personne ne peut s'y connecter."""
    return [role for role, secret in config.MOTS_DE_PASSE.items() if _refus(secret, role)]


def _nettoyer(identifiant: str) -> str:
    # « é » peut s'écrire de deux façons selon le clavier.
    return unicodedata.normalize("NFC", identifiant).strip()


def _refus(mot_de_passe: str, identifiant: str) -> str | None:
    """Ce qui ne va pas, sans jamais répéter le mot de passe."""
    simple = mot_de_passe.casefold()
    if len(mot_de_passe) < config.MOT_DE_PASSE_MIN:
        return f"Choisissez un mot de passe de {config.MOT_DE_PASSE_MIN} caractères au minimum."
    if len(mot_de_passe) > config.MOT_DE_PASSE_MAX:
        return f"Choisissez un mot de passe de {config.MOT_DE_PASSE_MAX} caractères au maximum."
    if simple == identifiant.casefold():
        return "Choisissez un mot de passe différent du pseudonyme."
    if len(set(simple)) == 1 or simple in _TROP_CONNUS:
        return "Choisissez un mot de passe moins facile à deviner."
    return None


def _hacher(mot_de_passe: str) -> str:
    sel = secrets.token_bytes(16)
    return f"{sel.hex()}${_empreinte(mot_de_passe, sel).hex()}"


def _verifier(mot_de_passe: str, enregistre: str | None) -> bool:
    """Fait le calcul même sans empreinte à comparer, pour prendre toujours le même temps."""
    sel, _, attendu = (enregistre or f"{'00' * 16}$").partition("$")
    calcule = _empreinte(mot_de_passe, bytes.fromhex(sel)).hex()
    return hmac.compare_digest(calcule, attendu)


def _empreinte(mot_de_passe: str, sel: bytes) -> bytes:
    texte = unicodedata.normalize("NFC", mot_de_passe).encode("utf-8", "surrogatepass")
    return hashlib.scrypt(texte, salt=sel, **COUT)
