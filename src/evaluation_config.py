"""Versioned central metadata and evaluation documents. No clinical defaults."""
import hashlib
import json
from pathlib import Path
from jsonschema import Draft7Validator
from fastapi import HTTPException


def validate_documents(use_case, metadata, evaluation):
    for document, filename in ((metadata, 'dataset_metadata_schema_health_dcat.json'),
                               (evaluation, 'evaluation_configuration_schema.json')):
        schema = json.loads((Path(__file__).parent / 'configuration_schemas' / filename).read_text())
        errors = sorted(Draft7Validator(schema).iter_errors(document), key=lambda error: str(error.path))
        if errors:
            raise HTTPException(422, 'Invalid configuration: ' + errors[0].message)
    if use_case not in {'AML', 'SCD'} or metadata.get('use_case') != use_case:
        raise HTTPException(422, 'Configuration disease must match metadata.use_case')
    variables = metadata.get('variables', [])
    names = [v.get('name') for v in variables]
    if not names or len(set(names)) != len(names) or not all(isinstance(n, str) and n for n in names):
        raise HTTPException(422, 'Metadata must define unique variable names')
    privacy = evaluation.get('privacy_evaluation', {})
    utility = evaluation.get('utility_evaluation', {})
    lists = [privacy.get('known_attributes'), privacy.get('sensitive_attributes'),
             utility.get('clinical_variables'), utility.get('genomic_variables')]
    if any(not isinstance(values, list) or not all(isinstance(v, str) for v in values) for values in lists):
        raise HTTPException(422, 'Supply privacy known/sensitive and utility clinical/genomic attribute lists')
    if not lists[0] or not lists[1]:
        raise HTTPException(422, 'Privacy known and sensitive attributes must not be empty')
    if not lists[2] and not lists[3]:
        raise HTTPException(422, 'Utility evaluation must reference clinical or genomic variables')
    referenced = set().union(*map(set, lists))
    for endpoint in utility.get('survival_endpoints') or []:
        referenced.update(endpoint[k] for k in ('time_column', 'event_column', 'stratification') if endpoint.get(k))
        referenced.update(endpoint.get('covariates') or [])
    missing = referenced - set(names)
    if missing:
        raise HTTPException(422, 'Evaluation references unknown columns: ' + ', '.join(sorted(missing)))
    if set(lists[0]) & set(lists[1]):
        raise HTTPException(422, 'Attacker-known and sensitive attributes must be disjoint')
    fraction = privacy.get('split_holdout_data', 0.5)
    if isinstance(fraction, bool) or not isinstance(fraction, (int, float)) or not 0 < fraction < 1:
        raise HTTPException(422, 'Privacy split_holdout_data must be between 0 and 1')
    if evaluation.get('draft'):
        raise HTTPException(422, 'Draft configurations cannot be activated')
    return hashlib.sha256(json.dumps({'metadata': metadata, 'evaluation': evaluation},
                          sort_keys=True, separators=(',', ':')).encode()).hexdigest()
