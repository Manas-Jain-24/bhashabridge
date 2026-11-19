"""Compare Kannada phonetics, a training-only lexicon, and optional IndicXlit."""
import argparse
from collections import defaultdict
import hashlib
import json
import sys

from prepare_kannada_benchmarks import OUTPUT, ROOT
from runtime_evaluation import edit_distance

sys.path.insert(0, str(ROOT / 'backend'))


def read_verified(filename, manifest):
    content = (OUTPUT / filename).read_bytes()
    if hashlib.sha256(content).hexdigest() != manifest['sha256'][filename]:
        raise ValueError(f'Benchmark checksum changed: {filename}')
    return [json.loads(line) for line in content.decode('utf-8').splitlines()]


def evaluate(train, rows, use_indicxlit):
    from app.services.transliteration.kannada import phonetic_word
    from app.services.transliteration.indicxlit import predict_word

    native = {row['native']: row['roman'] for row in train}
    roman = defaultdict(set)
    for row in train:
        for alias in row['aliases']:
            roman[alias].add(row['native'])
    roman = {key: next(iter(values)) for key, values in roman.items() if len(values) == 1}
    if any(row['native'] in native or any(alias in roman for alias in row['aliases']) for row in rows):
        raise ValueError('Held-out spelling found in training lexicon')

    result = {}
    for to_native in (True, False):
        direction = 'roman_to_native' if to_native else 'native_to_roman'
        scores = defaultdict(lambda: {'exact': 0, 'edits': 0, 'reference_chars': 0, 'missing': 0})
        for row in rows:
            word, refs = (row['roman'], [row['native']]) if to_native else (row['native'], row['aliases'])
            rule = phonetic_word(word, to_native)
            predictions = {'phonetic': rule, 'lexicon_plus_phonetic': (roman if to_native else native).get(word, rule)}
            if use_indicxlit:
                predictions['indicxlit'] = predict_word(word, to_native)
            for name, prediction in predictions.items():
                score = scores[name]
                score['missing'] += prediction is None
                score['exact'] += prediction in refs
                edits, size = min((edit_distance(prediction or '', ref), len(ref)) for ref in refs)
                score['edits'] += edits
                score['reference_chars'] += size
        result[direction] = {name: {'tested': len(rows), 'exact_match': score['exact'] / len(rows),
                                   'cer': score['edits'] / score['reference_chars'], 'missing': score['missing']}
                             for name, score in scores.items()}
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--split', choices=['validation', 'test'], default='test')
    parser.add_argument('--indicxlit', action='store_true')
    args = parser.parse_args()
    manifest = json.loads((OUTPUT / 'manifest.json').read_text(encoding='utf-8'))
    filename = args.split + '.jsonl'
    results = evaluate(read_verified('lexicon.jsonl', manifest), read_verified(filename, manifest), args.indicxlit)
    print(json.dumps({'split': args.split, 'word_groups_sha256': manifest['sha256'][filename], 'results': results}, indent=2))
    if args.indicxlit and any(row['indicxlit']['missing'] == row['indicxlit']['tested'] for row in results.values()):
        sys.exit('IndicXlit did not return any predictions for at least one direction.')
