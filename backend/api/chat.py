import logging
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.agents.memory import ConversationAccessError
from backend.agents.orchestrator import handle_message
from backend.db.database import get_db
from backend.outbox import send_alert


LOGGER = logging.getLogger(__name__)
router = APIRouter()


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel: Literal["web", "webchat", "email"] = "webchat"
    customer_email_or_id: str | None = Field(default=None, max_length=255)
    text: str = Field(min_length=1, max_length=10000)
    conversation_id: str | None = Field(default=None, max_length=36)
    idempotency_key: str | None = Field(default=None, max_length=255)


@router.post("/chat")
def post_chat(
    payload: ChatRequest,
    db: Session = Depends(get_db),
    idempotency_header: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    if (
        payload.idempotency_key
        and idempotency_header
        and payload.idempotency_key != idempotency_header
    ):
        raise HTTPException(
            status_code=422,
            detail="Body and Idempotency-Key header values must match.",
        )
    try:
        return handle_message(
            channel=payload.channel,
            customer_email_or_id=payload.customer_email_or_id,
            text=payload.text,
            conversation_id=payload.conversation_id,
            session=db,
            idempotency_key=payload.idempotency_key or idempotency_header,
        )
    except ConversationAccessError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        LOGGER.error(
            "Chat request failed because of a database error (%s).",
            type(error).__name__,
        )
        send_alert(
            "api_failure",
            {"component": "chat_api", "error_type": type(error).__name__},
            idempotency_key=f"api-failure:{uuid.uuid4()}",
        )
        raise HTTPException(
            status_code=503,
            detail="The chat request could not be saved.",
        ) from error
    except Exception as error:
        LOGGER.error("Chat request failed (%s).", type(error).__name__)
        send_alert(
            "api_failure",
            {"component": "chat_api", "error_type": type(error).__name__},
            idempotency_key=f"api-failure:{uuid.uuid4()}",
        )
        raise HTTPException(
            status_code=500,
            detail="The chat request could not be completed.",
        ) from error
