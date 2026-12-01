import { useEffect, useEffectEvent, useRef, useState } from 'react';
import { ArrowRight, BookOpen, Gamepad2, Layers3, Settings2, Timer, Trophy, Volume2, VolumeX, Zap } from 'lucide-react';
import { languages, arcadeLanguages, type Language } from '../../config/languages';
import { arcadeRequest, type ArcadeStats, type GameMode, type GameSession, type GameQuestion, type Difficulty, type Practice } from '../../services/arcade';
import { triggerConfetti } from '../../utils/confetti';
import { SoundEffectsManager } from '../../utils/soundEffects';
import { speech } from '../../utils/speechEngine';
import { ArcadeRound, type AnsweredTurn, type RoundProgress } from './ArcadeRound';
import { DailyChallenge } from './DailyChallenge';
import { WeeklyCup } from './WeeklyCup';
import { FoundationsCourse } from './FoundationsCourse';
import './arcade.css';

const modes = [
  {id: 'recognize', title: 'Word Match', description: 'Pick the native word that matches a Roman spelling.', icon: Layers3, color: 'mint'},
  {id: 'spell', title: 'Spelling Builder', description: 'Put scrambled letters in order to spell what you see.', icon: BookOpen, color: 'gold'},
  {id: 'meaning', title: 'Meaning Match', description: 'Match an English clue with its native meaning.', icon: Gamepad2, color: 'lilac'},
  {id: 'sprint', title: '60-second Sprint', description: 'Match as many words as you can before the clock runs out.', icon: Timer, color: 'rose'},
] as const;

const difficulties = {beginner: 'Beginner', intermediate: 'Intermediate', advanced: 'Advanced'} as const;
const topics = {all: 'All topics', daily: 'Daily life', places: 'Places', people: 'People', objects: 'Objects', nature: 'Nature', numbers: 'Numbers'} as const;
const initialProgress: RoundProgress = {streak: 0, bestStreak: 0, xp: 0, mistakes: []};
const arcadeSound = new SoundEffectsManager();

function savedProgress(value: GameSession): RoundProgress | undefined {
  return value.progress && {
    streak: value.progress.streak, bestStreak: value.progress.best_streak,
    xp: value.progress.xp, mistakes: value.progress.mistakes,
  };
}

interface SubmittedAnswer {
  question: GameQuestion;
  choiceId?: string;
  tileIds?: number[];
}

