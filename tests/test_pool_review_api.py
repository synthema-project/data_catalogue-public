"""Exercise HTTP authorization and persistence without Postgres/Keycloak/MinIO."""
import importlib
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace as NS
from unittest.mock import Mock
import pytest
import httpx
import asyncio
from sqlmodel import Session, create_engine
from sqlalchemy.pool import StaticPool
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
sys.path.insert(0,str(Path(__file__).resolve().parent))


@pytest.fixture
def api(monkeypatch):
    import models
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    for table in [models.SyntheticDataPool.__table__,models.EvaluationDocuments.__table__]:
        table.create(engine)
    db=ModuleType('database')
    for name in ['create_db_and_tables','get_session','add_datasets_column_to_usecases',
                 'add_new_metadata_columns','migrate_usecase_datasets_to_jsonb','migrate_schema_and_metadata_columns']:
        setattr(db,name,lambda: None)
    monkeypatch.setitem(sys.modules,'database',db)
    sys.modules.pop('main',None)
    main=importlib.import_module('main')
    from test_pool_review import pool,user
    p=pool()
    with Session(engine) as session:
        row=models.SyntheticDataPool(pool_id='pool',use_case='AML',sdg_model_name='model',node_name='ICH',n_samples=10,
            status=p.status,validation_details=p.validation_details,validation_reports=p.validation_reports,s3_uris=p.s3_uris)
        session.add(row);session.commit()
    async def session_dependency():
        with Session(engine) as session: yield session
    current=[user()]
    main.app.dependency_overrides[main.get_session]=session_dependency
    async def auth_dependency(): return current[0]
    main.app.dependency_overrides[main.require_authentication]=auth_dependency
    storage=Mock(); storage.get_object_tags.return_value=None
    storage.get_bucket_policy.return_value = '{"Statement": []}'
    monkeypatch.setattr(main,'_get_minio_client',Mock(return_value=storage))
    yield httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),base_url="http://test"),current,main
    main.app.dependency_overrides.clear()
    sys.modules.pop('main',None)


@pytest.mark.asyncio
async def test_http_cannot_read_other_nodes_and_requires_one_expert_per_node(api):
    from test_pool_review import user
    client,current,main=api
    response=await client.get('/synthetic-pools/pool')
    assert response.status_code==200,response.text
    assert response.json()['validation_reports']=={'ICH_privacy':'private-a'}
    assert (await client.get('/synthetic-pools/pool/reports/UMCU_privacy')).status_code==404
    main._get_minio_client.assert_not_called()
    assert (await client.post('/synthetic-pools/pool/approve')).json()['validated'] is False
    current[0]=user('c','UMCU')
    response=await client.post('/synthetic-pools/pool/approve')
    assert response.status_code==200,response.text
    assert response.json()['validated'] is True
    main._get_minio_client.return_value.set_object_tags.assert_called_once()
    assert main._get_minio_client.return_value.set_object_tags.call_args.args[2]['validation_status']=='validated'


@pytest.mark.asyncio
async def test_unknown_expert_cannot_vote_or_replace_roster(api):
    from test_pool_review import user
    client,current,_=api
    current[0]=user('unknown')
    assert (await client.post('/synthetic-pools/pool/approve')).status_code==403


@pytest.mark.asyncio
async def test_storage_failure_keeps_pool_unvalidated_and_retry_keeps_votes(api):
    from test_pool_review import user
    client, current, main = api
    await client.post('/synthetic-pools/pool/approve')
    current[0] = user('c', 'UMCU')
    main._get_minio_client.return_value.set_object_tags.side_effect = RuntimeError('storage unavailable')
    assert (await client.post('/synthetic-pools/pool/approve')).status_code == 503
    response = (await client.get('/synthetic-pools/pool')).json()
    assert response['status'] == 'approval_pending_storage'
    assert response['validated'] is False
    assert response['validation_details']['approved_experts'] == 2
    main._get_minio_client.return_value.set_object_tags.side_effect = None
    response = (await client.post('/synthetic-pools/pool/approve')).json()
    assert response['validated'] is True
    assert response['validation_details']['approved_experts'] == 2


