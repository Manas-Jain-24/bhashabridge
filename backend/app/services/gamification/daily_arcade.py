"""One resumable mixed Arcade challenge per learner, language and UTC date."""

import json
import random
import uuid
from datetime import datetime, time, timedelta

from fastapi import HTTPException

from app.models.entities import ArcadeSession
from app.services.gamification import arcade
from app.services.translation.corpus import normalize_source

QUESTION_MODES = ('recognize', 'spell', 'meaning', 'recognize', 'meaning')
HISTORY_DAYS = 14


def session_key(user_id, language, day):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f'bhashabridge:daily-arcade:{user_id}:{language}:{day.isoformat()}'))


def deck(language, day):
    rng = random.Random(f'bhashabridge:daily-arcade:v1:{language}:{day.isoformat()}')
    seen = set()
    questions = []
    for mode in QUESTION_MODES:
        rows = arcade.bank(language, mode, 'beginner')
        eligible = [row for row in rows if normalize_source(row['native']) not in seen]
        generated = arcade.make_questions(language, mode, 1, 'beginner', entries=eligible, distractors=rows, rng=rng)
        if not generated:
            raise HTTPException(503, 'The daily challenge needs more beginner vocabulary for this language.')
        question = generated[0]
        seen.add(normalize_source(question['reference']))
        questions.append({**question, 'mode': mode})
    return questions


def start(db, user_id, language):
    day = arcade.now_utc().date()
    result = start_for_day(db, user_id, language, day)
    if result['remaining_ms'] == 0:
        today = arcade.now_utc().date()
        if today != day:
            return start_for_day(db, user_id, language, today)
    return result


def start_for_day(db, user_id, language, day):
    return arcade.resume_calendar_round(db, user_id, language, 'daily', session_key(user_id, language, day),
                                        lambda: deck(language, day), daily_date=day)


def summary(db, user_id, language):
    now = arcade.now_utc()
    day = now.date()
    reset = datetime.combine(day + timedelta(days=1), time.min)
    current = db.get(ArcadeSession, session_key(user_id, language, day))
    earliest_day = day - timedelta(days=HISTORY_DAYS - 1)
    candidates = db.query(ArcadeSession).filter_by(user_id=user_id, language=language, mode='daily').filter(
        ArcadeSession.completed_at.is_not(None), ArcadeSession.started_at >= datetime.combine(earliest_day, time.min)
    ).order_by(ArcadeSession.started_at.desc()).all()
    history = []
    for session in candidates:
        recorded_day = json.loads(session.state_json).get('daily_date')
        if recorded_day and earliest_day.isoformat() <= recorded_day <= day.isoformat():
            history.append({'date': recorded_day, 'correct': session.correct_count, 'score': session.score})
    return {'date': day.isoformat(), 'total': len(QUESTION_MODES), 'history_days': HISTORY_DAYS, 'history': history,
            'refresh_after_ms': int((reset - now).total_seconds() * 1000),
            'status': 'completed' if current and current.completed_at else 'in_progress' if current else 'new',
            'answered': current.answer_count if current else 0}
