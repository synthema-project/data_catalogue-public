"""Register a two-partition AML collection through the real catalogue handler."""
import asyncio
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from sqlmodel import Session, create_engine, select


def test_train_test_collection_persists_and_remains_discoverable(monkeypatch):
    source = Path(__file__).resolve().parents[1]
    monkeypatch.syspath_prepend(str(source))
    spec = importlib.util.spec_from_file_location('catalogue_two_partition_test', source / 'main.py')
    main = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(main)
    from models import NodeDatasetInfo, UseCase
    engine = create_engine('sqlite://')
    NodeDatasetInfo.__table__.create(engine)
    UseCase.__table__.create(engine)
    user = SimpleNamespace(has_role=lambda role: role == 'Admin')
    with Session(engine) as session:
        for role, count in [('train', 8), ('test', 2), ('schema', 0)]:
            record = NodeDatasetInfo(node='ICH', use_case='AML', path=f'AML_ICH_collection_{role}',
                dataset_role=role, num_records=count, collection_id='collection',
                configuration_version='frozen-version', dataset_metadata={},
                dataset_meta={'use_case': 'AML'}, evaluation_configuration={'version': '1'})
            asyncio.run(main.save_dataset_info_to_database_endpoint(record, session, user))
        session.expire_all()
        records = session.exec(select(NodeDatasetInfo)).all()
        assert {r.dataset_role for r in records} == {'train', 'test', 'schema'}
        assert {r.configuration_version for r in records} == {'frozen-version'}
        assert {r.collection_id for r in records} == {'collection'}
        assert sum(r.num_records for r in records) == 10
        assert len(session.get(UseCase, 'AML').datasets['ICH']) == 3
