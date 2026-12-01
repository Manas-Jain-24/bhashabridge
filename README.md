# BhashaBridge 🌉
> **Indian language learning with script bridges, evidence-anchored explanations, multilingual games, and evaluated transliteration**

BhashaBridge helps **Hindi, Marathi, Bengali, and Kannada** learners move between Roman spellings and native scripts through translation, script practice, evidence-anchored explanations, and lesson checkpoints. The curated course focuses on Hindi–Marathi, while Bengali and Kannada provide starter lessons and experimental Roman spelling support. Kannada translation is in beta with Hindi in both directions. See the [Kannada rollout guide](docs/KANNADA_BETA.md) for setup, results, and review status.

Translation offers **Hybrid (local + Gemini)** and **Local model** modes. Hybrid preserves the original input alongside the spelling estimate and local draft, resolves sentence meaning and ambiguity in one structured response with target-language previews, and labels provider fallbacks clearly. The explanation drawer highlights matched grammar, vocabulary, and AI-contrast spans directly inside the displayed sentence pair with interactive quick checks. See [the translation pipeline guide](docs/TRANSLATION_PIPELINE.md); model assistance is not a correctness guarantee.

See the [12 November bug audit](docs/QA_2026-11-12.md), [automated roadmap implementation](docs/ROADMAP_IMPLEMENTATION.md), and [production audit](docs/PRODUCTION_AUDIT.md) for verified defects, multi-user account isolation, migrations, and remaining release gates. All new draft evaluation references remain **unreviewed**; see the [evaluation protocol](data/quality/README.md) and [operations guide](docs/OPERATIONS.md).

---

## Multilingual Arcade, Daily Challenge & Weekly Cup

The Learn & Play Hub includes a **Multilingual Arcade** across Bengali, Hindi, Marathi, and Kannada (plus the separate Marathi course):
- **Game modes**: Word Match, Spelling Builder, Meaning Match, and a server-timed 60-second Sprint, saving language-specific XP, levels, badges, and best scores.
- **Daily Challenge**: Five mixed beginner questions per language each UTC day with resumable progress, 14-day score history, and missed-item replay.
- **Weekly Cup**: A three-stage, nine-question tournament (Word Match → Meaning Match → Spelling Builder) per language and UTC week with bronze (5), silver (7), and gold (9) medal targets and 8-week result history.

The expanded corpus includes **328,023** transliteration training pairs, **72,213** training-only native-word spelling entries, and **FLORES-200** teaching/test splits across Hindi, Marathi, Bengali, and English (plus prepared Kannada benchmarks). See [data attribution and licenses](data/README.md), [the expanded manifest](data/processed/expanded/manifest.json), and [arcade implementation notes](docs/MULTILINGUAL_ARCADE.md).

Beginner games use everyday vocabulary with topic filters. Mistakes enter a saved spaced-review queue; correct answers schedule 1/3/7/14/30-day reviews. Starter lessons clearly separate source-checked greetings from unreviewed editorial drafts.

---

## Models & Verified Evaluations

- **Bengali Word Transliteration (`bengali-v1`)**: Character-level packed BiGRU Seq2Seq with Bahdanau attention trained on **90,293** Dakshina pairs (438,335 params). On a separate 2,500-word held-out test split, exact match rose from **9.84% to 36.92%**, and Unicode-codepoint CER fell from **36.37% to 17.82%** vs. fallback ([model card](ml/models/bengali-v1/MODEL_CARD.md)).
- **Neural Translation (`IndicTrans2 320M`)**: On the frozen 1,012-sentence × 6-direction FLORES-200 GPU benchmark (6,072 cases, `float16`, 1 inference failure), corpus BLEU ranged from **11.06** (`bengali→marathi`) to **23.95** (`marathi→hindi`) and chrF++ from **40.19** to **47.80** ([translation evaluation](docs/TRANSLATION_EVALUATION.md)).
- **LoRA Experiments (`v1` & `v2`)**: Experimental Bengali→Marathi LoRA candidates missed predefined validation gates and are **not** deployed; production retains base weights ([v2 model card](ml/experiments/translation-quality-v2/MODEL_CARD.md), [v2 report](docs/TRANSLATION_QUALITY_V2.md)).
- **Legacy Report Quarantine**: The earlier near-perfect translation report was contaminated by lookup overlap and is retained only as [`ml/evaluation/translation_eval_report_legacy_leaked.json`](ml/evaluation/translation_eval_report_legacy_leaked.json), explicitly marked invalid.

---

## Language & Script Support

Translation cards display optional English meanings alongside native and Roman text. Reviewed database glosses take precedence; otherwise Hybrid mode generates a validated English gloss without polluting reviewed memory. Language capabilities and scripts are configured in [`shared/languages.json`](shared/languages.json) (see [adding languages](docs/ADDING_LANGUAGES.md)).

![Bengali translation with an English meaning](docs/images/english-meaning.png)

---

## Running Locally

The default mode is a **local workspace** bound to loopback (`AUTH_MODE=local`). Set `AUTH_MODE=accounts` for multi-user registration, scrypt passwords, revocable sessions, CSRF protection, and account-scoped reviews.

### Prerequisites
- **Python**: 3.10 – 3.13
- **Node.js**: v20.19+ or v22.12+ and `npm`

