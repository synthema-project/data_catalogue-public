"""Snapshot enabled individual experts from Keycloak's administrator API."""
import os
from urllib.parse import quote
import requests
from fastapi import HTTPException
from types import SimpleNamespace
from pool_review import expert_nodes


def snapshot_reviewers(nodes):
    from config import KEYCLOAK_SERVER_URL, KEYCLOAK_REALM_NAME, KEYCLOAK_CLIENT_ID
    client = KEYCLOAK_CLIENT_ID
    secret = os.getenv('KEYCLOAK_CLIENT_SECRET')
    if not client or not secret:
        raise HTTPException(503, 'Expert directory service credentials are not configured')
    base = KEYCLOAK_SERVER_URL.rstrip('/')
    realm = quote(KEYCLOAK_REALM_NAME, safe='')
    try:
        with requests.Session() as session:
            response = session.post(f'{base}/realms/{realm}/protocol/openid-connect/token',
                data={'grant_type': 'client_credentials', 'client_id': client, 'client_secret': secret}, timeout=20)
            response.raise_for_status()
            session.headers['Authorization'] = 'Bearer ' + response.json()['access_token']
            roster = {}
            offset = 0
            while True:
                response = session.get(f'{base}/admin/realms/{realm}/users',
                    params={'first': offset, 'max': 100, 'briefRepresentation': 'false'}, timeout=20)
                response.raise_for_status()
                users = response.json()
                for user in users:
                    if not user.get('enabled') or user.get('serviceAccountClientId'):
                        continue
                    roles = user.get('attributes', {}).get('synthemaRoles', [])
                    if isinstance(roles, str):
                        roles = [roles]
                    participating = expert_nodes(SimpleNamespace(synthema_roles=roles)) & set(nodes)
                    if participating:
                        roster[user['id']] = {'username': user['username'], 'nodes': sorted(participating)}
                offset += len(users)
                if len(users) < 100:
                    break
    except (requests.RequestException, KeyError, TypeError, ValueError) as error:
        raise HTTPException(503, 'Unable to enumerate required experts from Keycloak') from error
    covered = {node for reviewer in roster.values() for node in reviewer['nodes']}
    if not nodes or not set(nodes).issubset(covered):
        raise HTTPException(409, 'Every participating node must have at least one enabled expert')
    return roster
