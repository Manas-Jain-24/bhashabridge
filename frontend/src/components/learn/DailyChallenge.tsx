import { ArrowRight, CalendarDays, Check } from 'lucide-react';
import type { DailyChallengeStats } from '../../services/arcade';

const dayLabel = new Intl.DateTimeFormat(undefined, {month: 'short', day: 'numeric', timeZone: 'UTC'});

export function DailyChallenge({daily, busy, onStart}: {daily?: DailyChallengeStats; busy: boolean; onStart: () => void}) {
  const completed = daily?.status === 'completed';
  const active = daily?.status === 'in_progress';
  const today = completed ? daily.history.find(entry => entry.date === daily.date) : undefined;

  return <section className="arcade-daily" aria-labelledby="arcade-daily-title">
    <div className="arcade-daily-main">
      <div className="arcade-daily-icon"><CalendarDays size={23} aria-hidden="true" /></div>
      <div>
        <h3 id="arcade-daily-title">Daily Challenge</h3>
        <p>{completed && today ? `Completed today · ${today.correct}/${daily.total} correct` : active
          ? `${daily.answered} of ${daily.total} answered` : 'Five questions mixing word match, spelling, and meaning.'}</p>
      </div>
      <button className="arcade-primary-button" disabled={busy} onClick={onStart}>
        {completed ? 'View daily result' : active ? 'Resume daily challenge' : 'Play daily challenge'}
        {completed ? <Check size={17} aria-hidden="true" /> : <ArrowRight size={17} aria-hidden="true" />}
      </button>
    </div>
    {daily && <details className="arcade-daily-history">
      <summary>Daily history <span>{daily.history.length} completed in {daily.history_days} days</span></summary>
      {daily.history.length ? <ul>{daily.history.map(entry => <li key={entry.date}>
        <time dateTime={entry.date}>{dayLabel.format(new Date(`${entry.date}T00:00:00Z`))}</time>
        <strong>{entry.score} pts</strong>
      </li>)}</ul> : <p>Your finished challenges will appear here.</p>}
      <p>A new challenge opens at midnight UTC.</p>
    </details>}
  </section>;
}
