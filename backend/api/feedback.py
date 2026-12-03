import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.auth import require_roles
from backend.db.database import get_db
from backend.db.models import Feedback, User
from backend.feedback.learning import (
    MAX_EXAMPLES_PER_PROMPT,
    SUGGESTED_RULES_PATH,
    count_learning_examples,
    count_training_eligible_records,
    read_last_learn_run,
)


LOGGER = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/feedback", tags=["feedback"])


class FeedbackActionCounts(BaseModel):
    approved: int = 0
    edited: int = 0
    rejected: int = 0
    total: int = 0


class FeedbackStatsResponse(BaseModel):
    counts: FeedbackActionCounts
    training_eligible_count: int
    learning_examples_in_use: int
    max_examples_per_prompt: int
    last_learn_run: str | None


class FeedbackEligibilityRequest(BaseModel):
    is_usable_for_training: bool


class FeedbackEligibilityResponse(BaseModel):
    id: str
    is_usable_for_training: bool


@router.patch(
    "/{feedback_id}",
    response_model=FeedbackEligibilityResponse,
)
def update_feedback_eligibility(
    feedback_id: str,
    request: FeedbackEligibilityRequest,
    db: Session = Depends(get_db),
    reviewer: User = Depends(require_roles("admin", "agent")),
) -> FeedbackEligibilityResponse:
    try:
        feedback = db.get(Feedback, feedback_id)
        if feedback is None:
            raise HTTPException(status_code=404, detail="Feedback was not found.")
        if reviewer.role != "admin" and feedback.reviewer_id != reviewer.id:
            raise HTTPException(
                status_code=403,
                detail="Agents can update eligibility only for their own feedback.",
            )
        feedback.is_usable_for_training = request.is_usable_for_training
        db.commit()
        db.refresh(feedback)
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError as error:
        db.rollback()
        LOGGER.error(
            "Could not update feedback eligibility (%s).",
            type(error).__name__,
        )
        raise HTTPException(
            status_code=503,
            detail="Feedback eligibility could not be updated.",
        ) from error

    return FeedbackEligibilityResponse(
        id=feedback.id,
        is_usable_for_training=feedback.is_usable_for_training,
    )


@router.get(
    "/stats",
    response_model=FeedbackStatsResponse,
    dependencies=[Depends(require_roles("admin"))],
)
def get_feedback_stats(
    db: Session = Depends(get_db),
) -> FeedbackStatsResponse:
    try:
        action_counts = {
            action: int(count)
            for action, count in db.execute(
                select(Feedback.action, func.count(Feedback.id)).group_by(
                    Feedback.action
                )
            )
        }
        counts = FeedbackActionCounts(
            approved=action_counts.get("approved", 0),
            edited=action_counts.get("edited", 0),
            rejected=action_counts.get("rejected", 0),
            total=sum(action_counts.values()),
        )
        training_eligible_count = count_training_eligible_records(db)
        learning_examples_in_use = count_learning_examples(db)
        last_learn_run = read_last_learn_run(SUGGESTED_RULES_PATH)
    except SQLAlchemyError as error:
        LOGGER.error("Could not load feedback learning stats (%s).", type(error).__name__)
        raise HTTPException(
            status_code=503,
            detail="Feedback learning statistics are temporarily unavailable.",
        ) from error
    except OSError as error:
        LOGGER.error("Could not read feedback learning status (%s).", type(error).__name__)
        raise HTTPException(
            status_code=503,
            detail="Feedback learning status is temporarily unavailable.",
        ) from error
    except ValueError as error:
        LOGGER.error("Feedback learning status is invalid (%s).", type(error).__name__)
        raise HTTPException(
            status_code=503,
            detail="Feedback learning status is invalid.",
        ) from error

    return FeedbackStatsResponse(
        counts=counts,
        training_eligible_count=training_eligible_count,
        learning_examples_in_use=learning_examples_in_use,
        max_examples_per_prompt=MAX_EXAMPLES_PER_PROMPT,
        last_learn_run=last_learn_run,
    )
