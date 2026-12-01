import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier, local
from types import SimpleNamespace
import pytest
from sqlalchemy.orm import Session
from app.models.entities import ArcadeReview, ArcadeSession
from app.services.activity import now_utc
from app.services.gamification import arcade, daily_arcade, weekly_arcade


def private_question(db, run):
    row = db.get(ArcadeSession, run["session_id"])
    return json.loads(row.state_json)["questions"][run["answered"]]


def correct_payload(question):
    if "answer" in question: return {"choice_id":question["answer"]}
    used=[]
    for letter in question["roman"]:
        used.append(next(i for i,c in enumerate(question["tiles"]) if c==letter and i not in used))
    return {"tile_ids":used}


@pytest.mark.parametrize("language", ["bengali", "hindi", "marathi"])
@pytest.mark.parametrize("mode", ["recognize", "spell", "meaning", "sprint"])
def test_game_start_is_language_scoped_and_hides_keys(client, language, mode):
    result = client.post("/api/arcade/start", json={"language":language,"mode":mode})
    assert result.status_code == 200
    data = result.json()
    assert data["language"] == language and data["mode"] == mode
    assert data["total"] == (60 if mode=="sprint" else 10)
    question = data["question"]
    assert not {"answer","expected","expected_spellings","reference","roman","record"} & set(question)
    if mode=="spell": assert 3 <= len(question["tiles"]) <= 18
    else: assert len({o["text"] for o in question["options"]}) == 4


def test_server_grades_and_retry_cannot_award_twice(client, db_session):
    run = client.post("/api/arcade/start", json={"language":"bengali","mode":"recognize"}).json()
    question=private_question(db_session,run)
    payload={"session_id":run["session_id"],"question_id":question["id"],**correct_payload(question)}
    first=client.post("/api/arcade/answer",json=payload).json()
    second=client.post("/api/arcade/answer",json=payload).json()
    recovered = client.get('/api/arcade/session/' + run['session_id']).json()
    assert first["feedback"]["correct"] and first["feedback"]["xp_awarded"]==5
    assert second["feedback"]["xp_awarded"]==0 and second["answered"]==1
    assert second['feedback']['recorded_xp_awarded'] == 5
    assert recovered['feedback'] == first['feedback']
    stats=client.get("/api/arcade/stats/bengali").json()
    assert stats["xp"]==5 and stats["best_score"]==100
    assert client.get("/api/arcade/stats/hindi").json()["xp"]==0


def test_daily_reward_survives_new_session(client, db_session, monkeypatch):
    fixed=arcade.make_questions("bengali","recognize",10)
    monkeypatch.setattr(arcade,"make_questions",lambda *args,**kwargs:json.loads(json.dumps(fixed)))
    rewards=[]
    for _ in range(2):
        run=client.post("/api/arcade/start",json={"language":"bengali","mode":"recognize"}).json()
        q=fixed[0]
        response=client.post("/api/arcade/answer",json={"session_id":run["session_id"],"question_id":q["id"],**correct_payload(q)})
        assert response.status_code==200
        rewards.append(response.json()["feedback"]["xp_awarded"])
    assert rewards==[5,0]


def test_spelling_requires_every_tile_once(client, db_session):
    run=client.post("/api/arcade/start",json={"language":"bengali","mode":"spell"}).json()
    q=private_question(db_session,run)
    base={"session_id":run["session_id"],"question_id":q["id"]}
    invalid=client.post("/api/arcade/answer",json={**base,"tile_ids":[0]*len(q["tiles"])})
    assert invalid.status_code==422
    valid=client.post("/api/arcade/answer",json={**base,**correct_payload(q)})
    assert valid.json()["feedback"]["correct"]


def test_wrong_answers_end_round_and_cannot_claim_xp(client, db_session):
    run=client.post("/api/arcade/start",json={"language":"marathi","mode":"recognize"}).json()
    for _ in range(3):
        db_session.expire_all()
        q=private_question(db_session,run)
        wrong=next(o["id"] for o in q["options"] if o["id"]!=q["answer"])
        run=client.post("/api/arcade/answer",json={"session_id":run["session_id"],"question_id":q["id"],"choice_id":wrong}).json()
        assert run["feedback"]["xp_awarded"]==0
    assert run["done"] and run["lives"]==0 and run["score"]==0
    assert client.get("/api/arcade/stats/marathi").json()["xp"]==0