### 1. Setup & Managed Demo Launcher
```powershell
# From BhashaBridge/
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
cd frontend
npm ci
cd ..

# Check prerequisites and start backend (:8000) + frontend (:5173)
.\.venv\Scripts\python.exe scripts/demo.py --check
.\.venv\Scripts\python.exe scripts/demo.py
```
Alternatively, use `run_backend.bat` and `run_frontend.bat` (or `run_demo.bat`), or install `backend/requirements-core.txt` (minimal API/rules) / `backend/requirements-neural.txt` (local IndicTrans2 weights). See [engineering guide](docs/ENGINEERING_PROJECT.md).

### 2. Render & Docker Production Deployments
- **Production Compose**: Multi-service Docker stack (`postgres`, `migrate`, `api`, `proxy` with Caddy TLS) defined in [`compose.production.yml`](compose.production.yml) — see [deployment guide](docs/DEPLOYMENT.md), [operations](docs/OPERATIONS.md), and [security](docs/SECURITY.md).
- **Render Preview**: Single-origin blueprint using [`render.yaml`](render.yaml), [`deploy/backend.Dockerfile`](deploy/backend.Dockerfile), and [`deploy/render-start.sh`](deploy/render-start.sh) (modular engine, self-service registration) — see [Render preview guide](docs/RENDER_PREVIEW.md).

---

## Testing & Verification

```powershell
# Backend tests (mock models + isolated temp SQLite)
.\.venv\Scripts\python.exe -m pytest backend/tests -q

# Corpus leakage, hash, and language-readiness audits
.\.venv\Scripts\python.exe scripts/check_corpus_leakage.py
.\.venv\Scripts\python.exe scripts/check_expanded_data.py
.\.venv\Scripts\python.exe scripts/check_language_readiness.py

# Frontend typecheck and production build
cd frontend
npm run build
```

---

## Configuration & Database Notes

Copy [`backend/.env.example`](backend/.env.example) to `backend/.env`:
```ini
DEBUG=true
ENVIRONMENT=development
DATABASE_URL=sqlite:///./bhashabridge.db
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173

TRANSLATION_ENGINE=indictrans2
TRANSLATION_MODE=hybrid
TRANSLATION_MEMORY_ENABLED=false
INDICTRANS2_MODEL_CHECKPOINT=ai4bharat/indictrans2-indic-indic-dist-320M
HF_TOKEN=your_huggingface_token_here
GEMINI_API_KEY=your_gemini_api_key_here
```

- **Translation Memory**: `reviewed_translations` stores curated examples and audited corrections; set `TRANSLATION_MEMORY_ENABLED=true` to opt into exact reviewed matches ahead of the model. Record checked corrections with `scripts/add_reviewed_translation.py`.
- **Migrations**: Ordered additive schema migrations run via [`backend/app/models/migrations.py`](backend/app/models/migrations.py) (`backend/scripts/init_db.py` in production).

---

## Core Pedagogical & Architectural Principles

1. **Contrastive Learning Beyond Raw Translation**: `Input` ➔ `Script & Language Detection` ➔ `Transliteration` ➔ `Translation` ➔ `Evidence-Anchored Span Lesson & Morphological Alignment` ➔ `Interactive Spaced-Repetition Practice`.
2. **Decoupled Language & Script Tracking**: Speaking/vocabulary/grammar proficiency is tracked independently of native script reading and writing proficiency.
3. **Resilient Replaceable Models**:
   - **Translation**: AI4Bharat IndicTrans2 320M (`IndicScriptProcessor` entity roundtripping) + optional Gemini Hybrid contextual refinement + explicit `modular` rule fallback.
   - **Transliteration**: Attested training lexicons + PyTorch CharSeq2Seq with Bahdanau Attention (`bengali-v1` + Hindi/Marathi weights) + deterministic phonetic fallback.
   - **Explanations**: Universal Dependencies contrastive rules + optional Gemini Sensei enrichment + UTF-16 `LessonSpan` highlights.
4. **Bridge Script Modes**: Beginner (Roman only), Intermediate (Roman + Native), and Advanced (Native only).

---

## Dataset Provenance Summary

| Corpus Split / Category | Records / Pairs | Details / Languages |
| :--- | :--- | :--- |
| **Expanded Transliteration (Train)** | **328,023** | Deduplicated Aksharantar + Dakshina pairs (`hi`: 119,200; `mr`: 118,530; `bn`: 90,293) |
| **Expanded Transliteration (Val / Test)** | **7,497 / 7,500** | Held-out Dakshina native-word groups with attested aliases |
| **Spelling Lexicon** | **72,213** | Training-only native-word spelling entries across Hindi, Marathi, Bengali |
| **Expanded Translation (Teaching / Test)** | **997 / 1,012** | Multiway FLORES-200 rows (`5,982` directed training pairs; `1,012` frozen test rows) |
| **Legacy Translation (Train / Test)** | **1,242 / 219** | Earlier Hindi–Marathi parallel pairs (retained for reproducible diagnostics) |
| **Educational Corpus** | **360** | Curated Hindi–Marathi contrastive learning pairs across 17 topics |

> [!WARNING]
> **Evaluation Hygiene**: Do not cite the legacy 14-item transliteration slice (`ml/transliteration/eval_report.json`) or the quarantined `translation_eval_report_legacy_leaked.json` as generalization benchmarks. Use the zero-overlap Dakshina held-out splits and frozen FLORES-200 evaluations documented under [`docs/`](docs/).
