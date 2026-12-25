"""Accueil de l'application.

    .venv\\Scripts\\streamlit run app.py
"""

import streamlit as st

from core import config, ui

AGENTS = """\
| Agent | Rôle |
|---|---|
| Sales | Discute avec le client et propose une formation |
| Customer Intelligence | Repère les besoins, les objections et l'intérêt |
| Security & Fraud | Filtre les messages, autorise ou bloque chaque paiement |
| Payment | Exécute le paiement simulé, seulement s'il est autorisé |
| Financial Analyst | Calcule les indicateurs, sans modèle de langage |
| Business Strategy | Propose une amélioration du script de vente |
"""

LIMITES = """\
- Les paiements, les clients et les chiffres sont simulés.
- Un modèle de langage peut mal comprendre un client ou mal classer une objection.
- Le filtre peut laisser passer une attaque nouvelle. C'est pourquoi le code vérifie aussi
  les droits des agents et les montants.
- Un humain valide les paiements sensibles et les changements du script de vente.
"""

ui.entete("The Autonomous FinTech Team")
st.markdown(
    "Six agents IA vendent des formations, du premier message au paiement simulé."
    " Les agents proposent, le code et un humain décident."
)
if config.MODE_LLM == "enregistre":
    st.info(
        "Mode sans internet : les agents utilisent des réponses enregistrées.",
        icon=":material/cloud_off:",
    )
else:
    st.info(
        "Mode réel : les agents appellent Gemini et Groq. Un badge signale chaque réponse"
        " du mode secours.",
        icon=":material/cloud_done:",
    )
equipe, limites = st.columns([3, 2], gap="large")
with equipe:
    st.subheader("L'équipe")
    st.markdown(AGENTS)
with limites:
    st.subheader("Limites du prototype")
    st.markdown(LIMITES)
