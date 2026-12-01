import { useEffect, useRef, type KeyboardEvent } from 'react';
import { ArrowLeft, ArrowRight, Check, Flame, Heart, ListChecks, RotateCcw, Timer, Trophy, Volume2, X } from 'lucide-react';
import { languages } from '../../config/languages';
import type { GameFeedback, GameQuestion, GameSession } from '../../services/arcade';
import { speech } from '../../utils/speechEngine';
import { CupMedalLabel, CupStages, cupStageName } from './WeeklyCup';

export interface AnsweredTurn {
  question: GameQuestion;
  choiceId?: string;
  feedback: GameFeedback;
}

export interface RoundProgress {
  streak: number;
  bestStreak: number;
  xp: number;
  mistakes: GameFeedback[];
}

interface ArcadeRoundProps {
  run: GameSession;
  title: string;
  seconds: number;
  busy: boolean;
  turn: AnsweredTurn | null;
  progress: RoundProgress;
  personalBest: boolean;
  error: string;
  retryAnswer: boolean;
  tileIds: number[];
  onTile: (index: number) => void;
  onUndo: () => void;
  onAnswer: (choiceId?: string) => void;
  onNext: () => void;
  onRetryMissed: () => void;
  onReplay?: () => void;
  onReview: () => void;
  onExit: () => void;
}

