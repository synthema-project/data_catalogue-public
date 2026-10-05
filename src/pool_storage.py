"""Apply the durable catalogue decision to the pool's storage access gate.

Commit the decision first: a failed MinIO update leaves access closed and can be
retried through the same decision endpoint without adding another vote.
"""
from urllib.parse import urlparse, unquote
from fastapi import HTTPException
from minio.commonconfig import Tags


def synchronize_validation_tag(pool, client):
    if pool.status not in {'approved', 'approval_pending_storage', 'rejected', 'published'}:
        return
    uri = urlparse(pool.s3_uris.get('synthetic_data', ''))
    if uri.scheme != 's3' or not uri.netloc or not uri.path.strip('/'):
        raise HTTPException(409, 'Pool has no canonical storage object')
    try:
        key = unquote(uri.path.lstrip('/'))
        tags = client.get_object_tags(uri.netloc, key) or Tags.new_object_tags()
        tags['validation_status'] = 'validated' if pool.status in {'approved', 'approval_pending_storage', 'published'} else 'rejected'
        client.set_object_tags(uri.netloc, key, tags)
    except Exception as error:
        raise HTTPException(503, 'Decision saved; retry this decision to synchronize storage access') from error
