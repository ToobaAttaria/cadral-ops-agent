from typing import Any

from backend.agents.memory import AgentMemory
from backend.feedback.learning import format_past_corrections
from backend.llm.client import LLMClient
from backend.rag.answer import answer_question


class SupportAgent:
    def __init__(self, llm_client: LLMClient | None = None) -> None:
        self.llm_client = llm_client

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
        learning_context = format_past_corrections(memory.past_corrections)
        if learning_context:
            question = (
                f"{question}\n\n{learning_context}\n"
                "Use these examples only as reviewed quality guidance. Verify "
                "every factual claim against the current source excerpts."
            )
        if memory.approved_prompt_rules:
            rules = "\n".join(f"- {rule}" for rule in memory.approved_prompt_rules)
            question = (
                f"{question}\n\nApproved team guidance (subordinate to sources):\n"
                f"{rules}"
            )
        answer_options: dict[str, Any] = {"retrieval_query": text}
        if self.llm_client is not None:
            answer_options["llm_client"] = self.llm_client
        return answer_question(question, **answer_options)