@pytest.mark.asyncio
async def test_all_node_reports_freeze_every_individual_reviewer(api, monkeypatch):
    import expert_directory
    import models
    from test_pool_review import user
    client, current, main = api
    async for session in main.app.dependency_overrides[main.get_session]():
        pool = session.get(models.SyntheticDataPool, 'pool')
        pool.status = 'awaiting_reports'
        pool.validation_details = {'expected_nodes': ['ICH', 'UMCU'],
                                   'required_reports': ['utility', 'privacy', 'fidelity']}
        pool.validation_reports = {}
        session.add(pool); session.commit()
    current[0] = NS(sub='service', username='service', synthema_roles=['FL:ValidationService'],
                    has_role=lambda role: role == 'ValidationService')
    roster = {'a': {'nodes': ['ICH']}, 'b': {'nodes': ['ICH']}, 'c': {'nodes': ['UMCU']}}
    monkeypatch.setattr(expert_directory, 'snapshot_reviewers', lambda nodes: roster)
    for node in ('ICH', 'UMCU'):
        for kind in ('utility', 'privacy', 'fidelity'):
            response = await client.post('/synthetic-pools/pool/validation', json={
                'node_name': node, 'metrics': {'scope': kind, 'fallback': False,
                                            'privacy_evaluated': kind == 'privacy'},
                'report_uri': f's3://synthetic-validation-reports/AML/id/evaluation_reports/{node}_{kind}.html'})
            assert response.status_code == 200, response.text
    assert response.json()['status'] == 'pending_approval'
    current[0] = user()
    response = (await client.get('/synthetic-pools/pool')).json()
    assert response['validation_details']['required_experts'] == 2
    assert set(response['validation_reports']) == {'ICH_utility', 'ICH_privacy', 'ICH_fidelity'}


@pytest.mark.asyncio
@pytest.mark.parametrize("identity", ["user", "service-account"])
async def test_authenticated_caller_registers_without_roles_or_report_access(api, identity):
    client, current, main = api
    current[0] = NS(sub=identity, username=identity,
                    synthema_roles=[], has_role=lambda role: False)
    response = await client.post('/synthetic-pools',
        params={'use_case': 'AML', 'sdg_model_name': 'trained-model'},
        json={'node_name': 'ICH', 'n_samples': 10, 'validation_nodes': ['ICH']})
    assert response.status_code == 200, response.text
    assert response.json()['validated'] is False
    assert (await client.get('/synthetic-pools/pool/reports/ICH_privacy')).status_code == 404
    assert (await client.post('/synthetic-pools/pool/approve')).status_code == 403
    assert (await client.post('/synthetic-pools/pool/start-review')).status_code == 403
    assert (await client.post('/synthetic-pools/pool/validation', json={})).status_code == 403
    main._get_minio_client.assert_not_called()


@pytest.mark.asyncio
async def test_expert_can_register_but_cannot_submit_validation(api):
    client, current, _ = api
    current[0] = NS(sub='expert', username='expert',
                    synthema_roles=['ICH:ExpertCommittee'],
                    has_role=lambda role: role in {'ExpertCommittee', 'Expert Committee'})
    assert (await client.post('/synthetic-pools',
        params={'use_case': 'AML', 'sdg_model_name': 'model'}, json={})).status_code == 200
    assert (await client.post('/synthetic-pools/pool/validation', json={})).status_code == 403
    assert (await client.post('/synthetic-pools/pool/start-review')).status_code == 403


@pytest.mark.asyncio
async def test_report_upload_uses_private_storage_and_service_permission(api):
    client, current, main = api
    current[0] = NS(sub='expert', synthema_roles=['ICH:ExpertCommittee'],
                    has_role=lambda role: role == 'ExpertCommittee')
    files = {'file': ('report.html', b'<html>Report</html>', 'text/html')}
    data = {'experiment_id': 'experiment', 'node_id': 'ICH', 'report_type': 'privacy'}
    assert (await client.post('/synthetic-pools/upload', files=files, data=data)).status_code == 403
    current[0] = NS(sub='validator', username='validator',
                    synthema_roles=['FL:ValidationService'],
                    has_role=lambda role: role == 'ValidationService')
    response = await client.post('/synthetic-pools/upload', files=files, data=data)
    assert response.status_code == 200, response.text
    assert response.json()['uri'] == 's3://synthetic-validation-reports/models/experiment/evaluation_reports/ICH_privacy.html'
    storage = main._get_minio_client.return_value
    storage.get_bucket_policy.assert_called_with('synthetic-validation-reports')
    storage.get_bucket_policy.return_value = '{"Statement":[{"Effect":"Allow","Principal":"*","Action":"s3:GetObject"}]}'
    storage.put_object.reset_mock()
    assert (await client.post('/synthetic-pools/upload', files=files, data=data)).status_code == 503
    storage.put_object.assert_not_called()