export function MultilingualArcade({initialLanguage, onProgressChange}: {initialLanguage: Language; onProgressChange?: () => void}) {
  const [language, setLanguage] = useState<Language>(languages[initialLanguage].arcade ? initialLanguage : arcadeLanguages[0][0]);
  const [stats, setStats] = useState<ArcadeStats | null>(null);
  const [run, setRun] = useState<GameSession | null>(null);
  const [turn, setTurn] = useState<AnsweredTurn | null>(null);
  const [progress, setProgress] = useState(initialProgress);
  const [bestBeforeRound, setBestBeforeRound] = useState<number | null>(null);
  const [tileIds, setTileIds] = useState<number[]>([]);
  const [pending, setPending] = useState<'start' | 'answer' | null>(null);
  const [unconfirmed, setUnconfirmed] = useState<SubmittedAnswer | null>(null);
  const [error, setError] = useState('');
  const [statsError, setStatsError] = useState('');
  const [seconds, setSeconds] = useState(0);
  const [refresh, setRefresh] = useState(0);
  const [difficulty, setDifficulty] = useState<Difficulty>('beginner');
  const [practice, setPractice] = useState<Practice>('mixed');
  const [topic, setTopic] = useState('all');
  const [sound, setSound] = useState(false);
  const request = useRef<AbortController | null>(null);
  const activeSession = useRef<string | null>(null);
  const clockDeadline = useRef(0);
  const completed = useRef<string | null>(null);
  const board = useRef<HTMLDivElement>(null);
  const lobbyHeading = useRef<HTMLHeadingElement>(null);

  const spec = languages[language];
  const languageStats = stats?.language === language ? stats : null;
  const daily = languageStats?.daily;
  const available = languageStats?.available_by_difficulty[difficulty];
  const due = languageStats?.review_due[difficulty];
  const dueCount = Object.values(due ?? {}).reduce((sum, count) => sum + count, 0);
  const personalBest = !!run && run.mode !== 'daily' && run.mode !== 'weekly'
    && bestBeforeRound !== null && run.score > bestBeforeRound;

  const saveAnswerView = (value: GameSession, submitted: SubmittedAnswer) => {
    const feedback = value.feedback;
    if (!feedback || feedback.question_id !== submitted.question.id) return false;
    const snapshot = savedProgress(value);
    const streak = snapshot?.streak ?? (feedback.correct ? progress.streak + 1 : 0);
    const xp = feedback.recorded_xp_awarded ?? feedback.xp_awarded;
    const completionXp = feedback.recorded_completion_xp ?? feedback.completion_xp ?? 0;
    const savedFeedback = {...feedback, xp_awarded: xp, completion_xp: completionXp};
    setProgress(snapshot ?? {
      streak,
      bestStreak: Math.max(streak, progress.bestStreak),
      xp: progress.xp + xp + completionXp,
      mistakes: feedback.correct ? progress.mistakes : [...progress.mistakes, savedFeedback],
    });
    setTurn({question: submitted.question, choiceId: feedback.choice_id ?? submitted.choiceId, feedback: savedFeedback});
    setRun(value);
    setUnconfirmed(null);
    if (sound) {
      if (!feedback.correct) arcadeSound.playErrorBuzz();
      else if (streak >= 3) arcadeSound.playComboFlame(streak);
      else arcadeSound.playSuccessChime();
    }
    return true;
  };

  const updateClock = (value: GameSession) => {
    const remaining = value.remaining_ms ?? value.remaining_seconds * 1000;
    clockDeadline.current = performance.now() + remaining;
    setSeconds(Math.ceil(remaining / 1000));
  };

  const syncExpiredRound = useEffectEvent((value: GameSession) => {
    updateClock(value);
    if (!unconfirmed || !saveAnswerView(value, unconfirmed)) {
      const snapshot = savedProgress(value);
      if (snapshot) setProgress(snapshot);
      setRun(value);
    }
    if (value.done) setUnconfirmed(null);
    setError('');
  });

  useEffect(() => () => {
    request.current?.abort();
    speech.stop();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setStatsError('');
    arcadeRequest<ArcadeStats>('stats/' + language, undefined, controller.signal)
      .then(value => { if (!controller.signal.aborted) setStats(value); })
      .catch((error: Error) => { if (!controller.signal.aborted) setStatsError(error.message); });
    return () => controller.abort();
  }, [language, refresh]);

  useEffect(() => {
    if (!daily || !Number.isFinite(daily.refresh_after_ms)) return;
    const timer = window.setTimeout(() => setRefresh(value => value + 1), daily.refresh_after_ms + 250);
    return () => window.clearTimeout(timer);
  }, [daily]);

  const sessionId = run?.session_id;
  const done = run?.done;
  useEffect(() => {
    if (sessionId) board.current?.scrollIntoView({block: 'start'});
  }, [sessionId]);

  useEffect(() => {
    if (!sessionId || done) return;
    const controller = new AbortController();
    let checking = false;
    let retryAfter = 0;
    const timer = window.setInterval(async () => {
      if (activeSession.current !== sessionId) return;
      const remaining = Math.max(0, Math.ceil((clockDeadline.current - performance.now()) / 1000));
      setSeconds(remaining);
      if (remaining || checking || request.current || Date.now() < retryAfter) return;
      checking = true;
      try {
        const value = await arcadeRequest<GameSession>('session/' + sessionId, undefined, controller.signal);
        if (!controller.signal.aborted && activeSession.current === sessionId) syncExpiredRound(value);
      } catch (error) {
        if (!controller.signal.aborted && activeSession.current === sessionId) {
          setError((error as Error).message);
          retryAfter = Date.now() + 5000;
        }
      } finally {
        checking = false;
      }
    }, 250);
    return () => { window.clearInterval(timer); controller.abort(); };
  }, [sessionId, done]);

  useEffect(() => {
    if (!run?.done || turn || completed.current === run.session_id) return;
    completed.current = run.session_id;
    setRefresh(value => value + 1);
    onProgressChange?.();
    if (personalBest && run.correct >= 3) {
      if (!window.matchMedia('(prefers-reduced-motion: reduce)').matches) triggerConfetti();
      if (sound) arcadeSound.playVictoryFanfare();
    }
  }, [run, turn, personalBest, onProgressChange, sound]);

  const openRound = async (path: string, body: object) => {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setPending('start');
    setError('');
    speech.stop();
    try {
      const value = await arcadeRequest<GameSession>(path, body, controller.signal);
      if (controller.signal.aborted) return;
      setBestBeforeRound(languageStats ? Math.max(languageStats.best_score, run?.score ?? 0) : null);
      setProgress(savedProgress(value) ?? initialProgress);
      setTileIds([]);
      setTurn(null);
      setUnconfirmed(null);
      activeSession.current = value.session_id;
      updateClock(value);
      setRun(value);
    } catch (error) {
      if (!controller.signal.aborted) setError((error as Error).message);
    } finally {
      if (request.current === controller) { request.current = null; setPending(null); }
    }
  };

  const start = (mode: GameMode, lessonId?: string, plan: Practice = practice) => openRound('start', {
    language, mode, difficulty, topic, practice: lessonId ? 'new' : plan, lesson_id: lessonId,
  });
  const retryMissed = (sourceId: string) => openRound(`session/${sourceId}/retry-missed`, {});

  const answer = async (choiceId?: string) => {
    const question = run?.question;
    if (!run || !question || run.done || turn || request.current || performance.now() >= clockDeadline.current) return;
    const submitted = unconfirmed ?? {question, choiceId, tileIds: (question.mode ?? run.mode) === 'spell' ? tileIds : undefined};
    const controller = new AbortController();
    request.current = controller;
    setError('');
    setPending('answer');
    try {
      const value = await arcadeRequest<GameSession>('answer', {
        session_id: run.session_id, question_id: submitted.question.id,
        ...(submitted.tileIds ? {tile_ids: submitted.tileIds} : {choice_id: submitted.choiceId}),
      }, controller.signal);
      if (controller.signal.aborted) return;
      if (!saveAnswerView(value, submitted)) throw new Error('The Arcade could not confirm that answer.');
    } catch (error) {
      if (controller.signal.aborted) return;
      const saved = await arcadeRequest<GameSession>('session/' + run.session_id, undefined, controller.signal).catch(() => null);
      if (controller.signal.aborted) return;
      if (saved) {
        updateClock(saved);
        if (saveAnswerView(saved, submitted)) return;
        if (saved.done || saved.question?.id !== submitted.question.id) {
          setRun(saved);
          const snapshot = savedProgress(saved);
          if (snapshot) setProgress(snapshot);
          setTileIds([]);
          setUnconfirmed(null);
          if (!saved.done) setError('The round moved to a new question.');
          return;
        }
      }
      setUnconfirmed(submitted);
      setError((error as Error).message);
    } finally {
      if (request.current === controller) { request.current = null; setPending(null); }
    }
  };

  const exit = () => {
    request.current?.abort();
    request.current = null;
    activeSession.current = null;
    speech.stop();
    setRun(null);
    setTurn(null);
    setUnconfirmed(null);
    setPending(null);
    setError('');
    setRefresh(value => value + 1);
    onProgressChange?.();
    requestAnimationFrame(() => lobbyHeading.current?.focus());
  };

  const pickTile = (index: number) => {
    if (sound) arcadeSound.playTileClick();
    setTileIds(ids => ids.includes(index) ? ids : [...ids, index]);
  };

  const soundButton = <button type="button" className="arcade-quiet-button" aria-label="Sound effects" aria-pressed={sound} onClick={() => {
    if (!sound) arcadeSound.playTileClick();
    setSound(!sound);
  }}>
    {sound ? <Volume2 size={17} aria-hidden="true" /> : <VolumeX size={17} aria-hidden="true" />} Sound {sound ? 'on' : 'off'}
  </button>;
  const replaySource = run?.replay_of;
  const mode = run?.mode;
  const playAgain = replaySource ? () => retryMissed(replaySource)
    : mode && mode !== 'daily' && mode !== 'weekly' ? () => start(mode, run?.lesson_id, run?.practice) : undefined;

  return <section className="language-arcade" aria-label="Multilingual language arcade">
    {run ? <div className="arcade-active" ref={board}>
      <div className="arcade-active-tools">{soundButton}</div>
      <ArcadeRound run={run} title={run.replay_of ? 'Mistake replay' : run.mode === 'weekly' ? 'Weekly Cup' : run.mode === 'daily' ? 'Daily Challenge' : run.lesson_id ? 'Lesson checkpoint' : modes.find(mode => mode.id === run.mode)!.title}
        busy={pending !== null} seconds={seconds} turn={turn} progress={progress} personalBest={personalBest} error={error}
        retryAnswer={!!unconfirmed}
        tileIds={tileIds} onTile={pickTile} onUndo={() => setTileIds(ids => ids.slice(0, -1))} onAnswer={answer}
        onNext={() => {
          speech.stop();
          setTurn(null);
          setTileIds([]);
          if (run.weekly?.medal) {
            if (!window.matchMedia('(prefers-reduced-motion: reduce)').matches) triggerConfetti();
            if (sound) arcadeSound.playVictoryFanfare();
          }
        }}
        onRetryMissed={() => retryMissed(run.session_id)}
        onReplay={playAgain}
        onReview={() => openRound('start', {language: run.language, mode: run.mode, difficulty: run.difficulty, practice: 'review'})}
        onExit={exit} />
    </div> : <>
      <header className="arcade-lobby">
        <div className="arcade-lobby-copy">
          <h2 ref={lobbyHeading} tabIndex={-1}>Language Arcade</h2>
          <p>Pick a quick game to practise words and build a streak.</p>
          <div className="arcade-lobby-controls">
            <label>Game language
              <select aria-label="Game language" value={language} disabled={pending !== null} onChange={event => {
                setLanguage(event.target.value as Language);
                setDifficulty('beginner');
                setTopic('all');
                setError('');
                speech.stop();
              }}>
                {arcadeLanguages.map(([id, item]) => <option key={id} value={id}>{item.label} · {item.native_name}</option>)}
              </select>
            </label>
            {soundButton}
          </div>
        </div>
        <aside className="arcade-profile" aria-label={`${spec.label} game progress`}>
          <div className="arcade-level"><Zap size={18} aria-hidden="true" /><strong>Level {languageStats?.level ?? '—'}</strong><span>{spec.label}</span></div>
          <progress aria-label="XP toward next level" max={100} value={(languageStats?.xp ?? 0) % 100} />
          {languageStats ? <p>{languageStats.xp.toLocaleString()} XP · {languageStats.next_level_xp - languageStats.xp} to next level</p>
            : !statsError && <p>Loading progress…</p>}
          {statsError && <div className="arcade-actions" role="alert">
            <p>Progress could not load.</p>
            <button className="arcade-quiet-button" onClick={() => setRefresh(value => value + 1)}>Retry progress</button>
          </div>}
          <p className="arcade-best"><Trophy size={16} aria-hidden="true" /> Best score <strong>{languageStats?.best_score.toLocaleString() ?? '—'}</strong></p>
          {!!languageStats?.mastered_items && <p>{languageStats.mastered_items} words mastered</p>}
          {!!languageStats?.badges.length && <p>{languageStats.badges.join(' · ')}</p>}
        </aside>
      </header>
      {languageStats?.weekly && <WeeklyCup cup={languageStats.weekly} busy={pending !== null} onStart={() => openRound(`weekly/${language}`, {})} />}
      <DailyChallenge daily={daily} busy={pending !== null} onStart={() => openRound(`daily/${language}`, {})} />
      <details className="arcade-settings">
        <summary><Settings2 size={17} aria-hidden="true" /><span>Round settings</span><small>{difficulties[difficulty]} · {practice === 'review' ? 'Due reviews' : practice === 'new' ? 'Fresh round' : 'Mixed practice'}</small></summary>
        <div className="arcade-settings-fields">
          <label>Difficulty
            <select aria-label="Game difficulty" value={difficulty} disabled={pending !== null} onChange={event => setDifficulty(event.target.value as Difficulty)}>
              {(Object.keys(difficulties) as Difficulty[]).map(level => <option key={level} value={level} disabled={!!languageStats && !Object.values(languageStats.available_by_difficulty[level]).some(count => count >= 4)}>{difficulties[level]}</option>)}
            </select>
          </label>
          <label>Practice plan<select aria-label="Practice plan" value={practice} disabled={pending !== null} onChange={event => setPractice(event.target.value as Practice)}>
            <option value="mixed">Mix fresh words and reviews</option><option value="new">Fresh round</option><option value="review">Due reviews only</option>
          </select></label>
          {difficulty === 'beginner' && practice !== 'review' && <label>Topic
            <select aria-label="Vocabulary topic" value={topic} disabled={pending !== null} onChange={event => setTopic(event.target.value)}>
              {Object.entries(topics).map(([id, label]) => <option key={id} value={id} disabled={id !== 'all' && !!languageStats && (languageStats.topic_counts[id] ?? 0) < 4}>{label}</option>)}
            </select>
          </label>}
        </div>
        <p>{difficulty === 'beginner' ? 'Beginner vocabulary is an editorial draft awaiting review.' : 'Corpus examples come from Google Dakshina and FLORES-200 (CC BY-SA 4.0).'}</p>
      </details>
      <div className="arcade-mode-heading"><h3>Pick a game</h3>{dueCount > 0 && <button className="arcade-quiet-button" aria-pressed={practice === 'review'} disabled={pending !== null} onClick={() => setPractice(practice === 'review' ? 'mixed' : 'review')}>{dueCount} due for review</button>}</div>
      <div className="arcade-modes">
        {modes.map(({id, title, description, icon: Icon, color}) => {
          const playable = practice === 'review' ? !!due?.[id] : available
            ? available[id] >= 4 : difficulty === 'beginner' && topic === 'all';
          return <button type="button" className="arcade-mode" data-color={color} key={id} disabled={pending !== null || !playable} onClick={() => start(id)}>
            <span className="arcade-mode-icon"><Icon size={22} aria-hidden="true" /></span>
            <strong>{title}</strong>
            <span>{description}</span>
            <span className="arcade-mode-action">{playable ? 'Start round' : practice === 'review' ? 'No due reviews' : languageStats ? 'Unavailable at this level' : 'Loading…'} <ArrowRight size={17} aria-hidden="true" /></span>
          </button>;
        })}
      </div>
      <FoundationsCourse language={language} completed={languageStats?.completed_lessons ?? []} disabled={pending !== null || !languageStats} onPractice={id => start('meaning', id)} />
    </>}
    {pending === 'start' && <p role="status" className="arcade-message">Starting your round…</p>}
    {error && !run && <div role="alert" className="arcade-message" data-error="true">{error}</div>}
  </section>;
}
