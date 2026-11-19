# Kannada beta

Hindi and Kannada are available in both directions. Select Kannada for Roman Kannada input such as `nanage neeru beku`. The card shows the native script and Roman reading aid. Kannada audio uses a browser voice with locale `kn-IN` when available. Local mode uses the IndicTrans2 checkpoint. Hybrid can refine a result with Gemini, while the card reports the source of the result and any fallback.

Kannada Foundations has three units and 12 phrases. The greetings were checked against [CBSE Bhasha Sangam](https://cbseacademic.nic.in/web_material/circulars/2018/guidelines_bhasha_sangam.pdf). The other units and the 36 beginner Arcade vocabulary entries await bilingual review. English meanings are supporting glosses. Enabled translation directions come from `shared/languages.json`.

## Reproduce the diagnostics

Run from the project root after installing `backend/requirements-dev.txt` and `backend/requirements-neural.txt` and caching the IndicTrans2 checkpoint.

```powershell
.\.venv\Scripts\python.exe scripts/prepare_kannada_benchmarks.py --download
.\.venv\Scripts\python.exe scripts/evaluate_kannada_transliteration.py
.\.venv\Scripts\python.exe scripts/check_language_readiness.py
.\.venv\Scripts\python.exe scripts/runtime_evaluation.py --offline --cases data/quality/evaluation-kannada-v1 --output output/kannada-local.json
```

The preparation command selects the Kannada lexicons from [Dakshina v1.0](https://github.com/google-research-datasets/dakshina) and the 1,012 aligned Hindi/Kannada [FLORES-200](https://github.com/facebookresearch/flores/tree/main/flores200) devtest rows. The local outputs use CC BY-SA 4.0 and include checksums. The Kannada adapter automatically reads the prepared training-only lexicon from `output/kannada-data/lexicon.jsonl` after restart. The bundled common spellings and phonetic rules also work in a fresh checkout.

Use `scripts/evaluate_expanded_translation.py --offline --all-pairs --data-path output/kannada-data/flores-devtest.jsonl --output-dir output/kannada-flores` for a supplementary native translation benchmark. Use `--limit 16` for a quick smoke. The optional [IndicXlit adapter](https://github.com/AI4Bharat/IndicXlit/blob/master/app/README.md) defaults off. In a compatible environment with its dependencies and weights, compare both directions with `scripts/evaluate_kannada_transliteration.py --indicxlit` before setting `KANNADA_INDICXLIT=true`. The current Windows Python environment did not resolve its legacy Fairseq dependencies.

## Results on 19 November 2026

The initial 200-request local run returned 20 errors for Hindi → Kannada. IndicTrans2 had preserved the entity positions but spelled the unified-script marker as `ऐडि` or `ऐ. डि.`. After accepting those spellings and keeping the exactly-once restoration check, all 200 requests returned a result with no protected-value failures in either output view. The repeat used the cached IndicTrans2 320M checkpoint and a prepared 24,650-word lexicon. All requests bypassed reviewed memory.

On 2,500 held-out Dakshina word groups, the phonetic baseline reached 18.76% exact match and 28.89% character error rate for Roman → Kannada. Kannada → Roman reached 34.20% exact match and 11.21% character error rate using attested Roman aliases. The training-only dictionary scores match the phonetic baseline because these test words and their Roman aliases were excluded from the dictionary.

The FLORES-200 smoke used 16 native sentences per direction. The model omitted a year in one Hindi → Kannada output and two Kannada → Hindi outputs, which the processor rejected. The resulting chrF++ scores were 46.99 and 42.99 respectively. This small, source-ordered sample measures reference similarity. The two-call Gemini smoke returned one validated Kannada → Hindi result and one provider error for Hindi → Kannada. The local evaluation used zero Gemini calls.

## Review and release

The frozen in-app diagnostic uses 50 distinct intents per direction with native and Roman inputs. Its development and test partitions group related intents and their variants. The runtime excludes these sources from exact-match memory. The review workflow also excludes evaluation cases from training exports.

```powershell
.\.venv\Scripts\python.exe scripts/review_workflow.py import-drafts --cases data/quality/evaluation-kannada-v1
```

Use a named reviewer account to verify the source spelling, meaning, acceptable alternatives, politeness, negation and entity preservation. Record decisions in the correction queue. The draft benchmark and starter course do not establish reviewed translation accuracy. Marathi ↔ Kannada and Bengali ↔ Kannada require their own bilingual evaluation before they are enabled.
