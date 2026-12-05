from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from contextlib import ExitStack

from aibotmanh.auth import Principal
from aibotmanh.knowledge import KnowledgeService
from aibotmanh.schemas import KnowledgeCreate, KnowledgeReview
from aibotmanh.storage import connect, initialize


class Workspace(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'capabilities.sqlite'
        initialize(self.path)
        stack = self.enterContext(ExitStack())
        self.db = stack.enter_context(connect(self.path))
        self.owner = Principal(owner=True)
        self.editor = Principal(owner=False, project_id=1, role='editor')
        self.reader = Principal(owner=False, project_id=1, role='reader')
        with self.db:
            self.other = self.db.execute('INSERT INTO projects(name,description) VALUES (?,?)',
                                         ('PROJECT TWO FIXTURE', 'private context fixture')).lastrowid

    def task(self, project_id=1, request='TEST FIXTURE: soạn hướng dẫn logistics'):
        with self.db:
            return self.db.execute('INSERT INTO tasks(project_id,request,agent) VALUES (?,?,?)',
                                   (project_id, request, 'content')).lastrowid

    def knowledge(self, project_id=1, *, confirmed=True):
        service = KnowledgeService(self.path)
        value = KnowledgeCreate(title='Logistics TEST FIXTURE', content='Logistics fixture giao ngày thứ Ba.',
                                source_label='Bảng giờ TEST FIXTURE', source_url='https://example.org/fixtures')
        item = service.create(project_id, value, 'owner')
        if confirmed:
            review = KnowledgeReview(version_id=item['version_id'], decision='confirm', attestation='TEST FIXTURE ONLY')
            service.review(item['id'], project_id, review)
        return item
