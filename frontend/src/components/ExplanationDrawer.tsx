import {useEffect, useRef, useState} from 'react';
import {ArrowRight, BookOpen, Check, Volume2, X} from 'lucide-react';
import {languages, type Language} from '../config/languages';
import type {AnalyzeResponse, LessonSpan, LessonStep} from '../types';
import {speech} from '../utils/speechEngine';
import {useDialog} from '../utils/useDialog';
import './explanation.css';

const origins = {grammar: 'Grammar', vocabulary: 'Starter vocabulary', context: 'AI explanation'};
const AUDIO_ERROR = 'bhashabridge:speech-error';

function Sentence({text, roman, language, highlight, label}: {
  text: string; roman?: string; language: Language; highlight?: LessonSpan; label: string;
}) {
  const end = highlight ? highlight.start + highlight.text.length : 0;
  return <div className="why-sentence">
    <div className="why-sentence-heading">
      <span>{label}</span>
      <button type="button" className="why-icon" onClick={() => speech.speak(text, language)}
        aria-label={`Listen to ${label}`}><Volume2 size={17} aria-hidden="true" /></button>
    </div>
    <p className="font-devanagari" lang={languages[language].iso}>{highlight ? <>
      {text.slice(0, highlight.start)}<mark>{highlight.text}</mark>{text.slice(end)}
    </> : text}</p>
    {roman && <small>{roman}</small>}
  </div>;
}

function QuickCheck({step, language}: {step: LessonStep; language: Language}) {
  const [selection, setSelection] = useState<string | null>(null);
  const [revealed, setRevealed] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { heading.current?.focus(); }, []);
  const check = step.check;
  if (!check) return null;
  const correct = selection === check.answer;
  return <div className="why-check">
    <h3 ref={heading} tabIndex={-1}>Quick check</h3>
    <p>What does <strong lang={languages[language].iso} className="font-devanagari">{step.target.text}</strong> mean here?</p>
    <div className="why-check-options" role="group" aria-label="Answer choices">
      {check.choices.map(choice => {
        const result = (revealed || correct) && choice === check.answer ? 'correct' : selection === choice ? 'incorrect' : undefined;
        return <button type="button" key={choice} aria-pressed={selection === choice}
          data-result={result} onClick={() => {setSelection(choice); setRevealed(false);}}>
          {result === 'correct' && <Check size={16} aria-hidden="true" />}
          <span>{choice}</span>
        </button>;
      })}
    </div>
    <p role="status">{revealed ? `Answer: ${check.answer}.` : correct ? 'Correct.' : selection ? 'Try another answer or reveal it.' : ''}</p>
    {!correct && <button type="button" className="why-link" onClick={() => setRevealed(!revealed)}>{revealed ? 'Hide answer' : 'Reveal answer'}</button>}
  </div>;
}

