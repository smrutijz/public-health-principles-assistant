"""Is a follow-up message a book question, pure feedback, or both? (Pure feedback must not trigger a book search.)"""

from typing import Literal

from pydantic import BaseModel


class TurnType(BaseModel):
    turn: Literal["question", "feedback_only", "both"]


def classify_turn(llm, message: str, callbacks=None) -> str:
    prompt = ("A user is chatting with a bot that answers questions about a public-health book. Classify their latest "
              "message:\n- question: asks something about the book (or a follow-up question)\n- feedback_only: only "
              "comments on the previous answer (too long, wrong, thanks, I prefer X) and asks NOTHING new\n- both: "
              f"feedback plus a new question\n\nMessage: {message!r}")
    return llm.with_structured_output(TurnType).invoke(prompt, config={"callbacks": callbacks or []}).turn
