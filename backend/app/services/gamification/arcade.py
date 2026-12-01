"""Corpus-powered games with private answer keys and replay-safe rewards."""
import hashlib
import json
import math
import random
import uuid
from collections import Counter
from datetime import datetime, time, timedelta
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError
from app.models.entities import ArcadeSession, ArcadeReview, LearningActivity
from app.services.gamification.curriculum import starter_rows, lesson_rows, course
from app.services.activity import record_activity, now_utc
from app.services.translation.corpus import normalize_source

ROOT = Path(__file__).resolve().parents[4]
DATA = ROOT / "data/processed/expanded"
MODES = ("recognize", "spell", "meaning", "sprint")
CALENDAR_MODES = ('daily', 'weekly')
WEEKLY_MODES = ('recognize', 'meaning', 'spell')
WEEKLY_STAGE_SIZE = 3
WEEKLY_MEDALS = {'gold': 9, 'silver': 7, 'bronze': 5}
RNG = random.SystemRandom()


def read_rows(path):
    if not path.exists(): return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


@lru_cache(maxsize=1)
def eligible_lexicon():
    path = DATA / "lexicon.jsonl"
    by_language = {}
    if path.is_file():
        with path.open(encoding="utf-8") as source:
            for line in source:
                if not line.strip():
                    continue
                row = json.loads(line)
                if (2 <= len(row["native"]) <= 16 and 3 <= len(row["roman"]) <= 18
                        and row["attestations"] >= 2):
                    by_language.setdefault(row["language"], []).append({**row, "prompt": row["roman"]})
    return by_language


@lru_cache(maxsize=80)
def bank(language, mode, difficulty='advanced', topic='all'):
    if mode in ("spell", "sprint"):
        return bank(language, "recognize", difficulty, topic)
    if difficulty == 'beginner':
        return starter_rows(language, mode, topic)
    if difficulty == 'intermediate':
        return [r for r in bank(language,mode,'advanced') if (len(r['native'].split())<=14 if mode=='meaning' else len(r['native'])<=8 and len(r['roman'])<=12)]
    if mode == "meaning":
        entries = [{"native": r["sentences"][language], "prompt": r["sentences"]["english"], "roman": "", "source": "FLORES-200 dev"}
                   for r in read_rows(DATA / "translation/teaching.jsonl")
                   if language in r["sentences"] and 2 <= len(r["sentences"][language].split()) <= 22]
    else:
        entries = eligible_lexicon().get(language, [])
    # Do not create questions whose prompt has conflicting corpus answers.
    answers = {}
    for row in entries:
        answers.setdefault(normalize_source(row["prompt"]), set()).add(normalize_source(row["native"]))
    entries = [r for r in entries if len(answers[normalize_source(r["prompt"])]) == 1]
    entries = list({(normalize_source(r["native"]), normalize_source(r["prompt"])): r for r in entries}.values())
    return entries


def question_record(language, row):
    return hashlib.sha256(f"{language}:{row['native']}:{row['prompt']}".encode()).hexdigest()[:24]


def make_questions(language, mode, limit=10, difficulty='advanced', topic='all', entries=None, distractors=None, *, exclude_records=(), rng=None):
    rng = rng or RNG
    rows = entries if entries is not None else bank(language, mode, difficulty, topic)
    if distractors is None and len(rows) < 4:
        raise HTTPException(503, "Game data is unavailable. Run scripts/expand_datasets.py first.")
    questions = []
    pool = [row for row in rows if question_record(language, row) not in exclude_records] if exclude_records else rows
    if mode != 'spell':
        candidates = [(normalize_source(row['native']), row['native'], row.get('aliases', ()))
                      for row in (distractors if distractors is not None else rows)]
    for row in rng.sample(pool, len(pool)):
        if len(questions) == limit:
            break
        record = question_record(language, row)
        question = {"id": record, "reference": row["native"], "roman": row["roman"], "source": row["source"], "record": record, 'difficulty':difficulty}
        if mode == "spell":
            tiles = list(row["roman"])
            rng.shuffle(tiles)
            question.update(prompt=row["native"], tiles=tiles, expected_spellings=row.get("aliases", [row["roman"]]))
        else:
            correct_native = normalize_source(row['native'])
            alternatives = list({key: native for key, native, aliases in candidates
                                 if key != correct_native and row['prompt'] not in aliases}.values())
            if len(alternatives) < 3: continue
            choices = [row["native"]] + rng.sample(alternatives, 3)
            rng.shuffle(choices)
            options = [{"id": str(i), "text": text} for i, text in enumerate(choices)]
            question.update(prompt=row["prompt"], options=options, answer=str(choices.index(row["native"])))
        questions.append(question)
    return questions


