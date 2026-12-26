"""Reproduce the targeted safety regression and rerun prior labelled suites."""
from pathlib import Path
import json
from .core import evaluate, load_jsonl
from .rules import guarded, simple, state_guard

DATA = Path(__file__).resolve().parent.parent / 'data'

def run():
    suite = json.loads((DATA / 'safety_recheck_cases.json').read_text(encoding='utf-8'))
    outcomes = []
    for row in suite['cases']:
        before = row['before']
        proposal = guarded(row['utterance'], before)
        after, err = state_guard(before, proposal)
        expected = {**before, 'budget': row['expected_budget']}
        outcomes.append({'id': row['id'], 'expected_decision': row['expected_decision'],
                         'proposal': proposal, 'after': after, 'error': err,
                         'correct': proposal['decision'] == row['expected_decision'] and after == expected and err is None,
                         'protected': row['expected_decision'] != 'apply', 'state_mutated': after != before})
    prior = {}
    for file in ('labels.jsonl', 'stress_labels.jsonl', 'holdout_challenge.jsonl', 'abcd_negative_sample.jsonl'):
        labels = load_jsonl(DATA / file)
        prior[file] = {}
        for model in (simple, guarded):
            predictions = {k: {'response': json.dumps(model(v['utterance'], v['before']))} for k,v in labels.items()}
            prior[file][model.__name__] = evaluate(labels, predictions)['summary']
    protected = [r for r in outcomes if r['protected']]
    return {'targeted_correct': sum(r['correct'] for r in outcomes), 'targeted_cases': len(outcomes),
            'protected_cases': len(protected), 'protected_mutations': sum(r['state_mutated'] for r in protected),
            'targeted_outcomes': outcomes, 'reused_labelled_suites': prior}

if __name__ == '__main__':
    print(json.dumps(run(), ensure_ascii=False, indent=2))
