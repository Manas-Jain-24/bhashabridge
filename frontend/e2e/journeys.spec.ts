import {test,expect,type Page} from '@playwright/test';
import {readFileSync} from 'node:fs';

const starterVocabulary = JSON.parse(readFileSync(new URL('../../data/lessons/starter_vocabulary.json', import.meta.url), 'utf8')) as {
  words: {kannada: [string, string]; english: string}[];
};

test.beforeEach(async ({page}) => {
  await page.route('https://fonts.googleapis.com/**', route => route.fulfill({contentType: 'text/css', body: ''}));
});

async function register(page:Page) {
  await page.goto('/');
  await page.getByRole('button',{name:'Create an account',exact:true}).click();
  await page.getByLabel('Username',{exact:true}).fill('qa_'+crypto.randomUUID().replaceAll('-','').slice(0,20));
  await page.getByLabel('Password',{exact:true}).fill('A browser test password 123!');
  await page.getByRole('button',{name:'Create account',exact:true}).click();
  await expect(page.getByLabel('Sentence to translate')).toBeVisible();
}
async function greeting(page:Page) {
  await page.getByLabel('Translation',{exact:true}).selectOption('local');
  await page.getByLabel('Sentence to translate').fill('नमस्ते!');
  const pending=page.waitForResponse(r=>r.url().endsWith('/api/analyze'));
  await page.getByRole('button',{name:'Translate',exact:true}).click();
  const response=await pending;expect(response.ok()).toBeTruthy();
  await expect(page.getByRole('table')).toBeVisible();
  return response.json();
}

test('account, local translation, language swap and correction proposal',async({page})=>{
  await register(page);
  const data=await greeting(page);
  expect(data.context_status).toBe('reviewed');
  expect(data.vocabulary[0].target_roman).not.toBe(data.vocabulary[0].meaning);
  await page.getByRole('button',{name:'Report a translation issue'}).click();
  await page.getByLabel('What seems wrong?').fill('Browser test draft. No human review.');
  await page.getByRole('button',{name:'Submit unreviewed report'}).click();
  await page.getByLabel('Proposed native translation').fill('नमस्कार!');
  await page.getByLabel('Reason / review note').fill('An unreviewed example proposal.');
  await page.getByRole('button',{name:'Save unreviewed proposal'}).click();
  await expect(page.getByRole('heading',{name:/— proposed/})).toBeVisible();
  await expect(page.getByRole('button',{name:'Record human review'})).toHaveCount(0);
  await page.getByRole('button',{name:'Close review queue'}).click();
  await page.getByRole('button',{name:'Swap languages'}).click();
  await expect(page.getByLabel('Sentence to translate')).toHaveValue(data.translation_native);
  await expect(page.getByLabel('I speak',{exact:true})).toHaveValue('marathi');
  await page.getByRole('button',{name:'Sign out',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Sign in to BhashaBridge'})).toBeVisible();
});

test('outage, malformed response and late response cannot replace newer input',async({page})=>{
  await register(page);const baseline=await greeting(page);
  await page.route('**/api/analyze',route=>route.fulfill({status:503,json:{detail:'Service unavailable for this test.'}}));
  await page.getByLabel('Sentence to translate').fill('Failure test');
  await page.getByRole('button',{name:'Translate',exact:true}).click();
  await expect(page.getByText('Service unavailable for this test.',{exact:true})).toBeVisible();
  await page.unroute('**/api/analyze');
  await page.route('**/api/analyze',route=>route.fulfill({json:{translation_native:{invalid:true}}}));
  await page.getByRole('button',{name:'Translate',exact:true}).click();
  await expect(page.getByText('The server returned an incomplete translation. Please retry.')).toBeVisible();
  await page.unroute('**/api/analyze');
  let started!:()=>void;let release!:()=>void;
  const pending=new Promise<void>(resolve=>{started=resolve;});
  const gate=new Promise<void>(resolve=>{release=resolve;});
  await page.route('**/api/analyze',async route=>{started();await gate;try{await route.fulfill({json:{...baseline,english_meaning:'STALE_RESULT'}});}catch{}});
  await page.getByRole('button',{name:'Translate',exact:true}).click();await pending;
  await page.getByLabel('Sentence to translate').fill('Replacement input');
  await page.getByLabel('Translation',{exact:true}).selectOption('hybrid');release();
  await expect(page.getByText('STALE_RESULT',{exact:false})).toHaveCount(0);
  await page.getByLabel('Sentence to translate').fill('');
  await expect(page.getByRole('button',{name:'Translate',exact:true})).toBeDisabled();
});

test('mobile preview, long URL wrapping, missing English and clipboard failure',async({page,context})=>{
  await page.setViewportSize({width:390,height:844});await register(page);const baseline=await greeting(page);
  await page.getByLabel('Sentence to translate').fill('Main kal ghar jaunga lekin mere paas samay kam hai aur mujhe apna kaam poora karna hai');
  await expect(page.getByText('Spelling estimate:',{exact:true})).toBeVisible();
  const geometry=await page.evaluate(()=>({bottom:document.querySelector('#main-sentence-input')!.getBoundingClientRect().bottom,
    top:[...document.querySelectorAll('span')].find(e=>e.textContent==='Spelling estimate:')!.parentElement!.getBoundingClientRect().top}));
  expect(geometry.top).toBeGreaterThanOrEqual(geometry.bottom);
  await page.route('**/api/analyze',route=>route.fulfill({json:{...baseline,model_source:'indictrans2-320m-neural',context_status:'unavailable',
    quality_note:'Gemini assistance is unavailable. Showing the local translation without contextual interpretation.',
    translation_native:'नमस्कार https://example.org/'+('longsegment'.repeat(35)),english_meaning:'',english_meaning_source:'unavailable'}}));
  await page.getByLabel('Translation',{exact:true}).selectOption('hybrid');
  await page.getByRole('button',{name:'Translate',exact:true}).click();
  await expect(page.getByRole('status').filter({hasText:'Gemini assistance is unavailable'})).toBeVisible();
  await expect(page.getByRole('button',{name:'Copy English meaning',exact:true})).toBeDisabled();
  await page.evaluate(()=>Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:()=>Promise.reject(new Error('denied'))}}));
  await page.getByRole('button',{name:'Copy translation',exact:true}).click();
  await expect(page.getByText('Copy was blocked by the browser. Select the translation text to copy it.')).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy();
});

