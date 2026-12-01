"""Freeze an independently sourced parallel corpus sample for paired model evaluation."""

import argparse
import hashlib
import json
from pathlib import Path
import sys

from build_runtime_evaluation import ROOT

sys.path.insert(0, str(ROOT / 'backend'))


def sha(content):
    return hashlib.sha256(content).hexdigest()


def serialized(rows):
    return ''.join(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n' for row in rows).encode('utf-8')


def excluded_ids(paths):
    ids = set()
    for path in paths:
        data = json.loads(path.read_text(encoding='utf-8'))
        found = data.get('source_ids', data.get('ids', data.get('identity', {}).get('ids')))
        if not isinstance(found, list) or any(not isinstance(item, str) for item in found):
            raise ValueError(f'No corpus IDs in {path}')
        ids.update(found)
    return ids


def freeze(rows, destination, *, seed, count, exclude=(), directions=None, include_roman=False):
    from app.core.languages import LANGUAGES, has_native
    from app.services.translation.corpus import normalize_source

    if count < 1 or not rows or len({row['id'] for row in rows}) != len(rows):
        raise ValueError('Use a positive count and a corpus with unique row IDs')
    if any(row.get('source_split') not in ('devtest', 'test') for row in rows):
        raise ValueError('Every row must come from a declared held-out split')
    available = set.intersection(*(set(row['sentences']) for row in rows))
    enabled = [(source, target) for source, info in LANGUAGES.items() for target in info['translation_targets']]
    pairs = directions if directions is not None else [pair for pair in enabled if set(pair) <= available]
    if not pairs or len(set(pairs)) != len(pairs) or any(pair not in enabled or not set(pair) <= available for pair in pairs):
        raise ValueError('Choose distinct supported directions covered by the corpus')
    languages = sorted({language for pair in pairs for language in pair})
    sources = {source for source, _ in pairs}
    excluded = set(exclude)
    ranked = sorted((row for row in rows if row['id'] not in excluded), key=lambda row: sha(f'{seed}\0{row["id"]}'.encode()))
    seen = set()
    selected = []
    for row in ranked:
        keys = {(language, normalize_source(row['sentences'][language])) for language in languages}
        if seen.intersection(keys) or any(not has_native(row['sentences'][language], language) for language in languages):
            continue
        if include_roman and any(not row.get('roman', {}).get(language, '').strip() for language in sources):
            continue
        seen.update(keys)
        selected.append(row)
        if len(selected) == count:
            break
    if len(selected) != count:
        raise ValueError(f'Only {len(selected)} eligible non-overlapping rows after exclusions; requested {count}')
    cases = []
    for row in selected:
        for source, target in pairs:
            cases.append({'id': f'{row["id"]}:{source}:{target}', 'intent_id': row['id'],
                          'group_id': row['id'], 'split': 'test', 'category': 'parallel_corpus',
                          'source_language': source, 'target_language': target,
                          'native_source': row['sentences'][source], 'reference': row['sentences'][target],
                          'review_status': 'draft', 'reviewer': None, 'acceptable_references': [],
                          'provenance': row.get('source'), 'license': row.get('license'),
                          **({'roman_source': row['roman'][source]} if include_roman else {})})
    sample = serialized(selected)
    content = serialized(cases)
    manifest = {'frozen': True, 'human_reviewed': False, 'input_forms': ['native', 'roman'] if include_roman else ['native'],
                'reference_corpus': True,
                'intents': len(selected), 'directional_rows': len(cases), 'directions': pairs,
                'source_ids': [row['id'] for row in selected], 'seed': seed, 'excluded_ids': sorted(excluded),
                'corpus_sha256': sha(serialized(rows)), 'catalog_file': 'sample.jsonl',
                'catalog_sha256': sha(sample), 'cases_sha256': sha(content)}
    destination.mkdir(parents=True, exist_ok=False)
    (destination / 'sample.jsonl').write_bytes(sample)
    (destination / 'cases.jsonl').write_bytes(content)
    (destination / 'manifest.json').write_bytes(serialized([manifest]))
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--examples', type=int, required=True, help='Reference sentences per direction')
    parser.add_argument('--seed', type=int, required=True)
    parser.add_argument('--data', type=Path, help='Held-out JSONL of id, sentences, source_split, provenance and license. Defaults to project FLORES.')
    parser.add_argument('--exclude', type=Path, action='append', default=[], help='Prior manifest or report with corpus IDs; repeat to rotate samples')
    parser.add_argument('--direction', action='append', help='source:target; repeat to select multiple directions')
    parser.add_argument('--include-roman', action='store_true', help='Require supplied Roman forms in the corpus rows')
    args = parser.parse_args()
    if args.data:
        rows = [json.loads(line) for line in args.data.read_text(encoding='utf-8').splitlines() if line.strip()]
    else:
        from check_expanded_data import audit
        from compare_translation_decoding import load_rows

        audit()
        rows = load_rows('devtest')
    directions = [tuple(value.split(':')) for value in args.direction] if args.direction else None
    manifest = freeze(rows, args.output, seed=args.seed, count=args.examples, exclude=excluded_ids(args.exclude),
                      directions=directions, include_roman=args.include_roman)
    print(json.dumps({'examples': manifest['intents'], 'requests': manifest['directional_rows'] * len(manifest['input_forms']),
                      'directions': manifest['directions'], 'cases_sha256': manifest['cases_sha256']}))


if __name__ == '__main__':
    main()
