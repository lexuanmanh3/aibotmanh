"""Actual native-tool receipts with temporary workspace data and scoped API requests."""

import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from aibotmanh.api import create_app
from aibotmanh.schemas import KnowledgeToolCheck, KnowledgeToolReceipt


class ToolRegistryTests(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.token = 'owner-tool-check-fixture-only-' + 'x' * 32
        self.enterContext(patch.dict(os.environ, {'APP_TOKEN': self.token}))
        self.client = self.enterContext(TestClient(create_app(directory / 'tools.db'),
                                                   headers={'Authorization': 'Bearer ' + self.token}))

    def check(self, project=1, **overrides):
        return self.client.post(f'/api/tools/knowledge.read/check?project_id={project}',
                                json={'query': 'coffeefixture', 'agent_id': 'research', **overrides})

    def document(self, project, *, confirm):
        query = f'?project_id={project}'
        response = self.client.post('/api/knowledge' + query, json={
            'title': 'TOOL TEST FIXTURE', 'source_label': 'fixture source', 'content': 'coffeefixture evidence',
        })
        self.assertEqual(response.status_code, 200, response.text)
        item = response.json()
        if confirm:
            review = self.client.post(f"/api/knowledge/{item['id']}/review" + query, json={
                'version_id': item['version_id'], 'decision': 'confirm', 'attestation': 'owner test fixture',
            })
            self.assertEqual(review.status_code, 200, review.text)

    def test_catalog_and_native_check_use_existing_knowledge_permissions_and_persist_only_metadata(self):
        other = self.client.post('/api/projects', json={'name': 'TOOLS OTHER FIXTURE'}).json()['id']
        self.document(other, confirm=True)
        self.document(1, confirm=False)
        self.assertEqual(self.check().json()['match_count'], 0)
        for _ in range(6):
            self.document(1, confirm=True)
        checked = self.check()
        self.assertEqual(checked.status_code, 200, checked.text)
        self.assertEqual(checked.json()['match_count'], 5)
        self.assertNotIn('coffeefixture', checked.text)
        catalog = {item['id']: item for item in self.client.get('/api/tools?project_id=1').json()}
        self.assertFalse(catalog['external.publish']['implemented'])
        self.assertIn('research', catalog['knowledge.read']['agent_ids'])
        self.assertEqual(catalog['knowledge.read']['check']['last_result']['id'], checked.json()['id'])
        self.assertEqual(self.client.get(f'/api/tools/checks?project_id={other}').json(), [])
        history = self.client.get('/api/tools/checks?project_id=1')
        self.assertEqual([item['match_count'] for item in history.json()], [5, 0])
        self.assertNotIn('coffeefixture', history.text)

    def test_catalog_contract_matches_validated_request_and_receipt(self):
        catalog = self.client.get('/api/tools?project_id=1').json()
        tool = next(item for item in catalog if item['id'] == 'knowledge.read')
        contract = tool['check']['contract']
        sha = contract.pop('sha256')
        self.assertEqual(sha, hashlib.sha256(json.dumps(contract, sort_keys=True, separators=(',', ':')).encode()).hexdigest())
        self.assertEqual(contract['input_schema'], KnowledgeToolCheck.model_json_schema())
        self.assertEqual(contract['output_schema'], KnowledgeToolReceipt.model_json_schema())
        self.assertEqual(contract['version'], tool['check']['version'])
        receipt = KnowledgeToolReceipt.model_validate(self.check().json())
        self.assertEqual(receipt.tool_version, contract['version'])
        self.assertEqual(self.check(unsupported_argument='fixture').status_code, 422)

    def test_check_rejects_scope_permission_pause_and_secret_before_logging(self):
        reader = self.client.post('/api/projects/1/credentials', json={'label': 'fixture reader', 'role': 'reader'}).json()['token']
        headers = {'Authorization': 'Bearer ' + reader}
        self.assertEqual(self.client.get('/api/tools?project_id=1', headers=headers).status_code, 403)
        self.assertEqual(self.client.post('/api/tools/knowledge.read/check?project_id=1', headers=headers,
                                          json={'agent_id': 'research', 'query': 'fixture'}).status_code, 403)
        self.assertEqual(self.check(project=999).status_code, 404)
        self.assertEqual(self.check(agent_id='manager').status_code, 403)
        self.assertEqual(self.check(query=self.token).status_code, 422)
        self.assertEqual(self.check(query='!').status_code, 422)
        self.client.put('/api/projects/1/pause', json={'paused': True})
        self.assertEqual(self.check().status_code, 409)
        self.client.put('/api/projects/1/pause', json={'paused': False})
        self.client.put('/api/projects/1/permissions', json={'tool': 'knowledge.read', 'enabled': False})
        self.assertEqual(self.check().status_code, 403)
        self.assertEqual(self.client.get('/api/tools/checks?project_id=1').json(), [])