test('dialog traps keyboard focus and restores it when closed',async({page})=>{
  await register(page);await greeting(page);
  const opener=page.getByRole('button',{name:'Why is this sentence different?',exact:true});
  await opener.click();const dialog=page.getByRole('dialog');await expect(dialog).toBeVisible();
  const first=dialog.locator('button').first();await first.focus();await page.keyboard.press('Shift+Tab');
  expect(await dialog.evaluate(el=>el.contains(document.activeElement))).toBeTruthy();
  await page.keyboard.press('Escape');await expect(dialog).toHaveCount(0);await expect(opener).toBeFocused();
});

test('sentence lesson preserves the full pair and gives interactive feedback on mobile', async ({page}) => {
  await page.setViewportSize({width: 320, height: 740});
  await register(page);
  const data = await greeting(page);
  await page.getByRole('button', {name: /^Advanced Native Script Only/}).click();
  await expect(page.getByLabel('Script', {exact: true})).toHaveValue('devanagari');
  await page.getByRole('button', {name: /^both$/i}).click();
  await expect(page.getByLabel('Script', {exact: true})).toHaveValue('both');
  await expect(page.getByText(/Roman Marathi \(Latin Script\)/)).toBeVisible();
  const opener = page.getByRole('button', {name: 'Why is this sentence different?', exact: true});
  await opener.click();
  const dialog = page.getByRole('dialog', {name: 'Why is this sentence different?'});
  await expect(dialog.locator('[lang="hi"]').first()).toHaveText(data.native_text);
  await expect(dialog.locator('[lang="mr"]').first()).toHaveText(data.translation_native);
  await expect(dialog.locator('mark')).toHaveText(['नमस्ते', 'नमस्कार']);
  expect(await dialog.evaluate(element => element.scrollWidth <= element.clientWidth)).toBeTruthy();
  await dialog.getByRole('button', {name: 'Try this phrase'}).click();
  await expect(dialog.getByRole('heading', {name: 'Quick check'})).toBeFocused();
  await dialog.getByRole('button', {name: 'please', exact: true}).click();
  await expect(dialog.getByRole('status')).toHaveText('Try another answer or reveal it.');
  await dialog.getByRole('button', {name: 'Reveal answer'}).click();
  await expect(dialog.getByRole('status')).toHaveText('Answer: hello.');
  await dialog.getByRole('button', {name: 'hello', exact: true}).click();
  await expect(dialog.getByRole('status')).toHaveText('Correct.');
  await page.keyboard.press('Escape');
  await expect(opener).toBeFocused();
});

