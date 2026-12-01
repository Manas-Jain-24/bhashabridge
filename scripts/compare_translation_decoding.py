"""Paired, offline IndicTrans2 decoding comparison on FLORES-200.

Select using dev; run devtest once with a saved policy. Uses the same checkpoint,
beam search and inputs for every policy. Empty hypotheses count in corpus scores.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import statistics
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))

SEED = 80219
POLICIES = ('baseline', 'recovery', 'numbers', 'consensus', 'numeric_retry')


def save(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)


def load_rows(split):
    name = 'teaching' if split == 'dev' else 'test'
    path = ROOT / 'data/processed/expanded/translation' / f'{name}.jsonl'
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    with tarfile.open(ROOT / 'data/raw/expanded/flores200.tar.gz', 'r:gz') as archive:
        def column(tag):
            member = next(item for item in archive.getmembers() if item.name.endswith(f'/{split}/{tag}.{split}'))
            return [line.strip() for line in archive.extractfile(member).read().decode('utf-8').splitlines()]
        hindi, kannada = column('hin_Deva'), column('kan_Knda')
    if len(rows) != len(hindi) or len(kannada) != len(hindi) or any(
        row['sentences']['hindi'] != sentence for row, sentence in zip(rows, hindi)
    ):
        raise ValueError('FLORES Hindi and Kannada rows are misaligned')
    return [{**row, 'sentences': {**row['sentences'], 'kannada': kn}} for row, kn in zip(rows, kannada)]


def sample(rows, count, split):
    # The first 16 devtest rows were previously inspected in this repository.
    rows = rows[16:] if split == 'devtest' else rows
    if not 0 < count <= len(rows):
        raise ValueError('Sample size is outside the available split')
    rng = random.Random(SEED)
    return [rows[rng.randrange(len(rows) * i // count, len(rows) * (i + 1) // count)] for i in range(count)]


def choose(candidates, source, similarity, protected_entities, protected_values):
    baseline = next(filter(None, candidates), '') if protected_entities(source) else candidates[0]
    valid = list(dict.fromkeys(filter(None, candidates)))
    if not valid:
        return dict.fromkeys(POLICIES, '')
    expected = protected_values(source)
    matching = [item for item in valid if protected_values(item) == expected] if any(c.isdecimal() for c in source) else []
    pool = matching or valid
    # Conservative character-overlap consensus over the existing beams, not
    # minimum Bayes risk decoding over unbiased model samples.
    def consensus(item):
        agreement = statistics.mean(similarity.sentence_score(item, [other]).score for other in valid)
        return agreement - 2 * valid.index(item)
    return {'baseline': baseline, 'recovery': valid[0], 'numbers': pool[0], 'numeric_retry': baseline,
            'consensus': max(pool, key=consensus)}


def beams(adapter, sources, source, target):
    import torch
    from app.services.translation.generation import GENERATION_SETTINGS, generate_next_token_scores
    from app.core.languages import rule_pair

    src, tgt = adapter.LANG_TAG_MAP[source], adapter.LANG_TAG_MAP[target]
    shielded = [adapter._shield_proper_names(text) if rule_pair(source, target) else (text, {}) for text in sources]
    width = GENERATION_SETTINGS['num_beams']
    with adapter._inference_lock, torch.inference_mode():
        prepared = adapter.processor.preprocess_batch([text for text, _ in shielded], src_lang=src, tgt_lang=tgt)
        device = next(adapter.model.parameters()).device
        inputs = adapter.tokenizer(prepared, padding='longest', truncation=True, return_tensors='pt', return_attention_mask=True).to(device)
        generated = generate_next_token_scores(adapter.model, **inputs, **GENERATION_SETTINGS, num_return_sequences=width)
        decoded = adapter.tokenizer.batch_decode(generated, skip_special_tokens=True, clean_up_tokenization_spaces=True)
        if len(decoded) != len(sources) * width:
            raise RuntimeError('Unexpected number of generated alternatives')
        alternatives = []
        for index, ((text, names), original) in enumerate(zip(shielded, sources)):
            candidates = []
            for candidate in decoded[index * width:(index + 1) * width]:
                adapter.processor.preprocess_batch([text], src_lang=src, tgt_lang=tgt)
                try:
                    processed, _ = adapter._select_translation([candidate], text, names, src, tgt, target, original)
                except ValueError:
                    processed = ''
                candidates.append(processed)
            alternatives.append(candidates)
    return alternatives


def summarize(rows, policies):
    from sacrebleu.metrics import BLEU, CHRF
    from app.services.translation.contextual import protected_values

    bleu, chrf = BLEU(tokenize='intl'), CHRF(word_order=2)
    refs = [row['reference'] for row in rows]
    baseline = [chrf.sentence_score(row['predictions']['baseline'], [row['reference']]).score for row in rows]
    eligible = [row for row in rows if any(c.isdecimal() for c in row['source'])
                and protected_values(row['source']) == protected_values(row['reference'])]
    summary = {}
    for policy in policies:
        output = [row['predictions'][policy] for row in rows]
        per_sentence = [chrf.sentence_score(item, [ref]).score for item, ref in zip(output, refs)]
        deltas = [score - base for score, base in zip(per_sentence, baseline)]
        rng = random.Random(SEED)
        intervals = sorted(statistics.mean(rng.choices(deltas, k=len(deltas))) for _ in range(1000))
        summary[policy] = {'chrf_plus_plus': chrf.corpus_score(output, [refs]).score,
                           'bleu': bleu.corpus_score(output, [refs]).score, 'failed': output.count(''),
                           'changed': sum(item != row['predictions']['baseline'] for item, row in zip(output, rows)),
                           'changed_successes': sum(bool(row['predictions']['baseline']) and item != row['predictions']['baseline']
                                                    for item, row in zip(output, rows)),
                           'numeric_exact': sum(protected_values(row['predictions'][policy]) == protected_values(row['source'])
                                                for row in eligible), 'numeric_examples': len(eligible),
                           'sentence_chrf_delta_95ci': [intervals[25], intervals[974]]}
    return summary


def retry_numeric(model, text, source, target):
    from app.core.languages import rule_pair
    from app.services.translation.indictrans2 import NoValidTranslation

    shielded, names = model._shield_proper_names(text) if rule_pair(source, target) else (text, {})
    with model._inference_lock:
        try:
            return model._retry_without_number_masks(shielded, names, source, target, text)[0]
        except NoValidTranslation:
            return ''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--split', choices=('dev', 'devtest'), required=True)
    parser.add_argument('--examples', type=int, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--decision', type=Path, help='Required for devtest; maps direction names to frozen policies')
    parser.add_argument('--batch-size', type=int, default=16)
    args = parser.parse_args()
    if (args.split == 'devtest') != bool(args.decision) or args.batch_size < 1:
        parser.error('Supply a frozen decision only for devtest and a positive batch size')
    os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
    import torch
    from sacrebleu.metrics import CHRF
    from check_expanded_data import audit
    from app.core.languages import LANGUAGES
    from app.services.text_entities import protected_entities
    from app.services.translation.contextual import protected_values
    from app.services.translation.generation import GENERATION_SETTINGS
    from app.services.translation.indictrans2 import IndicTrans2Adapter

    audit()
    rows = sample(load_rows(args.split), args.examples, args.split)
    torch.set_num_threads(4)
    model = IndicTrans2Adapter(allow_adapters=False)
    if not model._lazy_load_model():
        raise RuntimeError('Cached IndicTrans2 weights are required')
    pairs = [(source, target) for source, spec in LANGUAGES.items() for target in spec['translation_targets']]
    decision = json.loads(args.decision.read_text(encoding='utf-8')) if args.decision else None
    if decision is not None and (set(decision) != {f'{source}-{target}' for source, target in pairs}
                                 or set(decision.values()) - set(POLICIES)):
        raise ValueError('Frozen decision must cover each enabled direction')
    identity = {'split': args.split, 'seed': SEED, 'ids': [r['id'] for r in rows], 'batch_size': args.batch_size,
                'data_sha256': hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest(),
                'runner_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                'model': model.model_checkpoint, 'revision': getattr(model.model.config, '_commit_hash', None),
                'device': str(next(model.model.parameters()).device), 'dtype': str(next(model.model.parameters()).dtype),
                'torch': torch.__version__, 'processor': type(model.processor).__name__, 'generation': GENERATION_SETTINGS,
                'decision': decision}
    args.output.mkdir(parents=True, exist_ok=True)
    summary = {}
    similarity = CHRF(word_order=2)
    for source, target in pairs:
        pair = f'{source}-{target}'
        path = args.output / f'{pair}.json'
        previous = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'identity': identity, 'rows': []}
        if previous['identity'] != identity:
            raise ValueError(f'Incompatible saved report: {path}')
        results = previous['rows']
        policies = POLICIES if decision is None else tuple(dict.fromkeys(('baseline', decision[pair])))
        for offset in range(len(results), len(rows), args.batch_size):
            batch = rows[offset:offset + args.batch_size]
            sources = [row['sentences'][source] for row in batch]
            for row, text, options in zip(batch, sources, beams(model, sources, source, target)):
                predictions = choose(options, text, similarity, protected_entities, protected_values)
                if 'numeric_retry' in policies and not predictions['baseline']:
                    predictions['numeric_retry'] = retry_numeric(model, text, source, target)
                results.append({'id': row['id'], 'source': text, 'reference': row['sentences'][target],
                                'predictions': {policy: predictions[policy] for policy in policies}})
            save(path, {'identity': identity, 'rows': results})
        summary[pair] = summarize(results, policies)
        print(pair, json.dumps(summary[pair]), flush=True)
        save(args.output / 'summary.json', {'identity': identity, 'complete': len(summary) == len(pairs), 'pairs': summary})


if __name__ == '__main__':
    main()