def public_question(question, mode):
    # Explicit allow-list: expected spelling and answer IDs are never sent early.
    return {key: question[key] for key in ("id", "prompt", "options", "tiles", "source", "mode") if key in question}


def saved_progress(answers):
    streak = best = xp = 0
    mistakes = []
    for answer in answers:
        streak = streak + 1 if answer['correct'] else 0
        best = max(best, streak)
        xp += answer['xp_awarded']
        if not answer['correct']:
            mistakes.append(answer)
    return {'streak': streak, 'best_streak': best, 'xp': xp, 'mistakes': mistakes}


def weekly_medal(correct):
    return next((name for name, minimum in WEEKLY_MEDALS.items() if correct >= minimum), None)


def weekly_stages(state):
    answers = state.get('answers', ())
    stages = []
    for index, mode in enumerate(WEEKLY_MODES):
        offset = index * WEEKLY_STAGE_SIZE
        stage_answers = answers[offset:offset + WEEKLY_STAGE_SIZE]
        stages.append({'mode': mode, 'total': WEEKLY_STAGE_SIZE, 'answered': len(stage_answers),
                       'correct': sum(answer['correct'] for answer in stage_answers)})
    return stages


def session_view(session, state, *, include_feedback=False):
    remaining = max(0, math.ceil((session.expires_at - now_utc()).total_seconds() * 1000))
    done = session.completed_at is not None or remaining == 0
    index = session.answer_count
    period = {}
    if session.mode in CALENDAR_MODES:
        period['progress'] = saved_progress(state.get('answers', ()))
    if session.mode == 'daily':
        period['daily_date'] = state.get('daily_date')
    if state.get('weekly_start'):
        medal = weekly_medal(session.correct_count) if session.completed_at is not None else None
        period['weekly'] = {'start': state['weekly_start'], 'stages': weekly_stages(state), 'medal': medal}
    return {"session_id": session.id, "language": session.language, "mode": session.mode,
            "score": session.score, "correct": session.correct_count, "answered": index,
            "total": len(state["questions"]), "lives": 3 if session.mode in CALENDAR_MODES else max(0, 3 - (index - session.correct_count)),
            "remaining_seconds": math.ceil(remaining / 1000), "remaining_ms": remaining, "done": done,
            **({"feedback": state["last"]} if include_feedback and state.get("last") else {}),
            'difficulty':state.get('difficulty','advanced'), 'practice':state.get('practice','mixed'), 'lesson_id':state.get('lesson_id'),
            'replay_of': state.get('replay_of'),
            **period,
            "question": None if done or index >= len(state["questions"]) else public_question(state["questions"][index], session.mode)}


def due_reviews(db, language, mode, difficulty, user_id=1):
    rows = db.query(ArcadeReview).filter_by(user_id=user_id, language=language, mode=mode).filter(ArcadeReview.due_at<=now_utc()).order_by(ArcadeReview.due_at,ArcadeReview.id).all()
    return [json.loads(r.question_json) for r in rows if json.loads(r.question_json).get('difficulty','advanced')==difficulty]