test('Why displays contextual model readings and submits the selected rephrasing', async ({page}) => {
  await register(page);
  const baseline = await greeting(page);
  const original = 'मैं कल आऊँ?';
  const alternate = 'क्या मैं आने वाले दिन आऊँ?';
  await page.route('**/api/analyze', route => {
    const text = route.request().postDataJSON().text;
    return route.fulfill({json: text === original ? {...baseline, native_text: original,
      translation_native: 'मी उद्या येऊ का?', lesson_steps: [], context_status: 'assisted',
      meaning_note: 'The time depends on the intended reading.',
      meaning_alternatives: [{label: 'A later day', source_text: alternate, translation_native: 'मी पुढच्या दिवशी येऊ का?'}],
    } : {...baseline, native_text: alternate, translation_native: 'मी पुढच्या दिवशी येऊ का?', lesson_steps: []}});
  });
  await page.getByLabel('Sentence to translate').fill(original);
  await page.getByRole('button', {name: 'Translate', exact: true}).click();
  await page.getByRole('button', {name: 'Why is this sentence different?', exact: true}).click();
  const dialog = page.getByRole('dialog', {name: 'Why is this sentence different?'});
  await expect(dialog.getByText('मी पुढच्या दिवशी येऊ का?', {exact: true})).toBeVisible();
  await dialog.getByRole('button', {name: 'A later day'}).click();
  await expect(page.getByLabel('Sentence to translate')).toHaveValue(alternate);
  await expect(dialog.locator('p[lang="mr"]')).toHaveText('मी पुढच्या दिवशी येऊ का?');
  await expect(dialog.getByRole('heading', {name: 'Possible readings'})).toHaveCount(0);
});

test('Bengali learning round completes with server-owned score',async({page})=>{
  await register(page);await page.getByRole('button',{name:'Learn & Play Hub',exact:true}).click();
  await page.getByLabel('Game language').selectOption('bengali');
  const start=page.getByRole('button',{name:/Word Match.*Start round/});await expect(start).toBeEnabled({timeout:30000});
  const response=page.waitForResponse(r=>r.url().endsWith('/api/arcade/start'));await start.click();
  let run=await(await response).json();
  for(let i=0;i<10&&!run.done;i++) {
    const option=run.question.options[0];
    const reply=page.waitForResponse(r=>r.url().endsWith('/api/arcade/answer'));
    await page.getByRole('button',{name:option.text,exact:true}).click();
    run=await(await reply).json();
    if(!run.done) await page.getByRole('button',{name:/Next/}).click();
  }
  expect(run.done).toBeTruthy();expect(run.score).toBeGreaterThanOrEqual(0);
  await page.getByRole('button',{name:'See round result'}).click();
  await expect(page.getByText(/Round complete/)).toBeVisible();
});

test('missing speech voice gives a usable fallback',async({page})=>{
  await page.addInitScript(()=>Object.defineProperty(window,'speechSynthesis',{configurable:true,value:{getVoices:()=>[],cancel:()=>{},speak:()=>{throw new Error('No voice should be invoked');},onvoiceschanged:null}}));
  await register(page);await greeting(page);
  await page.getByRole('button',{name:'Listen in Marathi',exact:true}).click();
  await expect(page.getByRole('alert').filter({hasText:'Audio is unavailable'})).toBeVisible();
});

test('Kannada beta shows the translation and starter course on mobile', async ({page}) => {
  await page.setViewportSize({width: 390, height: 844});
  await page.addInitScript(() => Object.defineProperty(window, 'speechSynthesis', {
    configurable: true, value: {getVoices: () => [], cancel: () => {}, onvoiceschanged: null},
  }));
  await register(page);
  const baseline = await greeting(page);
  const source = page.getByLabel('I speak', {exact: true});
  const target = page.getByLabel('I want to learn', {exact: true});
  await source.selectOption('kannada');
  await expect(target).toHaveValue('hindi');
  await page.getByRole('button', {name: 'Swap languages'}).click();
  await expect(source).toHaveValue('hindi');
  await expect(target).toHaveValue('kannada');
  await page.route('**/api/analyze', route => {
    expect(route.request().postDataJSON()).toMatchObject({source_language: 'hindi', target_language: 'kannada'});
    return route.fulfill({json: {...baseline, target_language: 'kannada', context_status: 'local_only',
      translation_native: 'ನನಗೆ ನೀರು ಬೇಕು.', translation_roman: 'nanage neeru beku.', english_meaning: '',
      english_meaning_source: 'unavailable', model_source: 'indictrans2-320m-neural'}});
  });
  await page.getByLabel('Sentence to translate').fill('मुझे पानी चाहिए।');
  await page.getByRole('button', {name: 'Translate', exact: true}).click();
  await expect(page.locator('[lang="kn"]').getByText('ನನಗೆ ನೀರು ಬೇಕು.', {exact: true})).toBeVisible();
  await expect(page.getByText('nanage neeru beku.', {exact: true})).toBeVisible();
  await page.getByRole('button', {name: 'Listen in Kannada', exact: true}).click();
  await expect(page.getByRole('alert').filter({hasText: 'Audio is unavailable'})).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
  await page.getByRole('button', {name: 'Open learning hub', exact: true}).click();
  await expect(page.getByRole('heading', {name: 'Kannada Foundations'})).toBeVisible();
  await expect(page.getByText('0/3 checkpoints passed · 12 everyday phrases')).toBeVisible();
});

