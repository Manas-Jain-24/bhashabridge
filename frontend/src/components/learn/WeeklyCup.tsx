import { ArrowRight, BookOpen, Check, Gamepad2, Layers3, Medal, Trophy } from 'lucide-react';
import type { CupMedal, CupStage, WeeklyCupStats } from '../../services/arcade';

const modes = {
  recognize: {name: 'Word Match', icon: Layers3},
  meaning: {name: 'Meaning Match', icon: Gamepad2},
  spell: {name: 'Spelling Builder', icon: BookOpen},
};
const dateLabel = new Intl.DateTimeFormat(undefined, {month: 'short', day: 'numeric', timeZone: 'UTC'});

export function cupStageName(mode: CupStage['mode']) {
  return modes[mode].name;
}

export function CupMedalLabel({medal}: {medal: CupMedal}) {
  return <span className="arcade-cup-medal" data-medal={medal}>
    <Medal size={17} aria-hidden="true" /> {medal} medal
  </span>;
}

export function CupStages({stages, currentMode, results = false}: {
  stages: CupStage[]; currentMode?: CupStage['mode']; results?: boolean;
}) {
  return <ol className="arcade-cup-stages" aria-label="Weekly Cup stages">
    {stages.map(({mode, answered, total, correct}) => {
      const {name, icon: Icon} = modes[mode];
      return <li key={mode} aria-current={mode === currentMode ? 'step' : undefined}>
        {answered === total && !results ? <Check size={18} aria-hidden="true" /> : <Icon size={18} aria-hidden="true" />}
        <div><strong>{name}</strong><span>{results ? `${correct}/${total} correct` : `${answered}/${total} answered`}</span></div>
      </li>;
    })}
  </ol>;
}

export function WeeklyCup({cup, busy, onStart}: {cup: WeeklyCupStats; busy: boolean; onStart: () => void}) {
  const latest = cup.history.find(result => result.start === cup.start);
  const total = cup.stages.reduce((count, stage) => count + stage.total, 0);
  const currentMode = cup.status === 'in_progress' ? cup.stages.find(stage => stage.answered < stage.total)?.mode : undefined;
  const end = dateLabel.format(new Date(`${cup.end}T00:00:00Z`));

  return <section className="arcade-cup" aria-labelledby="arcade-cup-title">
    <div className="arcade-cup-intro">
      <div className="arcade-cup-icon"><Trophy size={25} aria-hidden="true" /></div>
      <div>
        <h3 id="arcade-cup-title">Weekly Cup</h3>
        <p>{latest ? <>Finished this week · {latest.correct}/{total} correct {latest.medal && <CupMedalLabel medal={latest.medal} />}</>
          : `${total} questions across three stages. Resets ${end} at 00:00 UTC.`}</p>
      </div>
      <button className="arcade-primary-button arcade-cup-button" onClick={onStart} disabled={busy}>
        {cup.status === 'completed' ? 'View Cup result' : cup.status === 'in_progress' ? 'Resume Weekly Cup' : 'Enter Weekly Cup'}
        <ArrowRight size={17} aria-hidden="true" />
      </button>
    </div>
    <CupStages stages={cup.stages} currentMode={currentMode} results={cup.status === 'completed'} />
    <div className="arcade-cup-targets" aria-label="Medal targets">
      {(['bronze', 'silver', 'gold'] as const).map(medal => <span key={medal}>
        <CupMedalLabel medal={medal} /> <strong>{cup.medals[medal]}/{total}</strong>
      </span>)}
    </div>
    <details className="arcade-daily-history arcade-cup-history">
      <summary>Cup history <span>{cup.history.length} completed {cup.history.length === 1 ? 'cup' : 'cups'}</span></summary>
      {cup.history.length ? <ul>{cup.history.map(result => <li key={result.start}>
        <time dateTime={result.start}>Week of {dateLabel.format(new Date(`${result.start}T00:00:00Z`))}</time>
        <strong>{result.correct}/{total} correct</strong>
        {result.medal && <CupMedalLabel medal={result.medal} />}
      </li>)}</ul> : <p>Finish a Cup to see your result here.</p>}
    </details>
  </section>;
}