def start_session(db, language, mode, difficulty='advanced', topic='all', practice='mixed', lesson_id=None, user_id=1):
    limit = 60 if mode == 'sprint' else 10
    if lesson_id:
        if mode!='meaning': raise HTTPException(422,'Lesson practice uses sentence matching')
        entries, distractors = lesson_rows(language,lesson_id)
        questions = make_questions(language,mode,len(entries),difficulty='beginner',entries=entries,distractors=distractors)
        difficulty='beginner'
    else:
        due = due_reviews(db,language,mode,difficulty,user_id=user_id) if practice!='new' else []
        if practice=='review':
            questions=due[:limit]
            if not questions: raise HTTPException(409,'Nothing is due in this language, mode and difficulty. Try a new round.')
        else:
            if due and difficulty == 'beginner' and topic != 'all':
                eligible = {question_record(language, row) for row in bank(language, mode, difficulty, topic)}
                due = [question for question in due if question['record'] in eligible]
            # Revisit up to half a round, while retaining new practice.
            selected = due[:limit // 2]
            known = {question['record'] for question in selected}
            questions = selected + make_questions(language, mode, limit - len(selected), difficulty, topic, exclude_records=known)
    return create_session(db, user_id, language, mode, questions, difficulty, practice, lesson_id=lesson_id)


def create_session(db, user_id, language, mode, questions, difficulty, practice, *, lesson_id=None, replay_of=None,
                   daily_date=None, weekly_start=None, session_id=None):
    if not questions: raise HTTPException(503, "No unambiguous questions are available.")
    now = now_utc()
    state = {'questions': questions, 'last': None, 'missed': [], 'difficulty': difficulty,
             'practice': practice, 'lesson_id': lesson_id, 'replay_of': replay_of}
    expires_at = now + timedelta(seconds=60 if mode == 'sprint' and not replay_of else 900)
    if daily_date is not None:
        state['daily_date'] = daily_date.isoformat()
        expires_at = datetime.combine(daily_date + timedelta(days=1), time.min)
    elif weekly_start is not None:
        state['weekly_start'] = weekly_start.isoformat()
        expires_at = datetime.combine(weekly_start + timedelta(weeks=1), time.min)
    session = ArcadeSession(id=session_id or str(uuid.uuid4()), user_id=user_id, language=language, mode=mode,
        state_json=json.dumps(state, ensure_ascii=False),
        score=0, correct_count=0, answer_count=0, started_at=now,
        expires_at=expires_at)
    db.add(session); db.commit()
    return session_view(session, state)


def resume_calendar_round(db, user_id, language, mode, identifier, build_questions, **period):
    session = db.get(ArcadeSession, identifier)
    if session is None:
        try:
            return create_session(db, user_id, language, mode, build_questions(), 'beginner', 'new',
                                  session_id=identifier, **period)
        except IntegrityError:
            db.rollback()
            session = db.get(ArcadeSession, identifier)
            if session is None:
                raise
    return session_view(session, json.loads(session.state_json))


def retry_missed(db, session_id, user_id=1):
    session = get_session(db, session_id, user_id)
    state = json.loads(session.state_json)
    if not session_view(session, state)['done']:
        raise HTTPException(409, 'Finish the round before replaying missed items.')
    missed = set(state.get('missed', ()))
    if not missed:
        raise HTTPException(409, 'This round has no recorded misses to replay.')
    questions = []
    for original in state['questions'][:session.answer_count]:
        if original['id'] not in missed:
            continue
        question = dict(original)
        if 'tiles' in original:
            question['tiles'] = list(original['tiles'])
            RNG.shuffle(question['tiles'])
        else:
            options = list(original['options'])
            RNG.shuffle(options)
            question['options'] = [{'id': str(index), 'text': option['text']} for index, option in enumerate(options)]
            question['answer'] = str(next(index for index, option in enumerate(options) if option['id'] == original['answer']))
        questions.append(question)
    return create_session(db, user_id, session.language, session.mode, questions,
                          state.get('difficulty', 'advanced'), 'review', replay_of=session.id)


def update_review(db, session, mode, question, correct):
    user_id = session.user_id
    review=db.query(ArcadeReview).filter_by(user_id=user_id,language=session.language,mode=mode,record=question['record']).first()
    now=now_utc()
    if review is None:
        review=ArcadeReview(user_id=user_id,language=session.language,mode=mode,record=question['record'],
            question_json=json.dumps(question,ensure_ascii=False),correct_streak=0,mistakes=0,due_at=now,updated_at=now)
        db.add(review)
    if correct:
        review.correct_streak+=1
        review.due_at=now+timedelta(days=[1,3,7,14,30][min(review.correct_streak-1,4)])
    else:
        review.correct_streak=0; review.mistakes+=1; review.due_at=now
    review.updated_at=now


def get_session(db, session_id, user_id=1):
    session = db.query(ArcadeSession).filter_by(id=session_id, user_id=user_id).first()
    if session is None: raise HTTPException(404, "Game session not found.")
    return session


def replay_answer(session, state):
    last = state['last']
    return {**session_view(session, state), 'feedback': {**last, 'recorded_xp_awarded': last['xp_awarded'],
            'recorded_completion_xp': last.get('completion_xp', 0), 'xp_awarded': 0, 'completion_xp': 0}}


def submit_answer(db, request, user_id=1):
    session = get_session(db, request.session_id, user_id=user_id)
    state = json.loads(session.state_json)
    last = state.get("last")
    if last and last["question_id"] == request.question_id:
        # A network retry returns the prior result, without a second reward.
        return replay_answer(session, state)
    view = session_view(session, state)
    if view["done"]: raise HTTPException(409, "This session is finished or expired. Start a new game.")
    question = state["questions"][session.answer_count]
    mode = question.get('mode', session.mode)
    if request.question_id != question["id"]: raise HTTPException(409, "This is not the current question.")
    if mode == "spell":
        indexes = request.tile_ids
        if indexes is None or request.choice_id is not None or len(indexes) != len(question["tiles"]) or set(indexes) != set(range(len(question["tiles"]))):
            raise HTTPException(422, "Use each spelling tile exactly once.")
        correct = "".join(question["tiles"][i] for i in indexes) in question["expected_spellings"]
    else:
        if request.tile_ids is not None or request.choice_id not in {o["id"] for o in question["options"]}:
            raise HTTPException(422, "Select one of this question's answers.")
        correct = request.choice_id == question["answer"]
    xp = 0
    try:
        # SQLite ignores SELECT FOR UPDATE. Claim this turn before writing rewards or reviews.
        claimed = db.execute(update(ArcadeSession).where(
            ArcadeSession.id == session.id, ArcadeSession.user_id == user_id,
            ArcadeSession.answer_count == view['answered'], ArcadeSession.completed_at.is_(None),
            ArcadeSession.expires_at > now_utc(),
        ).values(answer_count=ArcadeSession.answer_count + 1).execution_options(synchronize_session=False))
        if claimed.rowcount != 1:
            db.rollback()
            session = get_session(db, request.session_id, user_id)
            state = json.loads(session.state_json)
            if state.get('last') and state['last']['question_id'] == request.question_id:
                return replay_answer(session, state)
            raise HTTPException(409, 'This session expired or moved to another question.')
        db.refresh(session)
        update_review(db,session,mode,question,correct)
        if correct:
            key = f"arcade:{session.language}:{mode}:{question['record']}:{now_utc().date()}"
            if record_activity(db, key, "arcade_" + session.language, xp=5, user_id=user_id): xp = 5
            session.correct_count += 1
            session.score += 100
        else:
            state.setdefault('missed', []).append(question['id'])
        ran_out_of_lives = session.mode not in CALENDAR_MODES and session.answer_count - session.correct_count >= 3
        if session.answer_count >= len(state['questions']) or ran_out_of_lives:
            session.completed_at = now_utc()
        lesson_complete = bool(state.get('lesson_id') and session.answer_count==len(state['questions']) and session.correct_count>=math.ceil(len(state['questions'])*.8))
        completion_xp=0
        if lesson_complete and record_activity(db,f"lesson_complete:{session.language}:{state['lesson_id']}",f'lesson_complete_{session.language}',xp=10,user_id=user_id):
            completion_xp=10
        state["last"] = {"question_id": question["id"], "correct": correct, "choice_id": request.choice_id,
                          "reference": question["reference"], "roman": question["roman"], "xp_awarded": xp,
                          'lesson_completed':lesson_complete,'completion_xp':completion_xp}
        if session.mode in CALENDAR_MODES:
            state.setdefault('answers', []).append(state['last'])
        session.state_json = json.dumps(state, ensure_ascii=False)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "An answer was already saved. Reload your session.")
    return {**session_view(session, state), "feedback": state["last"]}