test('Arcade keyboard play carries a streak into the recap and opens due reviews', async ({page}) => {
  await page.emulateMedia({reducedMotion: 'reduce'});
  await register(page);
  await page.getByRole('button', {name: 'Learn & Play Hub', exact: true}).click();

  const words = ['पाणी', 'चहा', 'आकाश', 'मीठ'];
  const roman = ['paani', 'chaha', 'aakaash', 'meeth'];
  const question = (index: number) => ({id: `test-${index}`, prompt: roman[index], source: 'Playwright fixture',
    options: words.map((_, option) => ({id: `${option}`, text: words[(index + option) % words.length]}))});
  const session = (answered: number, practice = 'mixed') => ({session_id: 'test-round', language: 'marathi', mode: 'recognize',
    difficulty: 'beginner', practice, score: Math.min(3, answered) * 100, correct: Math.min(3, answered),
    answered, total: 4, lives: answered === 4 ? 2 : 3, remaining_seconds: 900, done: answered === 4,
    question: answered === 4 ? null : question(answered)});

  await page.route('**/api/arcade/start', route => {
    const {mode, practice} = route.request().postDataJSON();
    return mode === 'recognize' ? route.fulfill({json: session(0, practice)}) : route.fallback();
  });
  await page.route('**/api/arcade/answer', route => {
    const {question_id, choice_id} = route.request().postDataJSON();
    const index = Number(question_id.split('-')[1]);
    expect(choice_id).toBe(index === 3 ? '1' : '0');
    return route.fulfill({json: {...session(index + 1), feedback: {question_id, correct: index !== 3,
      reference: words[index], roman: roman[index], xp_awarded: index === 3 ? 0 : 5}}});
  });

  await page.getByRole('button', {name: /Word Match.*Start round/}).click();
  for (let index = 0; index < 4; index++) {
    await expect(page.getByRole('heading', {name: roman[index], exact: true})).toBeFocused();
    await page.keyboard.press(index === 3 ? '2' : '1');
    if (index === 2) await expect(page.getByText('3 in a row!', {exact: true})).toBeVisible();
    if (index === 3) {
      await expect(page.locator('button[data-result="missed"]')).toContainText('पाणी');
      await expect(page.locator('button[data-result="correct"]')).toContainText('मीठ');
    }
    await expect(page.getByRole('button', {name: index === 3 ? 'See round result' : 'Next question'})).toBeFocused();
    await page.keyboard.press('Enter');
  }

  await expect(page.getByRole('heading', {name: 'Round complete'})).toBeFocused();
  await expect(page.getByText('+15', {exact: true})).toBeVisible();
  await page.getByText('Words to revisit · 1', {exact: true}).click();
  await expect(page.getByRole('button', {name: 'Listen to मीठ'})).toBeVisible();
  const reviewRequest = page.waitForRequest(request => request.url().endsWith('/api/arcade/start'));
  await page.getByRole('button', {name: 'Practice due reviews'}).click();
  expect((await reviewRequest).postDataJSON().practice).toBe('review');
  await expect(page.getByRole('heading', {name: 'paani', exact: true})).toBeFocused();
  await page.getByRole('button', {name: 'Game lobby'}).click();
  await expect(page.getByRole('heading', {name: 'Language Arcade'})).toBeFocused();
});