def test_sprint_deadline_is_enforced_by_server(client, db_session):
    run=client.post("/api/arcade/start",json={"language":"bengali","mode":"sprint"}).json()
    q=private_question(db_session,run)
    session=db_session.get(ArcadeSession,run["session_id"])
    session.expires_at=now_utc()-timedelta(seconds=1); db_session.commit()
    result=client.post("/api/arcade/answer",json={"session_id":run["session_id"],"question_id":q["id"],**correct_payload(q)})
    assert result.status_code==409
    expired = client.get("/api/arcade/session/"+run["session_id"]).json()
    assert expired['done'] and expired['remaining_ms'] == 0
    assert expired['question'] is None and 'feedback' not in expired


def test_mixed_beginner_round_only_uses_reviews_from_its_topic(db_session):
    other = arcade.make_questions('kannada', 'recognize', 1, 'beginner', 'places')[0]
    current = arcade.make_questions('kannada', 'recognize', 1, 'beginner', 'daily')[0]
    for question in (other, current):
        db_session.add(ArcadeReview(user_id=1, language='kannada', mode='recognize', record=question['record'],
            question_json=json.dumps(question), due_at=now_utc(), updated_at=now_utc()))
    db_session.commit()

    mixed = arcade.start_session(db_session, 'kannada', 'recognize', 'beginner', 'daily')
    assert mixed['question']['id'] == current['id']
    records = {row['id'] for row in json.loads(db_session.get(ArcadeSession, mixed['session_id']).state_json)['questions']}
    assert other['id'] not in records
    review = arcade.start_session(db_session, 'kannada', 'recognize', 'beginner', practice='review')
    assert review['total'] == 2


def test_mixed_round_fills_after_reserving_due_items(db_session, monkeypatch):
    monkeypatch.setattr(arcade.RNG, 'sample', lambda population, count: population[:count])
    questions = arcade.make_questions('kannada', 'recognize', 5, 'beginner')
    for question in questions:
        db_session.add(ArcadeReview(user_id=1, language='kannada', mode='recognize', record=question['record'],
            question_json=json.dumps(question), due_at=now_utc(), updated_at=now_utc()))
    db_session.commit()

    mixed = arcade.start_session(db_session, 'kannada', 'recognize', 'beginner')
    snapshot = json.loads(db_session.get(ArcadeSession, mixed['session_id']).state_json)['questions']
    assert mixed['total'] == len({question['id'] for question in snapshot}) == 10
    assert [question['id'] for question in snapshot[:5]] == [question['id'] for question in questions]


@pytest.mark.parametrize(('mode', 'lesson_id'), [('recognize', None), ('spell', None), ('sprint', None), ('meaning', 'greetings')])
def test_mistake_replay_uses_actual_misses_and_keeps_rewards_scoped(client, db_session, mode, lesson_id):
    run = client.post('/api/arcade/start', json={'language': 'kannada', 'mode': mode, 'difficulty': 'beginner',
        'topic': 'numbers', 'lesson_id': lesson_id}).json()
    retry_path = f"/api/arcade/session/{run['session_id']}/retry-missed"
    assert client.post(retry_path).status_code == 409
    missed_ids = []
    for index in range(4):
        db_session.expire_all()
        question = private_question(db_session, run)
        payload = correct_payload(question)
        if index:
            missed_ids.append(question['id'])
            if 'tile_ids' in payload:
                payload = {'tile_ids': payload['tile_ids'][::-1]}
            else:
                payload = {'choice_id': next(option['id'] for option in question['options'] if option['id'] != question['answer'])}
        run = client.post('/api/arcade/answer', json={'session_id': run['session_id'], 'question_id': question['id'], **payload}).json()
        assert run['feedback']['correct'] is (index == 0)
    assert run['done']

    retry = client.post(retry_path).json()
    assert retry['replay_of'] == run['session_id'] and retry['total'] == 3
    assert retry['mode'] == mode and retry['lesson_id'] is None and retry['remaining_seconds'] > 60
    rewards = []
    for question_id in missed_ids:
        assert retry['question']['id'] == question_id
        assert not {'answer', 'expected_spellings', 'reference'} & retry['question'].keys()
        db_session.expire_all()
        private = private_question(db_session, retry)
        retry = client.post('/api/arcade/answer', json={'session_id': retry['session_id'], 'question_id': question_id,
            **correct_payload(private)}).json()
        assert retry['feedback']['correct'] and retry['feedback']['completion_xp'] == 0
        rewards.append(retry['feedback']['xp_awarded'])
    assert retry['done'] and retry['correct'] == 3 and rewards == [5, 5, 5]
    assert client.post(f"/api/arcade/session/{retry['session_id']}/retry-missed").status_code == 409
    again = client.post(retry_path).json()
    private = private_question(db_session, again)
    duplicate = client.post('/api/arcade/answer', json={'session_id': again['session_id'], 'question_id': private['id'],
        **correct_payload(private)}).json()
    assert duplicate['feedback']['xp_awarded'] == 0


