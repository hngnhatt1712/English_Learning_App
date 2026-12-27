"""Authenticated Grammar content reads (contract 7.8)."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Path, Query

from app.core.dependencies import CurrentUser, DbSession
from app.core.schemas import ApiResponse, PageData, ok, paginated
from app.schemas.grammar import (
    GrammarLessonDetailDto,
    GrammarLessonSummaryDto,
    GrammarMode,
    GrammarQuizDto,
    SubmitGrammarQuizRequest,
)
from app.schemas.quiz import QuizResultDto
from app.services import grammar_service
from app.services.grammar_submission_service import submit_grammar_quiz

router = APIRouter(prefix="/grammar", tags=["grammar"])
ERROR_RESPONSES: dict[int | str, dict[str, object]] = {
    401: {"model": ApiResponse[None], "description": "unauthorized"},
    403: {"model": ApiResponse[None], "description": "level-locked"},
    404: {"model": ApiResponse[None], "description": "not-found"},
    422: {"model": ApiResponse[None], "description": "validation-error"},
    500: {"model": ApiResponse[None], "description": "internal-error"},
}


@router.get(
    "", response_model=ApiResponse[PageData[GrammarLessonSummaryDto]],
    summary="List Grammar lessons in accessible levels", responses=ERROR_RESPONSES,
)
def list_grammar(
    user: CurrentUser, db: DbSession,
    level_id: Annotated[UUID | None, Query(alias="levelId")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict[str, object]:
    items, total = grammar_service.list_lessons(db, user, level_id=level_id, page=page, limit=limit)
    return paginated(items, total, page, limit)


@router.get(
    "/{grammarLessonId}", response_model=ApiResponse[GrammarLessonDetailDto],
    summary="Get a Grammar lesson with question counts and current user best score", responses=ERROR_RESPONSES,
)
def get_grammar_detail(
    lesson_id: Annotated[UUID, Path(alias="grammarLessonId")], user: CurrentUser, db: DbSession,
) -> dict[str, object]:
    return ok(grammar_service.get_lesson_detail(db, user, lesson_id))


@router.get(
    "/{grammarLessonId}/quiz", response_model=ApiResponse[GrammarQuizDto],
    summary="Get the fixed Grammar Practice or Quiz question set", responses=ERROR_RESPONSES,
    description="Public questions from the entire lesson/purpose set; an empty set returns metadata and questions=[].",
)
def get_grammar_quiz(
    lesson_id: Annotated[UUID, Path(alias="grammarLessonId")], user: CurrentUser, db: DbSession,
    mode: Annotated[GrammarMode, Query()] = "quiz",
) -> dict[str, object]:
    return ok(grammar_service.get_lesson_quiz(db, user, lesson_id, mode))


@router.post(
    "/quiz/submit", response_model=ApiResponse[QuizResultDto],
    summary="Submit the fixed Grammar Quiz and record history and streak", responses=ERROR_RESPONSES,
)
def submit_grammar(user: CurrentUser, db: DbSession, body: SubmitGrammarQuizRequest) -> dict[str, object]:
    return ok(submit_grammar_quiz(db, user, body))