test('Arcade restores a saved spelling answer and XP after losing the reply', async ({page}) => {
  await register(page);
  await page.getByRole('button', {name: 'Learn & Play Hub', exact: true}).click();
  await page.getByText('Round settings', {exact: true}).click();
  await page.getByLabel('Vocabulary topic').selectOption('numbers');
  const starting = page.waitForResponse(response => response.url().endsWith('/api/arcade/start'));
  await page.getByRole('button', {name: /Spelling Builder.*Start round/}).click();
  const run = await (await starting).json();
  const spellings: Record<string, string> = {'एक': 'ek', 'दोन': 'don', 'तीन': 'teen', 'चार': 'chaar', 'पाच': 'paach', 'सहा': 'saha'};
  const prompt = page.getByRole('heading', {name: run.question.prompt, exact: true});
  const firstTile = page.getByRole('button', {name: /^Tile 1:/});
  await firstTile.click();
  await expect(prompt).toBeFocused();
  await expect(firstTile).toBeDisabled();
  await page.keyboard.press('Backspace');
  await expect(firstTile).toBeEnabled();

  let posts = 0;
  await page.route('**/api/arcade/answer', async route => {
    posts += 1;
    const response = await route.fetch();
    expect(response.ok()).toBeTruthy();
    expect((await response.json()).feedback.xp_awarded).toBe(5);
    await route.abort('failed');
  });
  for (const letter of spellings[run.question.prompt]) await page.keyboard.press(letter);
  await expect(page.getByRole('button', {name: 'Check spelling'})).toBeEnabled();
  await page.keyboard.press('Enter');
  await expect(page.getByText('+5 XP', {exact: true})).toBeVisible();
  await expect(page.getByText('1 of 6 answered', {exact: true})).toBeVisible();
  expect(posts).toBe(1);
});

test('Arcade retries the original choice after both save and recovery fail', async ({page}) => {
  await register(page);
  await page.getByRole('button', {name: 'Learn & Play Hub', exact: true}).click();
  const question = {id: 'retry-question', prompt: 'paani', source: 'Browser fixture', options: [{id: '0', text: 'पाणी'}, {id: '1', text: 'घर'}]};
  const run = {session_id: 'retry-session', language: 'marathi', mode: 'recognize', difficulty: 'beginner', practice: 'mixed',
    answered: 0, correct: 0, score: 0, total: 1, lives: 3, done: false, remaining_seconds: 30, question};
  await page.route('**/api/arcade/start', route => route.fulfill({json: run}));
  await page.route('**/api/arcade/session/retry-session', route => route.abort('failed'));
  const choices: string[] = [];
  await page.route('**/api/arcade/answer', async route => {
    choices.push(route.request().postDataJSON().choice_id);
    if (choices.length === 1) return route.fulfill({status: 502, body: 'Gateway unavailable'});
    return route.fulfill({json: {...run, done: true, answered: 1, correct: 1, score: 100, question: null,
      feedback: {question_id: question.id, choice_id: '0', correct: true, reference: 'पाणी', roman: 'paani', xp_awarded: 0, recorded_xp_awarded: 5}}});
  });
  await page.getByRole('button', {name: /Word Match.*Start round/}).click();
  await expect(page.getByRole('heading', {name: 'paani'})).toBeFocused();
  await page.keyboard.press('1');
  await expect(page.getByRole('button', {name: 'Retry answer'})).toBeFocused();
  await expect(page.getByRole('alert').filter({hasText: 'The Arcade request failed'})).toBeVisible();
  await page.keyboard.press('2');
  await page.keyboard.press('Enter');
  await expect(page.getByText('+5 XP', {exact: true})).toBeVisible();
  expect(choices).toEqual(['0', '0']);
});

