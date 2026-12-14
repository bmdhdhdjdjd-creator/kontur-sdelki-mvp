import pytest
from fastapi.testclient import TestClient
from api.main import app

client = TestClient(app)

@pytest.mark.parametrize('stage', [True, False, 1.0, '1', -1, 3, None])
def test_stage_requires_integer_enum(stage):
    assert client.post('/api/assessment', json={'stage': stage, 'answers': {}}).status_code == 422

@pytest.mark.parametrize('stage', [0, 1, 2])
def test_empty_assessment_is_incomplete(stage):
    response = client.post('/api/assessment', json={'stage': stage, 'answers': {}})
    assert response.status_code == 200
    assert response.json()['outcome'] == 'incomplete'

def test_invalid_rule_is_rejected():
    assert client.post('/api/assessment', json={'stage': 0, 'answers': {'fake': 'ok'}}).status_code == 422

def test_critical_signal_wins_over_missing():
    response = client.post('/api/assessment', json={'stage': 0, 'answers': {'authority': 'risk'}})
    assert response.json()['outcome'] == 'pause'
