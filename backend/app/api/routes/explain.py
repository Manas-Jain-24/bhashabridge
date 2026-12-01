from app.core.languages import check_source_script
from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session
from app.models.database import get_db
from app.core.auth import current_user, Identity
from app.services.runtime import effective_translation_mode, run_inference
from app.schemas.explain import ExplainRequest, ExplainResponse
from app.services.explanation.engine import explanation_engine
from app.services.explanation.lesson import build_lesson

router = APIRouter()

@router.post("/explain", response_model=ExplainResponse)
async def explain_text(request: ExplainRequest, db: Session = Depends(get_db), user: Identity = Depends(current_user)):
    return await run_inference(lambda _: explain_sync(request), db, user.id,
                               'explain', request.source_language, request.target_language)


def explain_sync(request: ExplainRequest):
    if request.source_language == request.target_language:
        raise HTTPException(422, "Choose different source and target languages.")
    check_source_script(request.source_text, request.source_language)
    check_source_script(request.target_text, request.target_language)
    result = explanation_engine.explain(
        source_text=request.source_text,
        source_language=request.source_language,
        target_text=request.target_text,
        target_language=request.target_language,
        use_tutor=effective_translation_mode(request.translation_mode) == "hybrid",
    )
    return ExplainResponse(**result, lesson_steps=build_lesson(
        request.source_text, request.target_text, request.source_language, request.target_language, result))
