from app.core.languages import InputText
from app.core.languages import Language, AutoLanguage
from typing import List, Optional, Literal
from pydantic import BaseModel, Field

class VocabularyItem(BaseModel):
    source_word: str
    target_word: str
    target_roman: Optional[str] = None
    meaning: str
    part_of_speech: Optional[str] = "noun"
    is_construction_based: bool = False
    morph_analysis: Optional[str] = None
    gender_contrast: Optional[str] = None
    root_lemma: Optional[str] = None

class GrammarPoint(BaseModel):
    title: str
    concept: str
    source_pattern: Optional[str] = None
    target_pattern: Optional[str] = None
    explanation: str

class ExampleItem(BaseModel):
    source_sentence: str
    target_sentence: str
    target_roman: str
    english_translation: str

class LessonSpan(BaseModel):
    start: int
    text: str

class LessonCheck(BaseModel):
    choices: list[str]
    answer: str

class LessonStep(BaseModel):
    title: str
    explanation: str
    source: LessonSpan
    target: LessonSpan
    kind: Literal['grammar', 'context', 'vocabulary']
    check: LessonCheck | None = None

class AnalyzeRequest(BaseModel):
    text: InputText = Field(..., min_length=1, max_length=2000, description="Sentence or phrase to analyze")
    source_language: AutoLanguage = Field("auto", description="auto or a registered source language")
    target_language: Language = Field("marathi", description="Registered target language")
    preferred_script: Literal["both", "native", "devanagari", "roman", "latin"] = Field("both", description="devanagari, roman, or both")
    translation_mode: Optional[Literal['local', 'hybrid']] = None

from app.schemas.translate import EnglishMeaningSource, MeaningAlternative

class AnalyzeResponse(BaseModel):
    target_language: str = "marathi"
    detected_language: str
    detected_script: str
    normalized_text: str
    native_text: str
    roman_text: str
    translation: str
    translation_native: str
    translation_roman: str
    english_meaning: str
    english_meaning_source: EnglishMeaningSource = 'unavailable'
    meaning_note: Optional[str] = None
    meaning_alternatives: List[MeaningAlternative] = Field(default_factory=list)
    context_status: Optional[Literal['reviewed', 'assisted', 'unavailable', 'local_only']] = None
    context_assessment: Optional[Literal['equivalent', 'corrected', 'ambiguous']] = None
    context_issue: Optional[str] = None
    quality_note: Optional[str] = None
    local_model_source: Optional[str] = None
    vocabulary: List[VocabularyItem] = []
    grammar_explanation: List[GrammarPoint] = []
    differences: List[str] = []
    common_mistakes: List[str] = []
    examples: List[ExampleItem] = []
    lesson_steps: list[LessonStep] = Field(default_factory=list)
    model_source: Optional[str] = None
    explanation_source: Optional[str] = "local_rules"
    cultural_mnemonic: Optional[str] = None