@pytest.mark.asyncio
async def test_authenticated_caller_can_upload_pool_without_roles(api):
    client, current, main = api
    current[0] = NS(sub='service', username='service', synthema_roles=[],
                    has_role=lambda role: False)
    response = await client.post('/synthetic-pools/upload',
        files={'file': ('pool.csv', b'a,b\n1,2\n', 'text/csv')},
        data={'experiment_id': 'experiment'})
    assert response.status_code == 200, response.text
    assert response.json()['uri'] == 's3://synthema-catalogue/models/experiment/synthetic_big_pool.csv'
    main._get_minio_client.return_value.put_object.assert_called_once()


@pytest.mark.asyncio
async def test_optional_fidelity_does_not_block_expert_review(api, monkeypatch):
    import expert_directory
    client, current, _ = api
    current[0] = NS(sub='service', username='service', synthema_roles=['FL:ValidationService'],
                    has_role=lambda role: role == 'ValidationService')
    monkeypatch.setattr(expert_directory, 'snapshot_reviewers',
                        lambda nodes: {'expert': {'username': 'expert', 'nodes': ['ICH']}})
    response = await client.post('/synthetic-pools',
        params={'use_case': 'AML', 'sdg_model_name': 'model'},
        json={'node_name': 'ICH', 'n_samples': 10, 'validation_nodes': ['ICH'],
              'required_reports': ['utility', 'privacy'],
              's3_uris': {'synthetic_data': 's3://pools/AML/id/pool.csv'}})
    assert response.status_code == 200, response.text
    pool_id = response.json()['pool_id']
    for kind in ('utility', 'privacy'):
        response = await client.post(f'/synthetic-pools/{pool_id}/validation', json={
            'node_name': 'ICH', 'metrics': {'scope': kind, 'fallback': False,
                                          'privacy_evaluated': kind == 'privacy'},
            'report_uri': f's3://synthetic-validation-reports/AML/id/evaluation_reports/ICH_{kind}.html'})
        assert response.status_code == 200, response.text
    assert response.json()['status'] == 'pending_approval'
    details = (await client.get(f'/synthetic-pools/{pool_id}')).json()['validation_details']
    assert details['required_reports'] == ['utility', 'privacy']


@pytest.mark.asyncio
@pytest.mark.parametrize('required', [[], ['utility'], ['privacy'], ['fidelity']])
async def test_optional_reports_cannot_remove_utility_or_privacy(api, required):
    client, _, _ = api
    response = await client.post('/synthetic-pools',
        params={'use_case': 'AML', 'sdg_model_name': 'model'},
        json={'required_reports': required})
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_fallback_registration_persists_report_for_expert_inspection(api):
    import models
    from test_pool_review import user
    client, current, main = api
    async for session in main.app.dependency_overrides[main.get_session]():
        pool = session.get(models.SyntheticDataPool, 'pool')
        pool.status = 'awaiting_reports'
        pool.validation_details = {'expected_nodes': ['ICH'], 'required_reports': ['utility', 'privacy']}
        pool.validation_reports = {}
        session.add(pool); session.commit()
    current[0] = NS(sub='service', username='service', synthema_roles=['FL:ValidationService'],
                    has_role=lambda role: role == 'ValidationService')
    for kind in ('utility', 'privacy'):
        response = await client.post('/synthetic-pools/pool/validation', json={
            'node_name': 'ICH', 'metrics': {'scope': kind, 'fallback': True, 'privacy_evaluated': False},
            'report_uri': f's3://synthetic-validation-reports/AML/id/evaluation_reports/ICH_{kind}.html'})
        assert response.status_code == 200, response.text
        assert response.json()['status'] == 'awaiting_reports'
    current[0] = user()
    response = (await client.get('/synthetic-pools/pool')).json()
    assert set(response['validation_reports']) == {'ICH_utility', 'ICH_privacy'}
    assert response['validation_details']['report_status']['ICH_privacy']['fallback'] is True
    assert response['validated'] is False
    assert response['validation_details']['can_review'] is False
    assert (await client.post('/synthetic-pools/pool/approve')).status_code != 200
