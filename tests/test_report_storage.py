import json
from pathlib import Path
import sys
from unittest.mock import Mock
import pytest
from minio.error import S3Error
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from report_storage import require_private_bucket


def test_absence_of_public_policy_is_private():
    client = Mock()
    client.get_bucket_policy.side_effect = S3Error(response=None, code='NoSuchBucketPolicy', message='none', resource=None, request_id=None, host_id=None)
    require_private_bucket(client, 'reports')


@pytest.mark.parametrize('principal', ['*', {'AWS': '*'}, {'AWS': ['*']}])
def test_anonymous_policy_cannot_store_or_register_reports(principal):
    client = Mock()
    client.get_bucket_policy.return_value = json.dumps({'Statement': [
        {'Effect': 'Allow', 'Principal': principal, 'Action': 's3:GetObject'}]})
    with pytest.raises(ValueError, match='anonymous'):
        require_private_bucket(client, 'reports')


def test_policy_lookup_failure_does_not_assume_private():
    client = Mock(); client.get_bucket_policy.side_effect = RuntimeError('Access denied')
    with pytest.raises(RuntimeError):
        require_private_bucket(client, 'reports')


def test_negative_principal_policy_cannot_open_reports():
    client = Mock()
    client.get_bucket_policy.return_value = json.dumps({'Statement': [
        {'Effect': 'Allow', 'NotPrincipal': {'AWS': 'arn:aws:iam::example:user/one'}}]})
    with pytest.raises(ValueError, match='anonymous'):
        require_private_bucket(client, 'reports')
