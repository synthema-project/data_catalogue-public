"""Store versioned configuration pairs and bootstrap the image's bundled defaults."""
import io
import json
import os
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session
from evaluation_config import validate_documents
from models import EvaluationDocuments

CONFIGURATION_ROOT = Path(__file__).resolve().parent / 'configurations'


def bundled_configurations():
    configurations = {}
    for disease in ('AML', 'SCD'):
        payload = {
            name: json.loads((CONFIGURATION_ROOT / f'{disease.lower()}-{name}.json').read_text())
            for name in ('metadata', 'evaluation')
        }
        validate_documents(disease, **payload)
        configurations[disease] = payload
    return configurations


def store_configuration(use_case, payload, session, client_factory):
    if payload.get('draft'):
        raise HTTPException(422, 'Review the clinical configuration candidate before publishing it')
    metadata, evaluation = payload.get('metadata', {}), payload.get('evaluation', {})
    version = validate_documents(use_case, metadata, evaluation)
    existing = session.get(EvaluationDocuments, version)
    if existing:
        return existing.model_dump()
    bucket = os.getenv('MINIO_CONFIGURATION_BUCKET', 'evaluation-configurations')
    client = client_factory()
    if not client.bucket_exists(bucket):
        client.make_bucket(bucket)
    uris = {}
    for name, document in [('metadata.json', metadata), ('evaluation_config.json', evaluation)]:
        key = f'{use_case}/{version}/{name}'
        data = json.dumps(document).encode()
        client.put_object(bucket, key, io.BytesIO(data), len(data), content_type='application/json')
        uris[name] = f's3://{bucket}/{key}'
    record = EvaluationDocuments(version=version, use_case=use_case,
        documents={'metadata': metadata, 'evaluation': evaluation}, s3_uris=uris)
    session.add(record)
    try:
        session.commit()
    except IntegrityError:
        # Another replica may have stored this identical version during startup.
        session.rollback()
        existing = session.get(EvaluationDocuments, version)
        if existing:
            return existing.model_dump()
        raise
    session.refresh(record)
    return record.model_dump()


def bootstrap_configurations(engine, client_factory):
    configurations = bundled_configurations()
    with Session(engine) as session:
        return {disease: store_configuration(disease, payload, session, client_factory)['version']
                for disease, payload in configurations.items()}
