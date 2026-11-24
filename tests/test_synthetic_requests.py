"""Persist shareable-data requests and retain results across worker updates."""
import asyncio
import importlib
import os
from uuid import UUID
from pathlib import Path

import pytest
from sqlmodel import Session, create_engine


@pytest.fixture
def catalogue(monkeypatch):
    source = Path(os.getenv('CATALOGUE_SOURCE', Path(__file__).resolve().parents[1] / 'src'))
    monkeypatch.syspath_prepend(str(source))
    models = importlib.import_module('models')
    utils = importlib.import_module('utils')
    engine = create_engine('sqlite://')
    models.SyntheticDatasetGenerationRequestStatusTable.__table__.create(engine)
    try:
        with Session(engine) as session:
            yield models, utils, session
    finally:
        engine.dispose()


def create_request(models, utils, session, username='request-owner'):
    request = models.SyntheticDatasetGenerationRequestStatus(
        username=username, model='test-pool', n_sample=2, disease='AML', filters=[])
    task_id, created_at = asyncio.run(utils.register_new_sdg_task(request, session))
    assert created_at
    return task_id


def test_create_request_persists_timestamp(catalogue):
    models, utils, session = catalogue
    task_id = create_request(models, utils, session)
    row = session.get(models.SyntheticDatasetGenerationRequestStatusTable, UUID(task_id))
    assert row.created_at is not None
    assert row.created_at.tzinfo is None  # Existing database stores naive UTC.
    assert row.status == models.TaskStatus.pending


@pytest.mark.parametrize('updates', [
    [None, 'AML/test-pool/result'],
    ['AML/test-pool/result', None],
    ['AML/test-pool/result', None, None],
    ['AML/test-pool/old-result', 'AML/test-pool/result', None],
])
def test_completion_updates_preserve_result_and_expose_it_in_list(catalogue, updates):
    models, utils, session = catalogue
    task_id = create_request(models, utils, session)
    create_request(models, utils, session, username='other-owner')
    # SQLite's UUID binder requires UUID objects; PostgreSQL also accepts strings.
    for result in updates:
        asyncio.run(utils.update_sdg_task_status(UUID(task_id), 'success', result, session))
    # Reload persisted state instead of relying on the session's object cache.
    session.expire_all()
    assert asyncio.run(utils.get_sdg_task_uri(UUID(task_id), session)) == 'AML/test-pool/result'
    rows = asyncio.run(utils.get_user_requests_list('request-owner', session))
    assert len(rows) == 1
    assert str(rows[0]['task_id']) == task_id
    assert rows[0]['status'] == 'success'
    assert rows[0]['queried_data_uri'] == 'AML/test-pool/result'


def test_pending_request_list_has_no_result_yet(catalogue):
    models, utils, session = catalogue
    create_request(models, utils, session)
    rows = asyncio.run(utils.get_user_requests_list('request-owner', session))
    assert rows[0]['status'] == 'pending'
    assert rows[0]['queried_data_uri'] is None
