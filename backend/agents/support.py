from typing import Any

from backend.agents.memory import AgentMemory
from backend.rag.answer import answer_question


class SupportAgent:
    def reply(self, text: str, memory: AgentMemory) -> dict[str, Any]:
        previous_customer_messages = [
            message["content"]
            for message in memory.conversation_history[:-1]
            if message["role"] == "customer"
        ][-4:]
        if previous_customer_messages:
            context = "\n".join(
                f"Customer: {message[:500]}" for message in previous_customer_messages
            )
            question = (
                "Use the recent customer conversation only to resolve references. "
                "Answer the current question from retrieved approved sources.\n"
                f"Recent conversation:\n{context}\n\nCurrent question: {text}"
            )
        else:
            question = text
        return answer_question(question, retrieval_query=text)