export function ArcadeRound({run, title, seconds, busy, turn, progress, personalBest, error, retryAnswer, tileIds,
  onTile, onUndo, onAnswer, onNext, onRetryMissed, onReplay, onReview, onExit}: ArcadeRoundProps) {
  const promptRef = useRef<HTMLHeadingElement>(null);
  const continueRef = useRef<HTMLButtonElement>(null);
  const resultRef = useRef<HTMLHeadingElement>(null);
  const retryRef = useRef<HTMLButtonElement>(null);
  const question = turn?.question ?? run.question;
  const feedback = turn?.feedback;
  const spec = languages[run.language];
  const mode = question?.mode ?? run.mode;
  const spelling = mode === 'spell';
  const sprint = run.mode === 'sprint' && !run.replay_of;
  const missedCount = progress.mistakes.length;
  const finished = run.done && !turn;
  const expired = seconds === 0;
  const locked = busy || !!turn || run.done || expired || retryAnswer;
  const tiles = question?.tiles ?? [];
  const canSubmitSpelling = !locked && tiles.length > 0 && tileIds.length === tiles.length;

  useEffect(() => {
    if (busy) return;
    if (finished) resultRef.current?.focus({preventScroll: true});
    else if (feedback) continueRef.current?.focus();
    else if (retryAnswer && !expired) retryRef.current?.focus();
    else promptRef.current?.focus({preventScroll: true});
  }, [busy, finished, question?.id, feedback?.question_id, retryAnswer, expired]);

  const handleShortcut = (event: KeyboardEvent<HTMLElement>) => {
    if (event.repeat || event.altKey || event.ctrlKey || event.metaKey || event.nativeEvent.isComposing || locked || !question) return;
    const target = event.target as HTMLElement;
    if (target.closest('input, select, textarea, [contenteditable="true"]')) return;

    if (spelling) {
      if (event.key === 'Backspace' && tileIds.length) {
        event.preventDefault();
        onUndo();
      } else if (event.key === 'Enter' && canSubmitSpelling && target === promptRef.current) {
        event.preventDefault();
        onAnswer();
      } else if (/^[a-z]$/i.test(event.key)) {
        const index = tiles.findIndex((tile, i) => tile.toLowerCase() === event.key.toLowerCase() && !tileIds.includes(i));
        if (index !== -1) {
          event.preventDefault();
          onTile(index);
        }
      }
    } else if (/^[1-4]$/.test(event.key)) {
      const choice = question.options?.[Number(event.key) - 1];
      if (choice) {
        event.preventDefault();
        onAnswer(choice.id);
      }
    }
  };

  const meter = `${run.answered} of ${run.total} answered`;
  const percent = run.answered / Math.max(1, run.total) * 100;
  const currentStage = run.weekly?.stages.find(stage => stage.mode === mode);
  const nextStage = turn && run.weekly?.stages.find(stage => stage.mode === run.question?.mode && stage.mode !== mode);
  const resultNote = run.weekly ? (run.answered === run.total ? 'Cup result saved.' : 'This Cup has ended. A new Cup is available in the lobby.')
    : run.daily_date ? (run.answered === run.total ? 'Daily result saved.' : 'A new Daily Challenge is available.')
    : run.replay_of && run.correct === run.total ? 'You corrected every missed item!'
    : personalBest ? `New ${spec.label} personal best!` : run.lives === 0 ? 'Three misses ended the round.'
    : expired ? 'Time’s up. Your answers are saved.' : 'Your progress is saved.';

  return <section className="arcade-board" aria-label={title} onKeyDown={handleShortcut}>
    <header className="arcade-board-header">
      <button className="arcade-quiet-button" onClick={onExit}>
        <ArrowLeft size={16} aria-hidden="true" /> Game lobby
      </button>
      <div className="arcade-board-heading">
        <span>{spec.label} · {run.difficulty}</span>
        <h2>{title}</h2>
      </div>
      {run.mode !== 'daily' && run.mode !== 'weekly' && <div className="arcade-lives" aria-label={`${run.lives} lives remaining`}>
        {[0, 1, 2].map(life => <Heart key={life} size={16} data-filled={life < run.lives} aria-hidden="true" />)}
      </div>}
    </header>

    <div className="arcade-hud">
      <div><span>Score</span><strong>{run.score.toLocaleString()}</strong></div>
      <div data-hot={progress.streak >= 3}><span><Flame size={14} aria-hidden="true" /> Streak</span><strong>{progress.streak}</strong></div>
      {sprint && <div data-hot={seconds <= 10}>
        <span><Timer size={14} aria-hidden="true" /> Time left</span><strong>{seconds}s</strong>
      </div>}
      <div className="arcade-round-meter">
        <span>{meter}</span>
        <progress aria-label="Round progress" max={100} value={percent} />
      </div>
    </div>
    {run.weekly && <div className="arcade-cup-board-stages">
      <CupStages stages={run.weekly.stages} currentMode={currentStage?.mode} results={finished} />
    </div>}

    {finished ? <div className="arcade-result arcade-reveal">
      <div className="arcade-result-icon"><Trophy size={30} aria-hidden="true" /></div>
      <h3 ref={resultRef} tabIndex={-1}>Round complete</h3>
      {run.weekly?.medal && <CupMedalLabel medal={run.weekly.medal} />}
      <p>{resultNote}</p>
      <dl className="arcade-result-stats">
        <div><dt>Correct</dt><dd>{run.correct}/{run.answered}</dd></div>
        <div><dt>Best streak</dt><dd>{progress.bestStreak}</dd></div>
        <div><dt>XP earned</dt><dd>+{progress.xp}</dd></div>
      </dl>
      <div className="arcade-actions">
        {missedCount > 0 && <button className="arcade-primary-button" onClick={onRetryMissed} disabled={busy}>
          <RotateCcw size={17} aria-hidden="true" /> Retry {missedCount} missed {missedCount === 1 ? 'item' : 'items'}
        </button>}
        {onReplay && <button className={missedCount ? 'arcade-quiet-button' : 'arcade-primary-button'} onClick={onReplay} disabled={busy}>Play again</button>}
        {run.mode !== 'daily' && run.mode !== 'weekly' && !run.lesson_id && missedCount > 0 && <button className="arcade-quiet-button" onClick={onReview} disabled={busy}>
          <ListChecks size={17} aria-hidden="true" /> Practice due reviews
        </button>}
      </div>
      {!!progress.mistakes.length && <details className="arcade-mistakes">
        <summary>Words to revisit · {progress.mistakes.length}</summary>
        <ul>{progress.mistakes.map(({question_id, reference, roman}) => <li key={question_id}>
          <span lang={spec.iso} className="font-devanagari">{reference}</span>
          {roman && <span>{roman}</span>}
          <button className="arcade-quiet-button" onClick={() => speech.speak(reference, run.language)} aria-label={`Listen to ${reference}`}>
            <Volume2 size={16} aria-hidden="true" />
          </button>
        </li>)}</ul>
      </details>}
    </div> : question && <div className="arcade-question" key={question.id}>
      <div className="arcade-prompt">
        <p>{spelling ? 'Build the Roman spelling' : mode === 'meaning' ? `Find the ${spec.label} meaning` : 'Choose the native spelling'}</p>
        <h3 ref={promptRef} tabIndex={-1} lang={spelling ? spec.iso : undefined} className={spelling ? 'font-devanagari' : ''}>{question.prompt}</h3>
      </div>
      {spelling ? <div className="arcade-spelling">
        <div className="arcade-spelling-built" aria-label="Built spelling" aria-live="polite">
          {tiles.map((_, index) => <span key={index} data-filled={index < tileIds.length}>{tiles[tileIds[index]] ?? '·'}</span>)}
        </div>
        <div className="arcade-tiles">{tiles.map((tile, index) => <button key={index} type="button" disabled={locked || tileIds.includes(index)}
          aria-label={`Tile ${index+1}: ${tile}`} onClick={() => { onTile(index); promptRef.current?.focus({preventScroll: true}); }}>{tile}</button>)}</div>
        {!feedback && <div className="arcade-actions">
          <button className="arcade-quiet-button" disabled={locked || !tileIds.length} onClick={() => { onUndo(); promptRef.current?.focus({preventScroll: true}); }} aria-keyshortcuts="Backspace">Undo</button>
          <button className="arcade-primary-button" disabled={!canSubmitSpelling} onClick={() => onAnswer()}>Check spelling</button>
        </div>}
      </div> : <div className="arcade-choices">{question.options?.map((option, index) => {
        const result = feedback && (option.text === feedback.reference ? 'correct' : option.id === turn?.choiceId ? 'missed' : undefined);
        return <button key={option.id} disabled={locked} data-result={result} aria-keyshortcuts={`${index+1}`} onClick={() => onAnswer(option.id)}>
          <kbd aria-hidden="true">{index+1}</kbd><span lang={spec.iso} className="font-devanagari">{option.text}</span>
          {result === 'correct' && <Check size={18} aria-label="Correct choice" />}
          {result === 'missed' && <X size={18} aria-label="Your choice" />}
        </button>;
      })}</div>}

      {feedback && <div className="arcade-feedback arcade-reveal" data-correct={feedback.correct}>
        <div role="status">
          <strong>{feedback.correct ? progress.streak >= 3 ? `${progress.streak} in a row!` : 'Nice work!' : 'The correct answer'}</strong>
          {feedback.xp_awarded > 0 && <span className="arcade-xp-gain"> +{feedback.xp_awarded} XP</span>}
          {feedback.lesson_completed && <p>Lesson checkpoint passed{feedback.completion_xp ? ` · +${feedback.completion_xp} XP` : ''}</p>}
          {!feedback.correct || spelling ? <p lang={spec.iso} className="font-devanagari">{feedback.reference}</p> : null}
          {feedback.roman && <small>{feedback.roman}</small>}
        </div>
        <div className="arcade-actions">
          <button className="arcade-quiet-button" onClick={() => speech.speak(feedback.reference, run.language)}>
            <Volume2 size={17} aria-hidden="true" /> Listen
          </button>
          <button ref={continueRef} className="arcade-primary-button" onClick={onNext}>
            {run.done ? 'See round result' : nextStage ? `Start ${cupStageName(nextStage.mode)}` : 'Next question'} <ArrowRight size={17} aria-hidden="true" />
          </button>
        </div>
      </div>}
      {busy && <p role="status" className="arcade-key-hint">Checking answer…</p>}
      {!feedback && !busy && seconds === 0 && <p role="status" className="arcade-key-hint">Checking round result…</p>}
      {!locked && <p className="arcade-key-hint">{spelling ? 'Type to pick tiles · Backspace to undo' : 'Press 1–4 to choose an answer'}</p>}
    </div>}
    {error && <div role="alert" className="arcade-message arcade-round-error" data-error="true">
      <span>{error}</span>
      {retryAnswer && seconds > 0 && <button ref={retryRef} className="arcade-primary-button" disabled={busy} onClick={() => onAnswer()}>Retry answer</button>}
    </div>}
  </section>;
}
