"""Structural onboarding checks, with review/quality gates reported separately."""
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))


def check():
    from app.core.languages import LANGUAGES,has_native
    from app.services.gamification.curriculum import course, starter_rows
    from runtime_evaluation import SUITES, load_cases

    cases=[row for suite in SUITES for row in load_cases(suite)[1]]
    result={}
    for name,metadata in LANGUAGES.items():
        required=('label','native_name','script','speech','flores','unicode_start','unicode_end','transliteration_backend','sample_native','sample_roman')
        missing=[key for key in required if not metadata.get(key)]
        targets=metadata['translation_targets']
        directions={other:sum(r['source_language']==name and r['target_language']==other for r in cases) for other in targets}
        valid_targets=len(set(targets))==len(targets) and all(other in LANGUAGES and other!=name for other in targets)
        arcade_ready=not metadata['arcade'] or len(starter_rows(name, 'recognize'))>=4
        result[name]={'structural_ready':not missing and valid_targets and arcade_ready and has_native(metadata['sample_native'],name) and all(n>=50 for n in directions.values()),
                      'missing_metadata':missing,'draft_cases_by_target':directions,
                      'has_foundations_content':bool(course(name)), 'human_quality_gate':'pending',
                      'advertise_verified_accuracy':False}
    return result


if __name__=='__main__':
    result=check();print(json.dumps(result,indent=2));raise SystemExit(0 if all(row['structural_ready'] for row in result.values()) else 1)