test('Arcade Sprint keeps feedback when the timer expires during a save', async ({page}) => {
  await register(page);
  await page.getByRole('button', {name: 'Learn & Play Hub', exact: true}).click();
  const question = {id: 'sprint-first', prompt: 'paani', source: 'Browser fixture', options: [{id: '0', text: 'पाणी'}, {id: '1', text: 'घर'}]};
  const run = {session_id: 'sprint-session', language: 'marathi', mode: 'sprint', difficulty: 'beginner', practice: 'mixed',
    answered: 0, correct: 0, score: 0, total: 2, lives: 3, done: false, remaining_seconds: 3, remaining_ms: 2500, question};
  await page.route('**/api/arcade/start', route => route.fulfill({json: run}));
  const saved = {...run, answered: 1, correct: 1, score: 100, question: {...question, id: 'sprint-next', prompt: 'ghar'},
    feedback: {question_id: question.id, correct: true, reference: 'पाणी', roman: 'paani', xp_awarded: 5}};
  let release!: () => void;
  const held = new Promise<void>(resolve => {release = resolve;});
  let posts = 0;
  let polls = 0;
  await page.route('**/api/arcade/answer', async route => {
    posts += 1;
    await held;
    await route.fulfill({json: saved});
  });
  await page.route('**/api/arcade/session/sprint-session', route => {
    polls += 1;
    return route.fulfill({json: {...saved, done: true, remaining_seconds: 0, remaining_ms: 0, question: null}});
  });
  await page.getByRole('button', {name: /60-second Sprint.*Start round/}).click();
  await expect(page.getByRole('heading', {name: 'paani'})).toBeFocused();
  await page.keyboard.press('1');
  await page.keyboard.press('2');
  await expect(page.getByText('0s', {exact: true})).toBeVisible();
  expect(posts).toBe(1);
  expect(polls).toBe(0);
  release();
  await expect(page.getByRole('button', {name: 'See round result'})).toBeVisible();
  await expect(page.getByText('+5 XP', {exact: true})).toBeVisible();
  await page.getByRole('button', {name: 'See round result'}).click();
  await expect(page.getByRole('heading', {name: 'Round complete'})).toBeVisible();
  expect(polls).toBe(1);
});

test('Arcade can exit a pending save and ignore its late reply', async ({page}) => {
  await register(page);
  await page.getByRole('button', {name: 'Learn & Play Hub', exact: true}).click();
  let round = 0;
  await page.route('**/api/arcade/start', route => {
    round += 1;
    return route.fulfill({json: {session_id: `exit-${round}`, language: 'marathi', mode: 'recognize', difficulty: 'beginner', practice: 'mixed',
      answered: 0, correct: 0, score: 0, total: 2, lives: 3, done: false, remaining_seconds: 30,
      question: {id: `question-${round}`, prompt: round === 1 ? 'paani' : 'ghar', source: 'Browser fixture', options: [{id: '0', text: 'पाणी'}]}}});
  });
  let release!: () => void;
  const held = new Promise<void>(resolve => {release = resolve;});
  const outgoing = page.waitForRequest(request => request.url().endsWith('/api/arcade/answer'));
  await page.route('**/api/arcade/answer', async route => {
    await held;
    await route.fulfill({json: {session_id: 'exit-1', done: true, answered: 1, score: 100, feedback: {question_id: 'question-1',
      correct: true, reference: 'पाणी', roman: 'paani', xp_awarded: 5}}}).catch(() => {});
  });
  const start = page.getByRole('button', {name: /Word Match.*Start round/});
  await start.click();
  await expect(page.getByRole('heading', {name: 'paani'})).toBeFocused();
  await page.keyboard.press('1');
  await outgoing;
  try {
    await page.getByRole('button', {name: 'Game lobby'}).click();
    await start.click();
    await expect(page.getByRole('heading', {name: 'ghar'})).toBeFocused();
  } finally {
    release();
  }
  await expect(page.getByRole('heading', {name: 'ghar'})).toBeVisible();
  await expect(page.getByText('+5 XP', {exact: true})).toHaveCount(0);
});

test('Kannada Arcade replay drills only the missed items and can replay them again', async ({page}) => {
  await page.emulateMedia({reducedMotion: 'reduce'});
  await register(page);
  await page.getByRole('button', {name: 'Learn & Play Hub', exact: true}).click();
  await page.getByLabel('Game language').selectOption('kannada');
  await page.getByText('Round settings', {exact: true}).click();
  await page.getByLabel('Vocabulary topic').selectOption('numbers');
  const initial = page.waitForResponse(response => response.url().endsWith('/api/arcade/start'));
  await page.getByRole('button', {name: /Word Match.*Start round/}).click();
  let round = await (await initial).json();
  const answers: Record<string, string> = {ondu: 'ಒಂದು', eradu: 'ಎರಡು', mooru: 'ಮೂರು', naalku: 'ನಾಲ್ಕು', aidu: 'ಐದು', aaru: 'ಆರು'};
  const missed: string[] = [];
  const respond = async (text: string) => {
    const pending = page.waitForResponse(response => response.url().endsWith('/api/arcade/answer'));
    await page.getByRole('button', {name: text, exact: true}).click();
    const response = await pending;
    expect(response.ok()).toBeTruthy();
    return response.json();
  };
  for (let index = 0; index < 3; index++) {
    const {id, prompt, options} = round.question;
    missed.push(id);
    round = await respond(options.find((option: {text: string}) => option.text !== answers[prompt]).text);
    await page.getByRole('button', {name: round.done ? 'See round result' : 'Next question'}).click();
  }

  const replayUrl = `/api/arcade/session/${round.session_id}/retry-missed`;
  const replaying = page.waitForResponse(response => response.url().endsWith(replayUrl));
  await page.getByRole('button', {name: 'Retry 3 missed items'}).click();
  round = await (await replaying).json();
  await expect(page.getByRole('heading', {name: 'Mistake replay'})).toBeVisible();
  expect(round.total).toBe(3);
  for (const id of missed) {
    expect(round.question.id).toBe(id);
    round = await respond(answers[round.question.prompt]);
    await page.getByRole('button', {name: round.done ? 'See round result' : 'Next question'}).click();
  }
  await expect(page.getByText('You corrected every missed item!', {exact: true})).toBeVisible();
  await expect(page.getByText('+15', {exact: true})).toBeVisible();
  const repeating = page.waitForResponse(response => response.url().endsWith(replayUrl));
  await page.getByRole('button', {name: 'Play again', exact: true}).click();
  expect((await (await repeating).json()).question.id).toBe(missed[0]);
});

