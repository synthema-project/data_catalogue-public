"""Node-scoped reports and one required approval per participating node."""
from datetime import datetime, timezone
from urllib.parse import quote
from fastapi import HTTPException


def expert_nodes(user):
    nodes = set()
    for value in user.synthema_roles:
        node, sep, role = value.rpartition(':')
        if sep and ''.join(c for c in role.lower() if c.isalnum()) == 'expertcommittee':
            nodes.add(node)
    return nodes


def visible_reports(pool, user):
    allowed = expert_nodes(user) & set((pool.validation_details or {}).get('expected_nodes', []))
    keys = {quote(node, safe='') + '_' + kind for node in allowed for kind in ('utility', 'privacy', 'fidelity')}
    return {k: v for k, v in (pool.validation_reports or {}).items() if k in keys}


def approved_nodes(details):
    roster = details.get('reviewers', {})
    approvals = {
        node
        for uid, vote in details.get('decisions', {}).items()
        if vote.get('decision') == 'approved'
        for node in roster.get(uid, {}).get('nodes', [])
    }
    return approvals.intersection(details.get('expected_nodes', []))


def review_summary(pool, user):
    details = pool.validation_details or {}
    roster = details.get('reviewers', {})
    votes = details.get('decisions', {})
    expected = set(details.get('expected_nodes', []))
    approved = approved_nodes(details)
    my_decision = votes.get(user.sub, {}).get('decision')
    reviewer = roster.get(user.sub)
    eligible = bool(reviewer and reviewer.get('nodes')) and set(reviewer['nodes']).issubset(expert_nodes(user))
    return {
        'report_status': {key: {'fallback': metrics.get('fallback', False),
                                'privacy_evaluated': metrics.get('privacy_evaluated', False)}
                          for node, reports in details.get('completed_reports', {}).items()
                          for kind, metrics in reports.items()
                          for key in [quote(node, safe='') + '_' + kind]
                          if key in visible_reports(pool, user)},
        'expected_nodes': details.get('expected_nodes', []),
        'required_reports': details.get('required_reports', ['utility', 'privacy', 'fidelity']),
        # Retain the API field names for existing clients.
        'required_experts': len(expected),
        'approved_experts': len(approved),
        'my_decision': my_decision,
        'can_review': eligible and (
            (pool.status == 'pending_approval' and (
                user.sub not in votes or (my_decision == 'approved' and expected == approved)
            ))
            or (pool.status == 'approval_pending_storage' and my_decision == 'approved')
        ),
    }


def reports_complete(pool):
    details = pool.validation_details or {}
    nodes = details.get('expected_nodes', [])
    required = details.get('required_reports', ['utility', 'privacy', 'fidelity'])
    completed = details.get('completed_reports', {})
    return bool(nodes) and bool(required) and all(
        all(kind in completed.get(node, {})
            and completed[node][kind].get('fallback') is not True
            and (kind != 'privacy' or completed[node][kind].get('privacy_evaluated') is not False)
            for kind in required) for node in nodes
    )


def decide(pool, user, decision, reason=''):
    if decision not in {'approved', 'rejected'}:
        raise ValueError('Unsupported decision')
    details = dict(pool.validation_details or {})
    reviewer = details.get('reviewers', {}).get(user.sub)
    if not reviewer or not reviewer.get('nodes') or not set(reviewer['nodes']).issubset(expert_nodes(user)):
        raise HTTPException(403, 'Not a required expert for this pool')
    votes = dict(details.get('decisions', {}))
    if user.sub in votes:
        if votes[user.sub]['decision'] != decision:
            raise HTTPException(409, 'Your decision has already been recorded')
        if decision == 'approved' and pool.status == 'pending_approval' and reports_complete(pool):
            complete_approval(pool, user, datetime.now(timezone.utc))
        return
    if pool.status != 'pending_approval' or not reports_complete(pool):
        raise HTTPException(409, 'All required reports must be ready before review')
    now = datetime.now(timezone.utc)
    votes[user.sub] = {'decision': decision, 'username': user.username,
                       'at': now.isoformat(), 'reason': reason}
    pool.validation_details = {**details, 'decisions': votes}
    if decision == 'rejected':
        pool.status = 'rejected'
        pool.rejected_by = user.username
        pool.rejected_at = now
        pool.rejection_reason = reason
    else:
        complete_approval(pool, user, now)
    pool.updated_at = now


def complete_approval(pool, user, now):
    details = pool.validation_details
    if set(details['expected_nodes']) == approved_nodes(details):
        pool.status = 'approved'
        pool.approved_by = user.username
        pool.approved_at = now
        pool.updated_at = now
