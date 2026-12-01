from app.core.languages import InputText
from app.core.languages import Language
from typing import List, Literal, Optional
from pydantic import BaseModel, Field
from app.schemas.analyze import VocabularyItem, GrammarPoint, ExampleItem, LessonStep

class ExplainRequest(BaseModel):
    source_text: InputText = Field(..., description="Source sentence")
    source_language: Language = Field("hindi", description="Registered source language")
    target_text: InputText = Field(..., description="Target sentence")
    target_language: Language = Field("marathi", description="Registered target language")
    translation_mode: Literal["local", "hybrid"] | None = None

class ExplainResponse(BaseModel):
    summary: str
    english_meaning: Optional[str] = None
    word_explanations: List[VocabularyItem] = []
    grammar_points: List[GrammarPoint] = []
    differences: List[str] = []
    common_mistakes: List[str] = []
    examples: List[ExampleItem] = []
    lesson_steps: list[LessonStep] = Field(default_factory=list)
    explanation_source: Optional[str] = "local_rules"
    cultural_mnemonic: Optional[str] = None