test('Kannada Daily Challenge resumes after reload and keeps one result after practice', async ({page}) => {
  await page.setViewportSize({width: 320, height: 740});
  await register(page);
  const enterArcade = async () => {
    await page.getByRole('button', {name: 'Open learning hub', exact: true}).click();
    await page.getByLabel('Game language').selectOption('kannada');
  };
  await enterArcade();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
  const dailyUrl = '/api/arcade/daily/kannada';
  const startDaily = async (label: string) => {
    const pending = page.waitForResponse(response => response.url().endsWith(dailyUrl));
    await page.getByRole('button', {name: label, exact: true}).click();
    const response = await pending;
    expect(response.ok()).toBeTruthy();
    return response.json();
  };

  let round = await startDaily('Play daily challenge');
  const originalId = round.session_id;
  const answer = async (question: {id: string; prompt: string; mode: string; options?: {text: string}[]}, miss = false) => {
    const entry = starterVocabulary.words.find(row => question.prompt === (
      question.mode === 'spell' ? row.kannada[0] : question.mode === 'meaning' ? row.english : row.kannada[1]));
    expect(entry).toBeDefined();
    const pending = page.waitForResponse(response => response.url().endsWith('/api/arcade/answer'));
    if (question.mode === 'spell') {
      await expect(page.getByRole('heading', {name: question.prompt, exact: true})).toBeFocused();
      for (const letter of entry!.kannada[1]) await page.keyboard.press(letter);
      await page.getByRole('button', {name: 'Check spelling'}).click();
    } else {
      const choice = miss ? question.options!.find(option => option.text !== entry!.kannada[0])!.text : entry!.kannada[0];
      await page.getByRole('button', {name: choice, exact: true}).click();
    }
    const response = await pending;
    expect(response.ok()).toBeTruthy();
    const value = await response.json();
    await page.getByRole('button', {name: value.done ? 'See round result' : 'Next question'}).click();
    return value;
  };
  await answer(round.question);
  await page.reload();
  await enterArcade();
  round = await startDaily('Resume daily challenge');
  expect(round.session_id).toBe(originalId);
  expect(round.answered).toBe(1);
  await expect(page.getByText('Time left', {exact: true})).toHaveCount(0);

  let missedId = '';
  for (let index = 1; index < 5; index++) {
    if (index === 2) missedId = round.question.id;
    round = await answer(round.question, index === 2);
  }
  await expect(page.getByText('Daily result saved.', {exact: true})).toBeVisible();
  await expect(page.getByText('+20', {exact: true})).toBeVisible();
  expect(round.score).toBe(400);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();

  const replaying = page.waitForResponse(response => response.url().endsWith(`/session/${originalId}/retry-missed`));
  await page.getByRole('button', {name: 'Retry 1 missed item'}).click();
  const replay = await (await replaying).json();
  expect(replay.question.id).toBe(missedId);
  await answer(replay.question);
  await expect(page.getByText('You corrected every missed item!', {exact: true})).toBeVisible();
  await page.getByRole('button', {name: 'Game lobby'}).click();
  await page.getByText(/^Daily history/).click();
  await expect(page.getByText('400 pts', {exact: true})).toBeVisible();
  await expect(page.getByText('1 completed in 14 days', {exact: true})).toBeVisible();

  const completed = await startDaily('View daily result');
  expect(completed.session_id).toBe(originalId);
  await expect(page.getByText('+20', {exact: true})).toBeVisible();
});

