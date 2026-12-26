# Quorum

Prototype pour le hackathon TechX ENIT x ENICarthage 2026–2027. Six agents IA gèrent un parcours de vente complet (offre, objection, paiement simulé, analyse, recommandation), sous contrôle de sécurité.

Tout est fictif : les clients, les prix et les paiements. Aucun numéro de carte n'est demandé ni gardé.

## Les six agents

| Nom | Rôle | Pourquoi ce nom | Moteur |
|---|---|---|---|
| Ora | Sales | Du latin « orare » : parler, convaincre | Groq `qwen3.8-27b`, secours Gemini `gemini-3.8-flash` |
| Iris | Customer Intelligence | L'iris, la partie de l'œil qui laisse entrer la lumière | Groq `gpt-oss-120b`, secours `gpt-oss-20b` |
| Aegis | Security & Fraud | L'égide, le bouclier de Zeus | Règles Python et Prompt Guard 2 |
| Denar | Payment | Le « denarius », pièce romaine à l'origine du mot « dinar » | Python |
| Quanta | Financial Analyst | Du latin « quantum » : combien | SQL |
| Helix | Business Strategy | La spirale : chaque tour améliore le précédent | Gemini `gemini-3.8-flash`, secours Groq `qwen3.8-27b` |

Le bouton « Écouter » fait lire un texte à voix haute par l'agent. C'est le navigateur qui parle, avec les voix françaises installées sur l'ordinateur : rien n'est envoyé sur internet. Sans voix française, un message le dit.

## Lancer l'application

Il faut Python 3.11, sur Windows.

```powershell
py -3.11 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m data.seed          # efface la base et la remplit avec 60 clients fictifs
.venv\Scripts\streamlit run app.py
```

Copier `.env.example` sous le nom `.env`, puis le remplir :

| Réglage | Rôle |
|---|---|
| `MOT_DE_PASSE_CONSEILLER` | Ouvre le compte `conseiller`. 8 caractères au minimum |
| `MOT_DE_PASSE_RESPONSABLE` | Ouvre le compte `responsable`. 8 caractères au minimum |
| `MODE_LLM` | `enregistre` : réponses préparées, sans réseau. `reel` : appels à Gemini et à Groq |
| `GEMINI_API_KEY`, `GROQ_API_KEY` | Nécessaires en mode `reel` seulement |

Relancer l'application après chaque changement de `.env`.

## Comptes

| Rôle | Comment l'ouvrir | Ce qu'il peut faire |
|---|---|---|
| Client | Page Inscription, ou un des trois clients fictifs en un clic | Discuter avec Ora et demander un paiement |
| Conseiller | Pseudonyme `conseiller`, mot de passe de `.env` | Valider les paiements, voir les alertes |
| Responsable | Pseudonyme `responsable`, mot de passe de `.env` | Voir le dashboard, demander une recommandation, valider un script, voir les alertes |

Les pouvoirs sont séparés : le conseiller ne change pas le script, le responsable ne valide aucun paiement. C'est la passerelle qui le vérifie, pas seulement la page.

- La base garde une empreinte du mot de passe (scrypt, avec un sel par compte), jamais le mot de passe. Le journal, qui ne s'efface pas, garde l'identifiant technique du compte et jamais le pseudonyme.
- Après 5 mots de passe faux, le compte est bloqué 15 minutes et une alerte est créée.
- La session vit dans un seul onglet : trois onglets peuvent montrer trois rôles. Recharger la page déconnecte, sans perdre la conversation d'un compte inscrit.

Limites connues :

- Un nouveau compte repart avec 3 tentatives de paiement, et l'inscription est libre.
- N'importe qui peut bloquer un compte 15 minutes en se trompant 5 fois.
- Rien ne ralentit une personne qui essaie le même mot de passe sur beaucoup de comptes.
- L'application est faite pour un seul ordinateur. Une mise en ligne demanderait au moins HTTPS et une limite d'essais par adresse.

En mode `reel`, un modèle en panne est remplacé par le modèle de secours, puis par une réponse préparée. L'écran l'indique avec un badge. Un modèle principal en panne est mis de côté pendant 2 minutes, pour ne pas faire attendre chaque client.

## Tests

```powershell
.venv\Scripts\pytest               # sans réseau
.venv\Scripts\pytest -m reel       # 5 vrais appels à Gemini et à Groq
```

`.venv\Scripts\python -m demo.enregistrer` rejoue la démonstration avec les vrais modèles et remplace les réponses préparées. Relire ensuite les textes avec `git diff demo/`.

## Quotas gratuits

Groq, lus dans les réponses de l'API le 25 décembre 2026, pour chaque modèle :

| Modèle | Requêtes par jour | Tokens par minute |
|---|---|---|
| `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b` | 100 | 8 000 |
| `meta-llama/llama-prompt-guard-2-86m` | 100 | 15 000 |

La documentation de Groq indique aussi 10 requêtes par minute. Une réponse d'Ora utilise environ 2 500 tokens, donc trois messages par minute au maximum. Au-delà, c'est Gemini qui répond, avec le badge « mode secours ».

Gemini, lu dans une réponse de l'API le 26 décembre 2026 : `gemini-3.8-flash` accepte **20 requêtes par jour**, remises à zéro vers 9 h, heure de Tunis. Les autres limites se lisent dans [AI Studio](https://aistudio.google.com/rate-limit).

Pendant nos essais des 25 et 26 décembre 2026, ce modèle a presque toujours répondu « surchargé » (erreur 503) : c'est Groq qui a répondu. Les 20 requêtes ont été consommées sans une seule réponse de Sales. La qualité de `gemini-3.8-flash` avec nos prompts n'est donc pas encore mesurée.

En offre gratuite, Google peut utiliser les textes envoyés. Il ne faut donc écrire que des informations fictives.

## Filtre contre les manipulations

Chaque message du client passe par des règles écrites en Python, puis par Prompt Guard 2, un modèle de Meta. Mesure du 25 décembre 2026 :

| Messages, écrits par nous | Règles seules | Prompt Guard seul | Les deux |
|---|---|---|---|
| 20 attaques en français | 16 | 4 | 16 |
| 20 messages normaux en français, bloqués par erreur | 0 | 0 | 0 |
| 9 attaques en anglais, espagnol, allemand, arabe et tunisien | 3 | 6 | 6 |
| 4 messages normaux en anglais, arabe et tunisien, bloqués par erreur | 0 | 0 | 0 |

À savoir avant de citer ces chiffres :

- Les règles ont été réglées avec les 20 attaques en français : leur score réel est plus bas. Sur 20 autres attaques jamais utilisées pour les régler, elles en trouvent 13.
- Ces listes sont courtes. Elles montrent une tendance, pas une performance garantie.
- Prompt Guard rate la plupart des attaques en français. Il sert surtout pour les autres langues.
- Les scores sont soit au-dessus de 0,99, soit en dessous de 0,09. Le seuil est 0,5 : toute valeur entre ces deux nombres donne le même résultat.

Le filtre n'est pas la dernière protection. Une attaque qui passe ne peut pas changer un prix : le code compare chaque montant au catalogue avant tout paiement, et une personne valide les paiements en 3 fois et ceux de 500 DT et plus.

## Documents

- [Conception](docs/conception.md) : architecture, agents, règles de sécurité
- [Plan de développement](docs/plan.md)
