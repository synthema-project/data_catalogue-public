from pathlib import Path
import sys
from unittest.mock import Mock
import pytest
from fastapi import HTTPException
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import expert_directory


def test_every_enabled_individual_is_snapshotted(monkeypatch):
    monkeypatch.setattr('config.KEYCLOAK_CLIENT_ID', 'synthema')
    monkeypatch.setenv('KEYCLOAK_CLIENT_SECRET', 'test')
    session = Mock(); session.headers = {}
    session.post.return_value.json.return_value = {'access_token': 'test'}
    session.get.return_value.json.return_value = [
        {'id': uid, 'username': uid, 'enabled': enabled,
         'attributes': {'synthemaRoles': [node + ':ExpertCommittee']}}
        for uid, node, enabled in [('a', 'ICH', True), ('b', 'ICH', True), ('c', 'UMCU', True), ('d', 'ICH', False)]]
    manager = Mock(); manager.__enter__ = Mock(return_value=session); manager.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(expert_directory.requests, 'Session', lambda: manager)
    roster = expert_directory.snapshot_reviewers(['ICH', 'UMCU'])
    assert session.post.call_args.kwargs['data'] == {
        'grant_type': 'client_credentials', 'client_id': 'synthema', 'client_secret': 'test'}
    assert set(roster) == {'a', 'b', 'c'}
    assert roster['a']['nodes'] == ['ICH']
    with pytest.raises(HTTPException, match='every|Every'):
        expert_directory.snapshot_reviewers(['ICH', 'MISSING'])


def test_shared_secret_required(monkeypatch):
    monkeypatch.delenv('KEYCLOAK_CLIENT_SECRET', raising=False)
    with pytest.raises(HTTPException) as error:
        expert_directory.snapshot_reviewers(['ICH'])
    assert error.value.status_code == 503
