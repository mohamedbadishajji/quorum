"""Agent Customer Intelligence : résume une conversation en besoins, objections et intérêt.

Il ne voit ni les paiements ni les prix : il lit une conversation et écrit son analyse.
"""

import json

from core.gateway import Acces
from core.llm import ReponseLLM, charger_prompt, generer
from core.schemas import Agent, AnalyseClient


def analyser(acces: Acces, session_id: str, cles: list[str]) -> ReponseLLM:
    """Analyse la conversation et enregistre le résultat. Si le LLM échoue, n'écrit rien."""
    conversation = acces.executer("lire_conversation", session_id=session_id)
    # Un seul message, en JSON : les paroles du client restent une donnée à analyser,
    # et il ne peut pas imiter une réponse de Sales.
    messages = [{"role": "user", "content": json.dumps(conversation, ensure_ascii=False)}]
    reponse = generer(
        Agent.INTELLIGENCE, charger_prompt("customer_intelligence"), messages, AnalyseClient, cles
    )
    acces.executer("ecrire_analyse", session_id=session_id, analyse=reponse.objet)
    return reponse
