"""Regression cases for explanations that were attached to unrelated text."""
import re

import pytest

from app.services.explanation.engine import HybridExplanationEngine
from app.services.explanation.bilingual_aligner import align_sentence_vocabulary
from app.services.explanation.lesson import build_lesson


@pytest.fixture
def engine():
    instance = HybridExplanationEngine()
    instance._dataset_cache = [{
        'id': 'greeting', 'topic': 'greeting',
        'hindi_devanagari': 'नमस्ते।', 'marathi_devanagari': 'नमस्कार।',
        'hindi_roman': 'namaste.', 'marathi_roman': 'namaskar.',
        'english_meaning': 'Hello.', 'grammar_note': 'Greeting pair only.',
        'vocabulary': [{'hindi': 'नमस्ते', 'marathi': 'नमस्कार', 'meaning': 'hello'}],
    }]
    instance._external_cache = []
    return instance


@pytest.mark.parametrize('source, target, source_lang, target_lang', [
    ('नमस्ते।', 'नमस्कार।', 'hindi', 'marathi'),
    ('नमस्कार।', 'नमस्ते।', 'marathi', 'hindi'),
])
def test_dataset_vocabulary_and_examples_follow_requested_direction(engine, source, target, source_lang, target_lang):
    result = engine.explain(source, source_lang, target, target_lang, use_tutor=False)
    word = result['word_explanations'][0]
    assert word['source_word'] == source.strip('।')
    assert word['target_word'] == target.strip('।')
    assert word['target_roman'] != word['meaning']
    assert re.search('[a-zA-Z]', word['target_roman'])
    point = result['grammar_points'][0]
    assert point['source_pattern'] == source
    assert point['target_pattern'] == target
    assert result['examples'][0]['source_sentence'] == source
    assert result['examples'][0]['target_sentence'] == target


@pytest.mark.parametrize('source, target', [('नम', 'नमस्कार।'), ('नमस्ते।', 'मला पाणी पाहिजे।')])
def test_dataset_notes_require_the_complete_source_and_target_pair(engine, source, target):
    result = engine.explain(source, 'hindi', target, 'marathi', use_tutor=False)
    assert all(note['explanation'] != 'Greeting pair only.' for note in result['grammar_points'])


def test_a_learning_trigger_does_not_invent_marathi_in_a_hindi_learning_sentence(engine):
    result = engine.explain('मुझे हिंदी सीखनी है।', 'hindi', 'मला हिंदी शिकायची आहे।',
                            'marathi', use_tutor=False)
    assert all(word['source_word'] != 'मराठी' for word in result['word_explanations'])


def test_dynamic_alignment_keeps_indic_vowel_marks_and_romanizes_the_target(monkeypatch):
    from app.services.explanation import bilingual_aligner
    monkeypatch.setattr(bilingual_aligner, 'ALIGNMENT_LEXICON', [])
    words = align_sentence_vocabulary('अनजाना', 'अपरिचित', source_lang='hindi')
    assert len(words) == 1
    assert words[0].source_word == 'अनजाना'
    assert words[0].target_word == 'अपरिचित'
    assert re.search('[a-zA-Z]', words[0].target_roman)
    assert not re.search('[\u0900-\u097f]', words[0].target_roman)


def test_lexicon_requires_terms_on_their_own_language_side(monkeypatch):
    from app.services.explanation import bilingual_aligner
    monkeypatch.setattr(bilingual_aligner, 'ALIGNMENT_LEXICON', [
        {'hi': 'मुझे', 'mr': 'मला', 'mr_rom': 'mala', 'meaning': 'to me'},
    ])
    words = align_sentence_vocabulary('मुझे मला', 'अपरिचित', source_lang='hindi')
    assert not any(word.meaning == 'to me' for word in words)


@pytest.mark.parametrize('source, target, matched', [
    ('चाहिए।', 'पाहिजे।', True), ('चाहिए!', 'पाहिजे?', True),
    ('चाहिए', 'पाहिजेत', False),
])
def test_term_boundaries_distinguish_indic_marks_from_punctuation(monkeypatch, source, target, matched):
    from app.services.explanation import bilingual_aligner
    monkeypatch.setattr(bilingual_aligner, 'ALIGNMENT_LEXICON', [
        {'hi': 'चाहिए', 'mr': 'पाहिजे', 'mr_rom': 'pahije', 'meaning': 'need'},
    ])
    words = align_sentence_vocabulary(source, target, source_lang='hindi')
    assert any(word.meaning == 'need' for word in words) == matched


def test_kannada_lesson_keeps_the_exact_pair_and_offsets_after_emoji(client):
    result = client.post('/api/explain', json={
        'source_text': '💧 मुझे पानी चाहिए।', 'source_language': 'hindi',
        'target_text': 'ನನಗೆ ನೀರು ಬೇಕು.', 'target_language': 'kannada',
    })
    assert result.status_code == 200
    need, water = result.json()['lesson_steps']
    assert need['title'] == 'Expressing a need' and need['target']['text'] == 'ಬೇಕು'
    assert water['source'] == {'start': 8, 'text': 'पानी'}
    assert water['target']['text'] == 'ನೀರು'
    assert water['check']['answer'] == 'water' and len(set(water['check']['choices'])) == 3


def test_lesson_requires_both_phrases_and_includes_only_grounded_ai_notes():
    explanation = {'grammar_points': [
        {'title': 'Invented', 'concept': 'contextual_contrast', 'source_pattern': 'आज',
         'target_pattern': 'আগামীকাল', 'explanation': 'Tomorrow.'},
        {'title': 'Sentence contrast', 'concept': 'contextual_contrast', 'source_pattern': 'येईल',
         'target_pattern': 'আসবে', 'explanation': 'The verb describes a future arrival.'},
    ]}
    steps = build_lesson('ऑर्डर आज येईल।', 'অর্ডারটি আজই আসবে।', 'marathi', 'bengali', explanation)
    assert [(step.title, step.kind) for step in steps] == [('Time reference', 'grammar'), ('Sentence contrast', 'context')]
    assert steps[0].target.text == 'আজই' and 'extra emphasis' in steps[0].explanation
    assert not build_lesson('उपचार', 'চার', 'marathi', 'bengali', {})


def test_grammar_does_not_find_kal_inside_the_hindi_word_for_pen(engine):
    result = engine.explain('मेरी कलम नई है।', 'hindi', 'माझी लेखणी नवीन आहे।', 'marathi', use_tutor=False)
    assert result['grammar_points'] == []
    assert result['common_mistakes'] == []


@pytest.mark.parametrize('source, target, expected', [
    ('क्या सब ठीक है?', 'सगळं ठीक आहे का?', True),
    ('तुम्हें क्या चाहिए?', 'तुला काय पाहिजे?', False),
    ('क्या वह गया?', 'तो का गेला?', False),
])
def test_a_yes_no_lesson_requires_polar_particles_on_both_sides(engine, source, target, expected):
    result = engine.explain(source, 'hindi', target, 'marathi', use_tutor=False)
    steps = build_lesson(source, target, 'hindi', 'marathi', result)
    assert any(point['concept'] == 'polar_question_syntax' for point in result['grammar_points']) is expected
    assert any(step.source.text == 'क्या' and step.target.text == 'का?' for step in steps) is expected
