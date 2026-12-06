"""Submit a complete fixed Grammar Quiz; persist sent answers and streak atomically."""
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.quiz import QuizAnswer, QuizAttempt
from app.models.user import User
from app.repositories.grammar_repository import GrammarRepository
from app.repositories.round_repository import RoundRepository
from app.schemas.grammar import SubmitGrammarQuizRequest
from app.schemas.question import QuestionResultDto, SubmitAnswerDto
from app.schemas.quiz import QuizResultDto
from app.services import streak_service
from app.services.grammar_service import GRAMMAR_QUESTION_TYPES, require_grammar_lesson
from app.services.round_content import content_error, stored_payload
from app.services.round_service import grade_question, invalid, score


def _grade_answers(db: Session, request: SubmitGrammarQuizRequest) -> list[QuestionResultDto]:
    questions = GrammarRepository(db).get_questions(request.grammar_lesson_id, "quiz")
    if not questions or any(question.type not in GRAMMAR_QUESTION_TYPES for question in questions):
        raise content_error()
    payloads = {question.id: stored_payload(question) for question in questions}
    received: dict[UUID, tuple[SubmitAnswerDto, str]] = {}
    for index, item in enumerate(request.answers):
        field = f"answers.{index}"
        if item.question_id in received:
            raise invalid(field + ".questionId", "Question appears more than once")
        if item.question_id not in payloads:
            raise invalid(field + ".questionId", "Question does not belong to this lesson's quiz")
        received[item.question_id] = item.answer, field + ".answer"
    results = []
    # Repository UUID order is stable. None marks an omitted answer, never a fabricated AnswerDto.
    for question in questions:
        answer, field = received.get(question.id, (None, "answers"))
        results.append(grade_question(question, payloads[question.id], answer, field))
    return results


def submit_grammar_quiz(db: Session, user: User, request: SubmitGrammarQuizRequest) -> QuizResultDto:
    try:
        # Auth has already autobegun the transaction. Share the existing user-row
        # lock with Round/Vocabulary/SRS writers, refreshing selected Level and streak.
        RoundRepository(db).lock_submitter(user)
        require_grammar_lesson(db, user, request.grammar_lesson_id)
        results = _grade_answers(db, request)
        total = len(results)
        correct = sum(result.is_correct for result in results)
        percent, passed, _ = score(correct, total)
        completed_at = datetime.now(UTC)
        by_id = {result.question_id: result for result in results}
        attempt = QuizAttempt(
            user_id=user.id, kind="grammar_quiz", topic_id=None, grammar_lesson_id=request.grammar_lesson_id,
            total_questions=total, correct_count=correct, score_percent=Decimal(str(percent)),
            completed_at=completed_at,
            answers=[QuizAnswer(
                question_id=item.question_id, is_correct=by_id[item.question_id].is_correct,
                answer=item.answer.model_dump(mode="json", by_alias=True),
            ) for item in request.answers],
        )
        db.add(attempt)
        db.flush()
        streak = streak_service.touch(user, today=streak_service.today_vn(completed_at))
        response = QuizResultDto(
            quiz_attempt_id=attempt.id, kind="grammar_quiz", total_questions=total, correct_count=correct,
            score_percent=percent, passed=passed, results=results, streak=streak, completed_at=completed_at,
        )
        db.commit()
        return response
    except Exception:
        db.rollback()
        raise