def stats(db, language, user_id=1):
    events = db.query(LearningActivity).filter_by(user_id=user_id, kind="arcade_" + language).all()
    xp = sum(e.xp_awarded for e in events)
    best = db.query(func.max(ArcadeSession.score)).filter_by(user_id=user_id, language=language).filter(
        ArcadeSession.mode.not_in(CALENDAR_MODES)).scalar() or 0
    reviews=db.query(ArcadeReview).filter_by(user_id=user_id,language=language).all()
    due={level:{mode:0 for mode in MODES} for level in ('beginner','intermediate','advanced')}
    for review in reviews:
        level=json.loads(review.question_json).get('difficulty','advanced')
        if review.due_at<=now_utc() and level in due and review.mode in due[level]: due[level][review.mode]+=1
    completions=db.query(LearningActivity).filter_by(user_id=user_id,kind=f'lesson_complete_{language}').all()
    completed=[e.event_key.split(':',2)[2] for e in completions]
    xp+=sum(e.xp_awarded for e in completions)
    return {"language": language, "xp": xp, "level": 1 + xp // 100,
            "next_level_xp": (1 + xp // 100) * 100, "correct_first_awards": len(events),
            "best_score": best, "badges": [name for threshold, name in [(10, "Script Explorer"), (50, "Word Collector"), (200, "Language Adventurer")] if len(events) >= threshold],
            "available": {mode: len(bank(language, mode)) for mode in MODES},
            'available_by_difficulty':{level:{mode:len(bank(language,mode,level)) for mode in MODES} for level in due},
            'review_due':due,'mastered_items':sum(r.correct_streak>=3 for r in reviews),'completed_lessons':completed,
            'topic_counts':dict(Counter(r['topic'] for r in starter_rows(language,'recognize')))}