def test_concurrent_submissions_record_only_one_mistake(test_engine, db_session, monkeypatch):
    run = arcade.start_session(db_session, 'kannada', 'recognize', 'beginner')
    question = private_question(db_session, run)
    wrong = [option['id'] for option in question['options'] if option['id'] != question['answer']]
    rendezvous = Barrier(2, timeout=10)
    lookup = arcade.get_session
    thread = local()

    def synchronized_lookup(db, session_id, user_id=1):
        session = lookup(db, session_id, user_id)
        if not getattr(thread, 'seen', False):
            thread.seen = True
            rendezvous.wait()
        return session

    def submit(choice):
        with Session(test_engine) as db:
            return arcade.submit_answer(db, SimpleNamespace(session_id=run['session_id'], question_id=question['id'],
                choice_id=choice, tile_ids=None))

    monkeypatch.setattr(arcade, 'get_session', synchronized_lookup)
    with ThreadPoolExecutor(2) as workers:
        first, second = workers.map(submit, wrong[:2])
    assert first['answered'] == second['answered'] == 1
    assert first['feedback']['choice_id'] == second['feedback']['choice_id']
    assert db_session.query(ArcadeReview).one().mistakes == 1


def test_daily_challenge_resumes_and_records_one_completed_result(client, db_session, monkeypatch):
    clock = datetime(2026, 11, 20, 23, 0)
    monkeypatch.setattr(arcade, 'now_utc', lambda: clock)
    path = '/api/arcade/daily/kannada'
    started = client.post(path).json()
    run = started
    assert run['daily_date'] == '2026-11-20' and run['total'] == 5 and run['remaining_seconds'] == 3600
    missed = []
    modes = []
    for index in range(5):
        db_session.expire_all()
        private = private_question(db_session, run)
        modes.append(run['question']['mode'])
        payload = correct_payload(private)
        if index >= 2:
            missed.append(private['id'])
            payload = {'choice_id': next(option['id'] for option in private['options'] if option['id'] != private['answer'])}
        body = {'session_id': run['session_id'], 'question_id': private['id'], **payload}
        run = client.post('/api/arcade/answer', json=body).json()
        assert run['done'] is (index == 4)
        if index == 1:
            resumed = client.post(path).json()
            assert resumed['session_id'] == started['session_id'] and resumed['answered'] == 2
            assert resumed['progress'] == {'xp': 10, 'streak': 2, 'best_streak': 2, 'mistakes': []}
    assert tuple(modes) == daily_arcade.QUESTION_MODES
    recap = client.post(path).json()
    assert recap['done'] and recap['score'] == 200 and recap['progress']['xp'] == 10
    assert [item['question_id'] for item in recap['progress']['mistakes']] == missed
    stats = client.get('/api/arcade/stats/kannada').json()
    assert stats['daily']['history'] == [{'date': '2026-11-20', 'correct': 2, 'score': 200}]
    assert stats['daily']['status'] == 'completed' and stats['best_score'] == 0

    retry = client.post(f"/api/arcade/session/{recap['session_id']}/retry-missed").json()
    assert retry['total'] == 3 and retry['daily_date'] is None
    assert retry['question']['id'] == missed[0] and retry['question']['mode'] == 'meaning'
    assert client.get('/api/arcade/stats/kannada').json()['daily']['history'] == stats['daily']['history']
    unfinished = client.post('/api/arcade/daily/hindi').json()

    clock += timedelta(hours=1)
    expired = client.get(f"/api/arcade/session/{unfinished['session_id']}").json()
    assert expired['done'] and expired['answered'] == 0
    tomorrow = client.post(path).json()
    assert tomorrow['session_id'] != started['session_id'] and tomorrow['daily_date'] == '2026-11-21'
    assert client.get('/api/arcade/stats/kannada').json()['daily']['history'] == stats['daily']['history']
    assert not client.get('/api/arcade/stats/hindi').json()['daily']['history']


