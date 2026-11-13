from pathlib import Path
import sys
import pytest
from fastapi import HTTPException
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from evaluation_config import validate_documents


def docs():
    return {'title':'Test', 'description':'Artificial fixture', 'version':'1', 'schema_version':'1', 'theme':['Health'], 'health_category':['Electronic Health Records (EHR)', 'Human genetic, epigenomic and genomic data', 'Data from medical registries and mortality registries'], 'use_case':'AML','variables':[{'name':'age','datatype':'Number','description':'Age'}, {'name':'outcome','datatype':'Number','description':'Outcome'}]}, {
        'privacy_evaluation':{'known_attributes':['age'],'sensitive_attributes':['outcome'],'differential_privacy':False},
        'utility_evaluation':{'clinical_variables':['age'],'genomic_variables':[]}}


def test_version_tracks_content_and_invalid_columns_fail():
    m,e=docs(); first=validate_documents('AML',m,e)
    assert first==validate_documents('AML',m,e)
    e['privacy_evaluation']['split_holdout_data']=0.3
    assert first!=validate_documents('AML',m,e)
    e['privacy_evaluation']['known_attributes']=['unknown']
    with pytest.raises(HTTPException): validate_documents('AML',m,e)


def test_draft_and_wrong_disease_are_rejected():
    m,e=docs()
    with pytest.raises(HTTPException): validate_documents('SCD',m,e)
    e['draft']=True
    with pytest.raises(HTTPException): validate_documents('AML',m,e)


def test_survival_covariates_must_exist_in_metadata():
    m, e = docs()
    e['utility_evaluation']['survival_endpoints'] = [{
        'name': 'Survival', 'time_column': 'age', 'event_column': 'outcome',
        'stratification': 'age', 'description': 'Test endpoint', 'covariates': ['age'],
    }]
    validate_documents('AML', m, e)
    e['utility_evaluation']['survival_endpoints'][0]['covariates'] = ['unknown']
    with pytest.raises(HTTPException, match='unknown'):
        validate_documents('AML', m, e)