function LessonContent({data, onChooseMeaning}: {data: AnalyzeResponse; onChooseMeaning?: (text: string) => void}) {
  const [selected, setSelected] = useState(0);
  const [view, setView] = useState<'compare' | 'practice' | 'examples'>('compare');
  const [exampleIndex, setExampleIndex] = useState(0);
  const [showExample, setShowExample] = useState(false);
  const [audioNotice, setAudioNotice] = useState('');
  useEffect(() => {
    const showError = (event: Event) => setAudioNotice((event as CustomEvent<string>).detail);
    window.addEventListener(AUDIO_ERROR, showError);
    return () => window.removeEventListener(AUDIO_ERROR, showError);
  }, []);
  const source = data.detected_language as Language;
  const target = data.target_language as Language;
  const steps = data.lesson_steps ?? [];
  const step = steps[selected];
  const practiceSteps = steps.filter(item => item.check);
  const [practiceIndex, setPracticeIndex] = useState(0);
  const practice = practiceSteps[practiceIndex];
  const examples = data.examples.filter(example => example.source_sentence !== data.native_text || example.target_sentence !== data.translation_native);
  const example = examples[exampleIndex];
  const sourceLabel = languages[source].label;
  const targetLabel = languages[target].label;

  return <>
    <nav className="why-views" aria-label="Lesson views">
      <button type="button" aria-pressed={view === 'compare'} onClick={() => setView('compare')}>Compare</button>
      {practice && <button type="button" aria-pressed={view === 'practice'} onClick={() => setView('practice')}>Quick check</button>}
      {example && <button type="button" aria-pressed={view === 'examples'} onClick={() => setView('examples')}>Examples</button>}
    </nav>
    {audioNotice && <p className="why-audio-status" role="status">{audioNotice}</p>}

    {view === 'compare' && <div className="why-content">
      {data.meaning_note && <section className="why-insight">
        <h3>Possible readings</h3>
        <p>{data.meaning_note}</p>
        {data.meaning_alternatives?.map(reading => <div key={reading.source_text}>
          {onChooseMeaning ? <button type="button" className="why-link" onClick={() => onChooseMeaning(reading.source_text)}>{reading.label}</button> : <strong>{reading.label}</strong>}
          {reading.translation_native && <p lang={languages[target].iso} className="font-devanagari">{reading.translation_native}</p>}
        </div>)}
      </section>}
      {steps.length > 0 && <div className="why-topics" role="group" aria-label="What to highlight">
        {steps.map((item, index) => <button type="button" key={index} aria-pressed={index === selected}
          onClick={() => setSelected(index)}>{item.title}</button>)}
      </div>}
      <div className="why-pair">
        <Sentence text={data.native_text} roman={data.roman_text} language={source} highlight={step?.source} label={`source in ${sourceLabel}`} />
        <Sentence text={data.translation_native} roman={data.translation_roman} language={target} highlight={step?.target} label={`translation in ${targetLabel}`} />
      </div>
      {step ? <section className="why-insight" aria-live="polite">
        <span>{origins[step.kind]}</span>
        <h3>{step.title}</h3>
        <p>{step.explanation}</p>
        {step.check && <button type="button" className="why-action" onClick={() => {
          setPracticeIndex(practiceSteps.indexOf(step)); setView('practice');
        }}>Try this phrase <ArrowRight size={17} aria-hidden="true" /></button>}
      </section> : !data.meaning_note && <p className="why-note">A phrase-level lesson is unavailable for this sentence. You can compare and listen to the full sentences above.</p>}
    </div>}

    {view === 'practice' && practice && <div className="why-content">
      <QuickCheck key={practiceIndex} step={practice} language={target} />
      {practiceSteps.length > 1 && <div className="why-pager">
        <span>{practiceIndex + 1} of {practiceSteps.length}</span>
        <button type="button" className="why-link" onClick={() => setPracticeIndex((practiceIndex + 1) % practiceSteps.length)}>Next phrase</button>
      </div>}
    </div>}

    {view === 'examples' && example && <div className="why-content">
      <div className="why-pair">
        <Sentence text={example.source_sentence} language={source} label={`example in ${sourceLabel}`} />
        {showExample ? <Sentence text={example.target_sentence} roman={example.target_roman} language={target} label={`example in ${targetLabel}`} />
          : <button type="button" className="why-reveal" onClick={() => setShowExample(true)}>Reveal {targetLabel} translation</button>}
      </div>
      {showExample && example.english_translation && <p className="why-note">{example.english_translation}</p>}
      {examples.length > 1 && <div className="why-pager">
        <span>{exampleIndex + 1} of {examples.length}</span>
        <button type="button" className="why-link" onClick={() => {
          setShowExample(false); setExampleIndex((exampleIndex + 1) % examples.length);
        }}>Next example</button>
      </div>}
    </div>}
  </>;
}

export function ExplanationDrawer({isOpen, onClose, data, onChooseMeaning}: {
  isOpen: boolean; onClose: () => void; data: AnalyzeResponse | null; onChooseMeaning?: (text: string) => void;
}) {
  const open = isOpen && data !== null;
  const dialog = useDialog(open);

  useEffect(() => {
    if (!open) return;
    const closeOnEscape = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose(); };
    window.addEventListener('keydown', closeOnEscape);
    return () => window.removeEventListener('keydown', closeOnEscape);
  }, [open, onClose]);

  useEffect(() => {
    if (open) return () => speech.stop();
  }, [open]);

  if (!open || !data) return null;
  return <div className="why-overlay" onClick={event => { if (event.target === event.currentTarget) onClose(); }}>
    <div ref={dialog} role="dialog" aria-modal="true" aria-labelledby="why-title" tabIndex={-1} className="why-drawer">
      <header className="why-header">
        <BookOpen size={23} aria-hidden="true" />
        <h2 id="why-title">Why is this sentence different?</h2>
        <button type="button" className="why-icon" aria-label="Close sentence lesson" onClick={onClose}><X size={21} aria-hidden="true" /></button>
      </header>
      <LessonContent key={JSON.stringify([data.detected_language, data.target_language, data.native_text, data.translation_native, data.lesson_steps])} data={data} onChooseMeaning={onChooseMeaning} />
    </div>
  </div>;
}