def test_daily_decks_use_five_distinct_words_in_each_language():
    day = datetime(2026, 11, 20).date()
    for language in ('hindi', 'marathi', 'bengali', 'kannada'):
        result = daily_arcade.deck(language, day)
        assert result == daily_arcade.deck(language, day)
        assert len({question['reference'] for question in result}) == 5


def test_daily_start_crossing_midnight_returns_today_round(db_session, monkeypatch):
    midnight = datetime(2026, 11, 21)
    times = iter((midnight - timedelta(milliseconds=1),))
    monkeypatch.setattr(arcade, 'now_utc', lambda: next(times, midnight))

    result = daily_arcade.start(db_session, 1, 'kannada')

    assert result['daily_date'] == '2026-11-21'
    assert not result['done'] and result['question'] is not None


def test_two_simultaneous_daily_starts_share_one_round(test_engine, db_session, monkeypatch):
    rendezvous = Barrier(2, timeout=10)
    create = arcade.create_session

    def synchronized_create(*args, **kwargs):
        rendezvous.wait()
        return create(*args, **kwargs)

    def start(_):
        with Session(test_engine) as db:
            return daily_arcade.start(db, 1, 'bengali')

    monkeypatch.setattr(arcade, 'create_session', synchronized_create)
    with ThreadPoolExecutor(2) as workers:
        first, second = workers.map(start, range(2))
    assert first['session_id'] == second['session_id']
    assert db_session.query(ArcadeSession).filter_by(mode='daily').count() == 1


def test_daily_challenge_finishes_after_five_misses(client, db_session):
    run = client.post('/api/arcade/daily/marathi').json()
    for index in range(5):
        db_session.expire_all()
        question = private_question(db_session, run)
        if question['mode'] == 'spell':
            tiles = correct_payload(question)['tile_ids']
            different = next(index for index, tile in enumerate(tiles) if question['tiles'][tile] != question['tiles'][tiles[0]])
            tiles[0], tiles[different] = tiles[different], tiles[0]
            payload = {'tile_ids': tiles}
        else:
            payload = {'choice_id': next(option['id'] for option in question['options'] if option['id'] != question['answer'])}
        run = client.post('/api/arcade/answer', json={'session_id': run['session_id'], 'question_id': question['id'], **payload}).json()
        assert not run['feedback']['correct'] and run['done'] is (index == 4)
    assert run['answered'] == 5 and len(run['progress']['mistakes']) == 5


