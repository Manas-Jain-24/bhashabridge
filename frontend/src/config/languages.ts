import config from '../../../shared/languages.json';
export const languages = config;
export type Language = keyof typeof languages;
export const languageEntries = Object.entries(languages) as [Language, typeof languages[Language]][];
export const translationTargets = (source: Language) => languages[source].translation_targets as Language[];
export const arcadeLanguages = languageEntries.filter(([, spec]) => spec.arcade);
