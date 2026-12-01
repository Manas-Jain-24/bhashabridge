import {apiFetch} from './http';
import type { Language } from '../config/languages';
export type GameMode = 'recognize' | 'spell' | 'meaning' | 'sprint';
export type RoundMode = GameMode | 'daily' | 'weekly';
export type Difficulty = 'beginner' | 'intermediate' | 'advanced';
export type Practice = 'mixed' | 'new' | 'review';
export interface GameQuestion { id: string; prompt: string; source: string; options?: {id: string; text: string}[]; tiles?: string[]; mode?: GameMode; }
export interface GameFeedback { question_id: string; choice_id?: string | null; correct: boolean; reference: string; roman: string; xp_awarded: number; lesson_completed?: boolean; completion_xp?: number; recorded_xp_awarded?: number; recorded_completion_xp?: number; }
export type CupMedal = 'gold' | 'silver' | 'bronze';
export interface CupStage { mode: Exclude<GameMode, 'sprint'>; total: number; answered: number; correct: number; }
export interface GameSession { session_id: string; language: Language; mode: RoundMode; difficulty: Difficulty; practice: Practice; lesson_id?: string; replay_of?: string | null; daily_date?: string | null; weekly?: {start: string; stages: CupStage[]; medal: CupMedal | null}; progress?: {streak: number; best_streak: number; xp: number; mistakes: GameFeedback[]}; score: number; correct: number; answered: number; total: number; lives: number; remaining_seconds: number; remaining_ms?: number; done: boolean; question: GameQuestion | null; feedback?: GameFeedback; }
type CalendarStatus = 'new' | 'in_progress' | 'completed';
export interface DailyChallengeStats { date: string; status: CalendarStatus; answered: number; total: number; refresh_after_ms: number; history_days: number; history: {date: string; correct: number; score: number}[]; }
export interface WeeklyCupStats { start: string; end: string; status: CalendarStatus; stages: CupStage[]; medals: Record<CupMedal, number>; history: {start: string; correct: number; medal: CupMedal | null}[]; }
export interface ArcadeStats { language: Language; xp: number; level: number; next_level_xp: number; correct_first_awards: number; best_score: number; badges: string[]; available: Record<GameMode, number>; available_by_difficulty: Record<Difficulty, Record<GameMode, number>>; review_due: Record<Difficulty, Record<GameMode,number>>; mastered_items: number; completed_lessons: string[]; topic_counts:Record<string,number>; daily?: DailyChallengeStats; weekly?: WeeklyCupStats; }
export async function arcadeRequest<T>(path: string, body?: object, signal?: AbortSignal): Promise<T> {
  const controller = new AbortController();
  const cancel = () => controller.abort();
  if (signal?.aborted) cancel();
  else signal?.addEventListener('abort', cancel, {once: true});
  let timedOut = false;
  const timer = window.setTimeout(() => { timedOut = true; cancel(); }, 12000);
  try {
    const response = await apiFetch('/api/arcade/' + path, {method: body ? 'POST' : 'GET',
      signal: controller.signal,
      headers: body ? {'Content-Type':'application/json'} : undefined, body: body ? JSON.stringify(body) : undefined});
    if (!response.ok) {
      const data = await response.json().catch(() => null);
      throw new Error(typeof data?.detail === 'string' ? data.detail : 'The Arcade request failed. Please retry.');
    }
    return await response.json();
  } catch (error) {
    if (timedOut && !signal?.aborted) throw new Error('The Arcade took too long to reply. Please retry.');
    throw error;
  } finally {
    window.clearTimeout(timer);
    signal?.removeEventListener('abort', cancel);
  }
}