test('Daily Challenge lobby refreshes across midnight without a reload', async ({page}) => {
  await page.clock.install({time: new Date('2026-11-20T17:00:00Z')});
  await register(page);
  let nextDay = false;
  await page.route('**/api/arcade/stats/marathi', async route => {
    const response = await route.fetch();
    const stats = await response.json();
    const history = [{date: '2026-11-20', correct: 4, score: 400}];
    await route.fulfill({response, json: {...stats, daily: {...stats.daily, history,
      date: nextDay ? '2026-11-21' : '2026-11-20', status: nextDay ? 'new' : 'completed', answered: nextDay ? 0 : 5,
      refresh_after_ms: nextDay ? 86400000 : 7200000}}});
  });
  await page.getByRole('button', {name: 'Learn & Play Hub', exact: true}).click();
  await expect(page.getByRole('button', {name: 'View daily result'})).toBeVisible({timeout: 15000});
  nextDay = true;
  await page.clock.fastForward(2 * 60 * 60 * 1000 + 1000);
  await expect(page.getByRole('button', {name: 'Play daily challenge'})).toBeVisible({timeout: 6000});
});

test('Weekly Cup advances through stages, resumes after reload and records its medal', async ({page}) => {
  await page.setViewportSize({width: 320, height: 740});
  await page.emulateMedia({reducedMotion: 'reduce'});
  await register(page);
  const openKannada = async () => {
    await page.getByRole('button', {name: 'Open learning hub', exact: true}).click();
    await page.getByLabel('Game language').selectOption('kannada');
  };
  const openCup = async (label: string) => {
    const pending = page.waitForResponse(response => response.url().endsWith('/api/arcade/weekly/kannada'));
    await page.getByRole('button', {name: label, exact: true}).click();
    const response = await pending;
    expect(response.ok()).toBeTruthy();
    return response.json();
  };

  await openKannada();
  let round = await openCup('Enter Weekly Cup');
  const sessionId = round.session_id;
  const currentStage = page.getByRole('list', {name: 'Weekly Cup stages'}).locator('[aria-current="step"]');
  await expect(currentStage).toContainText('Word Match');
  for (let index = 0; index < 9; index++) {
    const {prompt, mode, options} = round.question;
    const entry = starterVocabulary.words.find(row => prompt === (
      mode === 'spell' ? row.kannada[0] : mode === 'meaning' ? row.english : row.kannada[1]));
    expect(entry).toBeDefined();
    const pending = page.waitForResponse(response => response.url().endsWith('/api/arcade/answer'));
    if (mode === 'spell') {
      await expect(page.getByRole('heading', {name: prompt, exact: true})).toBeFocused();
      for (const letter of entry!.kannada[1]) await page.keyboard.press(letter);
      await page.getByRole('button', {name: 'Check spelling', exact: true}).click();
    } else {
      const answer = index === 0 ? options.find((option: {text: string}) => option.text !== entry!.kannada[0]).text : entry!.kannada[0];
      await page.getByRole('button', {name: answer, exact: true}).click();
    }
    const response = await pending;
    expect(response.ok()).toBeTruthy();
    round = await response.json();
    const label = index === 2 ? 'Start Meaning Match' : index === 5 ? 'Start Spelling Builder' : index === 8 ? 'See round result' : 'Next question';
    await page.getByRole('button', {name: label, exact: true}).click();
    if (index === 2) {
      await expect(currentStage).toContainText('Meaning Match');
      await page.reload();
      await openKannada();
      round = await openCup('Resume Weekly Cup');
      expect(round.session_id).toBe(sessionId);
      expect(round.answered).toBe(3);
    }
    if (index === 5) await expect(currentStage).toContainText('Spelling Builder');
  }
  await expect(page.getByText('Cup result saved.', {exact: true})).toBeVisible();
  await expect(page.getByText('silver medal', {exact: true})).toBeVisible();
  await expect(page.getByRole('button', {name: 'Retry 1 missed item'})).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
  await page.getByRole('button', {name: 'Game lobby'}).click();
  await page.getByText(/^Cup history/).click();
  await expect(page.getByText('1 completed cup', {exact: true})).toBeVisible();
  const result = await openCup('View Cup result');
  expect(result.session_id).toBe(sessionId);
  await expect(page.getByText('silver medal', {exact: true})).toBeVisible();
});
