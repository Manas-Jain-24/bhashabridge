"""Evidence for an interactive lesson, anchored to the displayed sentences."""

import hashlib
import re
import unicodedata

from app.schemas.analyze import LessonCheck, LessonSpan, LessonStep
from app.services.gamification.curriculum import vocabulary


# These compare the function of a matched expression in the displayed pair.
# Whole-word matching keeps a short cue from firing inside a longer word.
PHRASES = (
    ('Greeting', 'hello', 'The greeting changes with the language. Learn each form as a complete expression you can use on its own.', {
        'hindi': ('नमस्ते', 'नमस्कार'), 'marathi': ('नमस्कार', 'नमस्ते'),
        'bengali': ('নমস্কার', 'হ্যালো'), 'kannada': ('ನಮಸ್ಕಾರ', 'ಹಲೋ'),
    }),
    ('Polite request', 'please', 'This phrase softens the request. The action you are asking for is expressed elsewhere in the sentence.', {
        'hindi': ('कृपया',), 'marathi': ('कृपया',), 'bengali': ('দয়া করে',), 'kannada': ('ದಯವಿಟ್ಟು',),
    }),
    ('Asking for a place', 'where', 'The highlighted question word asks about a place. Compare where each language puts it relative to the place or action it asks about.', {
        'hindi': ('कहाँ', 'कहां'), 'marathi': ('कुठे', 'कोठे'), 'bengali': ('কোথায়',), 'kannada': ('ಎಲ್ಲಿ',),
    }),
    ('Time reference', 'today', 'Both expressions place the event on the current day. The rest of the sentence tells you what happens.', {
        'hindi': ('आज',), 'marathi': ('आज',), 'bengali': ('আজ', 'আজই'), 'kannada': ('ಇಂದು', 'ಇವತ್ತು'),
    }),
    ('Expressing a need', 'need', 'The highlighted word expresses the need. Read it together with the thing being requested, such as water or food.', {
        'hindi': ('चाहिए', 'चाहिये'), 'marathi': ('पाहिजे', 'हवं', 'हवे'), 'kannada': ('ಬೇಕು',),
    }),
)


def span(sentence, quote, *, whole_words=True):
    def word_character(char):
        return char == '_' or unicodedata.category(char)[0] in 'LMN'

    for match in re.finditer(re.escape(quote), sentence) if quote else ():
        start, end = match.span()
        if whole_words and ((start > 0 and word_character(sentence[start - 1]))
                            or (end < len(sentence) and word_character(sentence[end]))):
            continue
        # Browser string offsets use UTF-16 code units, including after emoji.
        return LessonSpan(start=len(sentence[:start].encode('utf-16-le')) // 2, text=match.group())
    return None


def pattern_span(sentence, pattern):
    # Local rules sometimes present an alternative or a Roman reading aid.
    native_pattern = re.sub(r'\([^)]*\)', '', pattern or '')
    for alternative in native_pattern.split('/'):
        match = span(sentence, alternative.strip())
        if match:
            return match
    return None


def make_check(answer, alternatives, seed):
    choices = [answer, *dict.fromkeys(value for value in alternatives if value != answer)][:3]
    if len(choices) < 3:
        return None
    choices.sort(key=lambda value: hashlib.sha256(f'{seed}:{value}'.encode()).digest())
    return LessonCheck(choices=choices, answer=answer)


def phrase_steps(source, target, source_language, target_language):
    def first_match(sentence, terms):
        return next((match for term in terms if (match := span(sentence, term))), None)

    for title, meaning, explanation, terms in PHRASES:
        source_span = first_match(source, terms.get(source_language, ()))
        target_span = first_match(target, terms.get(target_language, ()))
        if source_span and target_span:
            if 'আজই' in (source_span.text, target_span.text):
                explanation += ' The form “আজই” puts extra emphasis on today.'
            yield LessonStep(title=title, explanation=explanation, kind='grammar', source=source_span, target=target_span,
                             check=make_check(meaning, (phrase[1] for phrase in PHRASES), target_span.text))


def vocabulary_steps(source, target, source_language, target_language):
    words = vocabulary()['words']
    for word in words:
        if source_language not in word or target_language not in word:
            continue
        source_span = span(source, word[source_language][0])
        target_span = span(target, word[target_language][0])
        if not source_span or not target_span:
            continue
        alternatives = (other['english'] for other in words
                        if other['topic'] == word['topic'] and other['id'] != word['id']
                        and target_language in other and other[target_language][0] != target_span.text)
        answer = word['english']
        yield LessonStep(title=f'Word choice · {answer}', source=source_span, target=target_span, kind='vocabulary',
                         explanation=f'Both highlighted words refer to {answer} in this vocabulary pair. '
                                     f'Read the target word as “{word[target_language][1]}”.',
                         check=make_check(answer, alternatives, target_span.text))


def build_lesson(source, target, source_language, target_language, explanation):
    steps = list(phrase_steps(source, target, source_language, target_language))
    seen = {(step.source.text, step.target.text) for step in steps}
    for point in explanation.get('grammar_points', ()):
        contextual = point['concept'] == 'contextual_contrast'
        if contextual:
            source_span = span(source, point.get('source_pattern'), whole_words=False)
            target_span = span(target, point.get('target_pattern'), whole_words=False)
        else:
            source_span = pattern_span(source, point.get('source_pattern'))
            target_span = pattern_span(target, point.get('target_pattern'))
        if source_span and target_span and (source_span.text, target_span.text) not in seen:
            seen.add((source_span.text, target_span.text))
            steps.append(LessonStep(title=point['title'], source=source_span, target=target_span,
                                    explanation=point['explanation'], kind='context' if contextual else 'grammar'))

    for step in vocabulary_steps(source, target, source_language, target_language):
        match = next((item for item in steps if item.source == step.source and item.target == step.target), None)
        if match:
            match.check = step.check
        else:
            steps.append(step)
    # Keep a practice prompt available even when a long sentence matches many rules.
    visible = steps[:6]
    if visible and not any(step.check for step in visible):
        practice = next((step for step in steps[6:] if step.check), None)
        if practice:
            visible[-1] = practice
    return visible
