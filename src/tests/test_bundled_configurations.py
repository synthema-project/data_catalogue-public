"""Verify defaults shipped in the image, without PostgreSQL or MinIO."""
from unittest.mock import Mock
import pytest
from sqlmodel import SQLModel, Session, create_engine, select
from configuration_store import bundled_configurations, bootstrap_configurations
from models import EvaluationDocuments


def test_bundled_pairs_are_valid_and_complete():
    pairs = bundled_configurations()
    assert set(pairs) == {'AML', 'SCD'}
    for disease, pair in pairs.items():
        assert pair['metadata']['use_case'] == disease
        assert pair['metadata']['variables']
        assert pair['evaluation']['privacy_evaluation']
        assert pair['evaluation']['utility_evaluation']


def test_startup_persists_both_pairs_and_reuses_existing_versions():
    engine = create_engine('sqlite://')
    SQLModel.metadata.create_all(engine)
    storage = Mock()
    storage.bucket_exists.return_value = True
    versions = bootstrap_configurations(engine, lambda: storage)
    assert storage.put_object.call_count == 4
    assert bootstrap_configurations(engine, lambda: storage) == versions
    assert storage.put_object.call_count == 4
    with Session(engine) as session:
        records = session.exec(select(EvaluationDocuments)).all()
        assert len(records) == 2
        assert {record.use_case for record in records} == {'AML', 'SCD'}


def test_startup_fails_if_configuration_storage_is_unavailable():
    engine = create_engine('sqlite://')
    SQLModel.metadata.create_all(engine)
    storage = Mock()
    storage.bucket_exists.side_effect = RuntimeError('MinIO unavailable')
    with pytest.raises(RuntimeError, match='MinIO unavailable'):
        bootstrap_configurations(engine, lambda: storage)
    with Session(engine) as session:
        assert not session.exec(select(EvaluationDocuments)).all()
