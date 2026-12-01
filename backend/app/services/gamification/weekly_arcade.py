"""Three-stage Arcade Cup with one resumable result per language and UTC week."""

import json
import random
import uuid
from datetime import timedelta

from fastapi import HTTPException

from app.models.entities import ArcadeSession
from app.services.gamification import arcade
from app.services.translation.corpus import normalize_source

HISTORY_WEEKS = 8


def week_start(day):
    return day - timedelta(days=day.weekday())


def session_key(user_id, language, week):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f'bhashabridge:weekly-arcade:{user_id}:{language}:{week.isoformat()}'))


def deck(language, week):
    rng = random.Random(f'bhashabridge:weekly-arcade:v1:{language}:{week.isoformat()}')
    seen = set()
    questions = []
    for mode in arcade.WEEKLY_MODES:
        rows = arcade.bank(language, mode, 'beginner')
        eligible = [row for row in rows if normalize_source(row['native']) not in seen
                    and (mode != 'spell' or len(row['roman']) >= 5)]
        stage = arcade.make_questions(language, mode, arcade.WEEKLY_STAGE_SIZE, 'beginner',
                                      entries=eligible, distractors=rows, rng=rng)
        if len(stage) != arcade.WEEKLY_STAGE_SIZE:
            raise HTTPException(503, 'The Weekly Cup needs more beginner vocabulary for this language.')
        questions.extend({**question, 'mode': mode} for question in stage)
        seen.update(normalize_source(question['reference']) for question in stage)
    return questions


def open_week(db, user_id, language, week):
    return arcade.resume_calendar_round(db, user_id, language, 'weekly', session_key(user_id, language, week),
                                        lambda: deck(language, week), weekly_start=week)


def start(db, user_id, language):
    week = week_start(arcade.now_utc().date())
    result = open_week(db, user_id, language, week)
    if result['remaining_ms'] == 0:
        current_week = week_start(arcade.now_utc().date())
        if current_week != week:
            return open_week(db, user_id, language, current_week)
    return result


def summary(db, user_id, language):
    week = week_start(arcade.now_utc().date())
    weeks = [week - timedelta(weeks=offset) for offset in range(HISTORY_WEEKS)]
    keys = [session_key(user_id, language, day) for day in weeks]
    sessions = {session.id: session for session in db.query(ArcadeSession).filter(
        ArcadeSession.id.in_(keys), ArcadeSession.user_id == user_id, ArcadeSession.language == language,
        ArcadeSession.mode == 'weekly')}
    current = sessions.get(keys[0])
    state = json.loads(current.state_json) if current else {}
    history = []
    for day, key in zip(weeks, keys):
        session = sessions.get(key)
        if session is not None and session.completed_at is not None:
            history.append({'start': day.isoformat(), 'correct': session.correct_count,
                            'medal': arcade.weekly_medal(session.correct_count)})
    return {'start': week.isoformat(), 'end': (week + timedelta(weeks=1)).isoformat(),
            'status': 'completed' if current and current.completed_at else 'in_progress' if current else 'new',
            'stages': arcade.weekly_stages(state), 'medals': arcade.WEEKLY_MEDALS, 'history': history}