def test_weekly_cup_saves_stages_awards_medal_and_resets_on_monday(client, db_session, monkeypatch):
    clock = datetime(2026, 11, 22, 23, 0)
    monkeypatch.setattr(arcade, 'now_utc', lambda: clock)
    endpoint = '/api/arcade/weekly/kannada'
    run = client.post(endpoint).json()
    identifier = run['session_id']
    unfinished = client.post('/api/arcade/weekly/hindi').json()
    assert run['weekly']['start'] == '2026-11-16' and run['remaining_seconds'] == 3600
    assert run['total'] == 9 and run['weekly']['medal'] is None
    for index in range(9):
        db_session.expire_all()
        question = private_question(db_session, run)
        assert run['question']['mode'] == arcade.WEEKLY_MODES[index // 3]
        assert not {'answer', 'expected_spellings', 'reference'} & run['question'].keys()
        payload = correct_payload(question)
        if index in (0, 1, 3, 4):
            payload = {'choice_id': next(option['id'] for option in question['options'] if option['id'] != question['answer'])}
        run = client.post('/api/arcade/answer', json={'session_id': identifier, 'question_id': question['id'], **payload}).json()
        assert run['done'] is (index == 8)
        if index == 3:
            resumed = client.post(endpoint).json()
            assert resumed['session_id'] == identifier and resumed['answered'] == 4
            assert [stage['answered'] for stage in resumed['weekly']['stages']] == [3, 1, 0]
            assert len(resumed['progress']['mistakes']) == 3

    assert run['weekly']['medal'] == 'bronze'
    assert [stage['correct'] for stage in run['weekly']['stages']] == [1, 1, 3]
    assert client.post(endpoint).json()['weekly'] == run['weekly']
    replay = client.post(f'/api/arcade/session/{identifier}/retry-missed').json()
    assert replay['total'] == 4 and replay['replay_of'] == identifier and 'weekly' not in replay
    stats = client.get('/api/arcade/stats/kannada').json()
    assert stats['best_score'] == 0
    assert stats['weekly']['history'] == [{'start': '2026-11-16', 'correct': 5, 'medal': 'bronze'}]
    assert stats['weekly']['status'] == 'completed' and stats['weekly']['end'] == '2026-11-23'
    assert stats['daily']['refresh_after_ms'] == 3_600_000

    clock += timedelta(hours=1)
    expired = client.get('/api/arcade/session/' + unfinished['session_id']).json()
    assert expired['done'] and expired['weekly']['medal'] is None and expired['question'] is None
    new_stats = client.get('/api/arcade/stats/kannada').json()['weekly']
    assert new_stats['status'] == 'new' and new_stats['history'] == stats['weekly']['history']
    next_week = client.post(endpoint).json()
    assert next_week['session_id'] != identifier and next_week['weekly']['start'] == '2026-11-23'
    assert not client.get('/api/arcade/stats/hindi').json()['weekly']['history']


def test_weekly_decks_cover_all_stages_without_repeating_words():
    monday = datetime(2026, 11, 23).date()
    for language in ('hindi', 'marathi', 'bengali', 'kannada'):
        questions = weekly_arcade.deck(language, monday)
        assert questions == weekly_arcade.deck(language, monday)
        assert len({q['reference'] for q in questions}) == len({q['id'] for q in questions}) == 9
        assert [q['mode'] for q in questions] == [mode for mode in arcade.WEEKLY_MODES for _ in range(3)]
        assert all(len(q['tiles']) >= 5 for q in questions[-3:])
    assert [arcade.weekly_medal(score) for score in range(10)] == [None] * 5 + ['bronze'] * 2 + ['silver'] * 2 + ['gold']


def test_forged_question_and_language_rejected(client):
    assert client.post("/api/arcade/start",json={"language":"unknown","mode":"recognize"}).status_code==422
    run=client.post("/api/arcade/start",json={"language":"hindi","mode":"recognize"}).json()
    assert client.post("/api/arcade/answer",json={"session_id":run["session_id"],"question_id":"fake","choice_id":"0"}).status_code==409
    assert client.get("/api/arcade/session/missing").status_code==404


def test_expanded_dataset_integrity():
    import sys
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"scripts"))
    from check_expanded_data import audit
    report=audit()
    assert report["transliteration_train_pairs"]>221040
    assert report["translation_teaching_rows"]>=900
    assert report["translation_source_overlap"]==0


def test_training_loader_filters_new_native_script_data(tmp_path):
    pytest.importorskip("torch")
    from ml.transliteration.dataset import TransliterationDataset
    path=tmp_path/"training.jsonl"
    rows=[{"roman":"ami","native":"আমি","language":"bengali"},{"roman":"main","devanagari":"मैं","language":"hi"}]
    path.write_text("\n".join(json.dumps(r,ensure_ascii=False) for r in rows),encoding="utf-8")
    bengali=TransliterationDataset(str(path),build_vocab=True,language="bengali")
    assert len(bengali)==1 and bengali.pairs[0][1]=="আমি"
