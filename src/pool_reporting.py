"""Persist utility report references without implying privacy or expert approval."""
import os
from urllib.parse import urlparse
from fastapi import HTTPException

def migrate_pool_reporting():
    from sqlalchemy import text
    from database import engine
    with engine.begin() as connection:
        connection.execute(text(
            "ALTER TABLE synthetic_data_pools ADD COLUMN IF NOT EXISTS "
            "validation_details JSON NOT NULL DEFAULT '{}'"
        ))

def attach_utility_report(pool, payload):
    if pool.status not in {"awaiting_reports", "utility_reports_ready"}:
        raise HTTPException(status_code=409, detail="Pool is not accepting utility reports")
    details = dict(pool.validation_details or {})
    node = payload.get("node_name")
    expected = details.get("expected_nodes", [])
    if not isinstance(node, str) or node not in expected:
        raise HTTPException(status_code=422, detail="Report node is not a participant of this pool")
    metrics = payload.get("metrics")
    if not isinstance(metrics, dict) or metrics.get("scope") != "aml_utility" or metrics.get("privacy_evaluated") is not False:
        raise HTTPException(status_code=422, detail="Expected an AML utility-only report")
    uri = payload.get("report_uri")
    source = urlparse(pool.s3_uris.get("synthetic_data", ""))
    report = urlparse(uri) if isinstance(uri, str) else None
    prefix = source.path.rsplit("/", 1)[0] + "/evaluation_reports/"
    if (report is None or source.scheme != "s3" or report.scheme != "s3"
        or report.netloc != source.netloc or not report.path.startswith(prefix)
        or not report.path.endswith(".html") or ".." in report.path.split("/")):
        raise HTTPException(status_code=422, detail="Report must be an HTML object within this pool")
    from urllib.parse import quote
    key = quote(node, safe="") + "_utility"
    pool.validation_reports = {**(pool.validation_reports or {}), key: uri}
    reports = {**details.get("utility_reports", {}), node: metrics}
    pool.validation_details = {**details, "utility_reports": reports, "privacy_evaluated": False}
    if expected and all(n in reports for n in expected):
        pool.status = "utility_reports_ready"


def attach_report(pool, payload):
    """Store evaluator or MSI fallback reports; only genuine results complete evaluation."""
    from urllib.parse import quote
    from pool_review import reports_complete
    if pool.status not in {'awaiting_reports', 'utility_reports_ready', 'awaiting_reviewers'}:
        raise HTTPException(409, 'Pool is no longer accepting reports')
    details = dict(pool.validation_details or {})
    node = payload.get('node_name')
    metrics = payload.get('metrics', {})
    kind = metrics.get('scope') if isinstance(metrics, dict) else None
    if kind == 'aml_utility':
        kind = 'utility'
    if node not in details.get('expected_nodes', []) or kind not in {'utility', 'privacy', 'fidelity'}:
        raise HTTPException(422, 'Invalid participant or report type')
    if not isinstance(metrics.get('fallback'), bool):
        raise HTTPException(422, 'Report must explicitly identify whether it is a fallback')
    if kind == 'privacy' and metrics.get('privacy_evaluated') is not (not metrics['fallback']):
        raise HTTPException(422, 'Privacy evaluation status must match the report type')
    source = urlparse(pool.s3_uris.get('synthetic_data', ''))
    report = urlparse(payload.get('report_uri', ''))
    expected_path = source.path.rsplit('/', 1)[0] + '/evaluation_reports/' + quote(node, safe='') + '_' + kind + '.html'
    if source.scheme != 's3' or report.scheme != 's3' or report.netloc != os.getenv("MINIO_REPORT_BUCKET", "synthetic-validation-reports") or report.path != expected_path:
        raise HTTPException(422, 'Report must be the canonical HTML object for this node and pool')
    pool.validation_reports = {**(pool.validation_reports or {}), quote(node, safe='') + '_' + kind: payload['report_uri']}
    completed = dict(details.get('completed_reports', {}))
    completed[node] = {**completed.get(node, {}), kind: metrics}
    pool.validation_details = {**details, 'completed_reports': completed}
    pool.status = 'awaiting_reviewers' if reports_complete(pool) else 'awaiting_reports'


def start_review(pool):
    from pool_review import reports_complete
    from expert_directory import snapshot_reviewers
    if not reports_complete(pool):
        raise HTTPException(409, 'All participating nodes must finish all required reports')
    details = dict(pool.validation_details or {})
    if details.get('reviewers'):
        raise HTTPException(409, 'Reviewer roster is already frozen')
    roster = snapshot_reviewers(details['expected_nodes'])
    covered = {node for reviewer in roster.values() for node in reviewer.get('nodes', [])}
    if not roster or not set(details['expected_nodes']).issubset(covered):
        raise HTTPException(409, 'Every participating node must have required individual experts')
    pool.validation_details = {**details, 'reviewers': roster, 'decisions': {}}
    pool.status = 'pending_approval'
