"""Freeze authored draft intents into six directional evaluation slices, never gold."""
import argparse
import csv
import hashlib
import itertools
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DIRECTORY=ROOT/'data/quality/evaluation-draft-v1'
KANNADA_DIRECTORY=ROOT/'data/quality/evaluation-kannada-v1'
BENGALI_DIRECTORY=ROOT/'data/quality/evaluation-bengali-v2'
DEFAULT_DIRECTIONS=tuple(itertools.permutations(('hindi','marathi','bengali'),2))
KANNADA_DIRECTIONS=(('hindi','kannada'),('kannada','hindi'))
BENGALI_DIRECTIONS=(('bengali','hindi'),('bengali','marathi'))


def build(directory=DIRECTORY, directions=DEFAULT_DIRECTIONS, *, intent_count=50, prefix=None):
    catalog=directory/'intents.tsv'
    with catalog.open(encoding='utf-8',newline='') as stream:
        intents=list(csv.DictReader(stream,delimiter='|'))
    if len(intents)!=intent_count:
        raise ValueError(f'Expected {intent_count} distinct draft intents, got {len(intents)}')
    prefix = prefix or ('intent' if directions == DEFAULT_DIRECTIONS else 'kn-intent')
    rows=[]
    for index,intent in enumerate(intents,1):
        intent_id = f'{prefix}-{index:03d}'
        for source,target in directions:
            rows.append({'id':f'{intent_id}-{source}-{target}', 'intent_id':intent_id,
                'group_id':intent['family'], 'split':intent.get('split') or ('development' if intent['family'] in ('greeting','shopping') else 'test'),
                'source_language':source,'target_language':target,'native_source':intent[source],
                'roman_source':intent[source+'_roman'], 'draft_target':intent[target],
                'draft_roman':intent[target+'_roman'], 'draft_english_intent':intent['english_intent'],
                'category':intent['category'],'ambiguity_expected':intent['category']=='ambiguity',
                'review_status':'draft','reviewer':None,'review_date':None,'acceptable_references':[],
                'provenance':'AI-authored diagnostic draft, November 2026; not human reviewed',
                'license':'CC0-1.0','purpose':'evaluation_only'})
    content=''.join(json.dumps(row,ensure_ascii=False,sort_keys=True)+'\n' for row in rows)
    manifest={'version':1,'frozen':True,'human_reviewed':False,'intents':len(intents),'directional_rows':len(rows),
              'native_and_roman_requests':2*len(rows),'development_rows':sum(r['split']=='development' for r in rows),
              'test_rows':sum(r['split']=='test' for r in rows),
              'catalog_sha256':hashlib.sha256(catalog.read_bytes()).hexdigest(),
              'cases_sha256':hashlib.sha256(content.encode()).hexdigest(),
              'split_unit':'semantic family, shared across all directions and spellings',
              'note':'Frozen drafts support structural diagnostics, not accuracy or model promotion.'}
    if directions != DEFAULT_DIRECTIONS:
        manifest['directions'] = directions
    output=directory/'cases.jsonl'
    if output.exists() or (directory/'manifest.json').exists():
        raise ValueError('Frozen evaluation already exists; create a new version rather than overwrite it')
    output.write_text(content,encoding='utf-8',newline='\n')
    (directory/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8',newline='\n')
    return manifest


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--kannada', action='store_true')
    group.add_argument('--bengali', action='store_true')
    args = parser.parse_args()
    if args.bengali:
        result = build(BENGALI_DIRECTORY, BENGALI_DIRECTIONS, intent_count=100, prefix='bn2-intent')
    elif args.kannada:
        result = build(KANNADA_DIRECTORY, KANNADA_DIRECTIONS, prefix='kn-intent')
    else:
        result = build()
    print(json.dumps(result, indent=2))
