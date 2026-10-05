"""Persist and republish the real configuration model without external services."""
import asyncio
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from sqlmodel import SQLModel, Session, create_engine


def test_publication_commits_timestamp_and_reuses_version(monkeypatch):
    source = Path(__file__).resolve().parents[1] / 'src'
    monkeypatch.syspath_prepend(str(source))
    spec = importlib.util.spec_from_file_location('catalogue_publication_test', source / 'main.py')
    main = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(main)
    from models import EvaluationDocuments
    engine = create_engine('sqlite://')
    SQLModel.metadata.create_all(engine)
    storage = Mock()
    storage.bucket_exists.return_value = True
    monkeypatch.setattr(main, '_get_minio_client', lambda: storage)
    from configuration_store import bundled_configurations
    payload = bundled_configurations()['AML']
    user = SimpleNamespace(has_role=lambda role: role == 'Admin')
    with Session(engine) as session:
        record = asyncio.run(main.publish_evaluation_configuration('AML', payload, session, user))
        persisted = session.get(EvaluationDocuments, record['version'])
        assert persisted is not None
        assert persisted.created_at.tzinfo is None  # Preserve existing naive UTC storage.
        assert persisted.documents['metadata'] == payload['metadata']
        assert storage.put_object.call_count == 2
        again = asyncio.run(main.publish_evaluation_configuration('AML', payload, session, user))
        assert again['version'] == record['version']
        assert storage.put_object.call_count == 2
        retrieved = asyncio.run(main.get_evaluation_configuration('AML', None, session, user))
        assert retrieved['version'] == record['version']


def test_application_startup_bootstraps_bundled_pairs(monkeypatch):
    source = Path(__file__).resolve().parents[1] / 'src'
    monkeypatch.syspath_prepend(str(source))
    spec = importlib.util.spec_from_file_location('catalogue_startup_test', source / 'main.py')
    main = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(main)
    import database
    import pool_reporting
    from models import EvaluationDocuments
    from sqlmodel import select
    engine = create_engine('sqlite://')
    monkeypatch.setattr(database, 'engine', engine)
    monkeypatch.setattr(main, 'create_db_and_tables', lambda: SQLModel.metadata.create_all(engine))
    monkeypatch.setattr(database, 'migrate_dataset_partitions', lambda: None)
    monkeypatch.setattr(pool_reporting, 'migrate_pool_reporting', lambda: None)
    for name in ['add_new_metadata_columns', 'add_datasets_column_to_usecases',
                 'migrate_usecase_datasets_to_jsonb', 'migrate_schema_and_metadata_columns']:
        monkeypatch.setattr(main, name, lambda: None)
    storage = Mock()
    storage.bucket_exists.return_value = True
    monkeypatch.setattr(main, '_get_minio_client', lambda: storage)
    main.on_startup()
    with Session(engine) as session:
        assert {row.use_case for row in session.exec(select(EvaluationDocuments)).all()} == {'AML', 'SCD'}
