"""Only the catalogue health endpoint can be accessed without a token."""
import importlib.util
from pathlib import Path
from fastapi.testclient import TestClient


def test_probe_public_and_catalogue_data_protected(monkeypatch):
    import auth
    monkeypatch.setattr(auth, 'AUTH_DISABLE_TESTS', False)
    spec = importlib.util.spec_from_file_location('catalogue_health_test', Path(__file__).resolve().parents[1] / 'main.py')
    main = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(main)
    client = TestClient(main.app)
    assert client.get('/healthcheck').status_code == 200
    for path in ('/metadata', '/synthetic-pools', '/evaluation-configurations/AML'):
        assert client.get(path).status_code in (401, 403)
    assert client.post('/synthetic-pools',
        params={'use_case': 'AML', 'sdg_model_name': 'model'}, json={}).status_code in (401, 403)
    assert client.post('/synthetic-pools/upload',
        files={'file': ('pool.csv', b'a\n1\n', 'text/csv')},
        data={'experiment_id': 'experiment'}).status_code in (401, 403)
