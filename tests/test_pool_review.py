from pathlib import Path
import sys
from types import SimpleNamespace as NS
import pytest
from fastapi import HTTPException
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from pool_review import decide, visible_reports, review_summary
from pool_reporting import attach_report, start_review


def pool():
    return NS(status='pending_approval', validation_details={
        'expected_nodes': ['ICH', 'UMCU'], 'required_reports': ['utility','privacy','fidelity'],
        'completed_reports': {node: {k: {} for k in ('utility','privacy','fidelity')} for node in ('ICH','UMCU')},
        'reviewers': {'a': {'nodes':['ICH']}, 'b': {'nodes':['ICH']}, 'c': {'nodes':['UMCU']}},
        'decisions': {}}, validation_reports={'ICH_privacy':'private-a','UMCU_privacy':'private-b'},
        s3_uris={'synthetic_data':'s3://pools/AML/id/data.csv'})


def user(uid='a', node='ICH'):
    return NS(sub=uid, username=uid, synthema_roles=[node+':ExpertCommittee'])


def test_every_individual_must_approve_and_retries_do_not_count_twice():
    p=pool()
    decide(p,user(),'approved')
    decide(p,user(),'approved')
    decide(p,user('c','UMCU'),'approved')
    assert p.status == 'pending_approval'  # Both nodes voted, but expert b has not.
    assert review_summary(p,user())['approved_experts']==2
    decide(p,user('b'),'approved')
    assert p.status == 'approved'


def test_report_access_is_scoped_to_current_node_role():
    p=pool()
    assert visible_reports(p,user()) == {'ICH_privacy':'private-a'}
    assert visible_reports(p,user('x','OTHER')) == {}
    assert visible_reports(p,NS(synthema_roles=['ICH:Admin'])) == {}


@pytest.mark.parametrize('reviewer',[user('outsider'),user('a','UMCU')])
def test_unknown_or_wrong_node_expert_cannot_vote(reviewer):
    with pytest.raises(HTTPException) as e:
        decide(pool(),reviewer,'approved')
    assert e.value.status_code==403


def test_missing_reports_or_empty_roster_never_approve():
    p=pool(); p.validation_details['completed_reports']['UMCU'].pop('privacy')
    with pytest.raises(HTTPException): decide(p,user(),'approved')
    p=pool(); p.validation_details['reviewers']={}
    with pytest.raises(HTTPException): decide(p,user(),'approved')


def test_one_rejection_rejects_pool_and_votes_cannot_be_changed():
    p=pool(); decide(p,user(),'rejected','Unacceptable disclosure risk')
    assert p.status=='rejected'
    with pytest.raises(HTTPException): decide(p,user(),'approved')
    with pytest.raises(HTTPException): decide(p,user('b'),'approved')


def test_privacy_requires_real_evaluation_and_node_owned_uri():
    p=pool(); p.status='awaiting_reports'
    payload={'node_name':'ICH','metrics':{'scope':'privacy','privacy_evaluated':False,'fallback':False},
             'report_uri':'s3://synthetic-validation-reports/AML/id/evaluation_reports/ICH_privacy.html'}
    with pytest.raises(HTTPException): attach_report(p,payload)
    payload['metrics']['privacy_evaluated']=True
    payload['report_uri']='s3://synthetic-validation-reports/AML/id/evaluation_reports/UMCU_privacy.html'
    with pytest.raises(HTTPException): attach_report(p,payload)
    payload['report_uri']='s3://synthetic-validation-reports/AML/id/evaluation_reports/ICH_privacy.html'
    attach_report(p,payload)
    assert p.status=='awaiting_reviewers'


def test_roster_is_frozen_only_once(monkeypatch):
    import expert_directory
    p=pool();p.validation_details.pop('reviewers');p.status='awaiting_reviewers'
    monkeypatch.setattr(expert_directory,'snapshot_reviewers',lambda nodes: {'a':{'nodes':['ICH']},'c':{'nodes':['UMCU']}})
    start_review(p)
    assert p.status=='pending_approval'
    with pytest.raises(HTTPException): start_review(p)


def test_empty_snapshot_is_not_review_readiness(monkeypatch):
    import expert_directory
    p = pool(); p.validation_details.pop('reviewers'); p.status = 'awaiting_reviewers'
    monkeypatch.setattr(expert_directory, 'snapshot_reviewers', lambda nodes: {})
    with pytest.raises(HTTPException):
        start_review(p)
    assert p.status == 'awaiting_reviewers'
