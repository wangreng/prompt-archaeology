import pytest
from pa.causal import extract_features, estimate, analyze, read_features
from pa.store import Store
from pa.web import create_app


def test_prompt_traits_and_resolution():
    rows = extract_features({'id': 'a', 'created_at': '2025-04-02', 'model': 'm1'}, [
        {'position': 0, 'text': '1. Must use only stdlib\n2. Do not mutate input\nFor example:\n```py\nx = 1\n```'},
        {'position': 1, 'text': 'No, incorrect', 'is_correction': True},
        {'position': 2, 'text': 'That works, thanks!'},
    ], 'task')
    assert rows['model'] == 'm1'
    assert rows['quarter'] == '2025-Q2'
    assert rows['month'] == '2025-04'
    assert rows['length_bucket'] == 'short'
    assert (rows['constraints'], rows['examples'], rows['context']) == (True, True, True)
    assert rows['context_chars'] > 0
    assert rows['correction_loops'] == 1
    assert rows['turns_to_success'] == 2  # requests before the acknowledgement
    assert rows['abandoned'] == 0


def test_unknown_and_no_resolution_are_not_success():
    row = extract_features({'id': 'a', 'prompt': 'Explain gravity', 'created_at': 'bad'}, [], None)
    assert row['model'] == row['quarter'] == 'unknown'
    assert row['task'] == 'unknown'
    assert row['turns_to_success'] is None
    assert row['abandoned'] is None
    assert row['correction_loops'] is None
    assert not row['context'] and not row['constraints']
    for text in ['Thanks, but it still fails', 'That works? No, it fails.', 'Not fixed yet']:
        row = extract_features({}, [{'text': 'Fix this'}, {'text': text}], 't')
        assert row['turns_to_success'] is None


def fixture_rows():
    # Simpson reversal: treated has more easy tasks, but is worse in each task.
    rows = []
    for task, arm, n, value in [('easy', 0, 3, 1), ('easy', 1, 9, 2), ('hard', 0, 9, 5), ('hard', 1, 3, 6)]:
        rows += [dict(task=task, arm=arm, y=value) for _ in range(n)]
    return rows


def test_stratification_reverses_naive_and_is_deterministic():
    result = estimate(fixture_rows(), 'arm', 'y', ['task'])
    assert result['naive']['effect'] == -1
    assert result['adjusted']['effect'] == 1
    assert result['adjusted']['ci'] == [1, 1]
    assert result['adjusted']['n'] == 24
    assert result['naive']['n0'] == result['naive']['n1'] == 12
    assert result == estimate(list(reversed(fixture_rows())), 'arm', 'y', ['task'])
    assert sum(s['weight'] for s in result['strata']) == 1


def test_sparse_missing_and_one_arm_are_excluded():
    rows = fixture_rows() + [dict(task='sparse', arm=1, y=100)] * 2
    rows += [dict(task='missing', arm=0, y=None)]
    result = estimate(rows, 'arm', 'y', ['task'])
    assert result['adjusted']['effect'] == 1
    assert result['adjusted']['n'] == 24
    assert result['naive']['n'] == 26
    assert result['missing_outcome'] == 1
    sparse = next(s for s in result['strata'] if s['label'] == 'sparse')
    assert sparse['eligible'] is False and sparse['weight'] == 0
    assert estimate(rows[-2:], 'arm', 'y', ['task'])['adjusted']['effect'] is None
    assert estimate([], 'arm', 'y', ['task'])['naive']['ci'] is None


def test_store_read_and_empty_route(tmp_path):
    path = tmp_path/'store'
    with Store(path) as db:
        db.execute('CREATE(c:Conversation {id:"a",prompt:"Must use examples",model:"m",created_at:"2025-01-01",corrections:0})')
        db.execute('MATCH(c:Conversation) CREATE(c)-[:ABOUT]->(:TaskIntent {id:"t",label:"Task"})')
        assert len(read_features(db)) == 1
    client = create_app(path).test_client()
    response = client.get('/bench')
    assert response.status_code == 200
    assert b'Observational, not proof. Small sample.' in response.data
    assert client.get('/api/why').json['total'] == 1
    assert client.get('/why?time=none').location == '/bench?time=none#model-or-you'
    assert client.get('/bench?outcome=not-a-metric').status_code == 400
    assert client.get('/bench?time=bad').status_code == 400


def test_analysis_does_not_treat_unknown_models_as_a_comparison():
    rows = [extract_features({'id': str(i), 'prompt': 'Hi', 'corrections': 0}, [], 't') for i in range(8)]
    result = analyze(rows)
    assert result['models'] == []
    assert result['comparisons'][0]['estimate']['adjusted']['n'] == 0


def test_missing_prompt_is_not_evidence_of_absent_traits():
    row = extract_features({'id': 'missing'}, [], 't')
    assert row['constraints'] is None
    assert row['examples'] is None
    assert row['context'] is None
    assert row['length_bucket'] == 'unknown'
    assert row['abandoned'] is None


def test_undated_models_do_not_default_to_newer():
    rows = [extract_features({'model': m, 'created_at': d, 'prompt': 'Hi'}, [], 't')
            for m, d in [('early', '2024-01-01'), ('late', '2025-01-01'), ('undated', None)]]
    result = analyze(rows)
    assert (result['older'], result['newer']) == ('early', 'late')
    assert 'undated' in result['models']


def test_qualified_acknowledgements_are_not_resolution():
    for text in ['Fixed width output please', 'That works only for the first case']:
        row = extract_features({}, [{'text': 'Fix this'}, {'text': text}], 't')
        assert row['turns_to_success'] is None


def test_legacy_redirect_ignores_unknown_query_keys(tmp_path):
    with Store(tmp_path/'store'):
        pass
    response = create_app(tmp_path/'store').test_client().get('/why?endpoint=x&time=none')
    assert response.status_code == 302
    assert response.location == '/bench?time=none#model-or-you'
