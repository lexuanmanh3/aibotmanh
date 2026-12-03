from fastapi import HTTPException

from aibotmanh.agents.manager import plan_request

from .fixtures import Workspace


class ManagerCapabilityTests(Workspace):
    def test_s01_plans_dependency_order_and_gates_publication(self):
        plan = plan_request(self.db, self.editor, 'Viết bài Facebook về cà phê, làm ảnh và đăng bài.', 1)
        self.assertEqual(plan.status, 'planned')
        self.assertEqual([(step.agent, step.depends_on) for step in plan.steps], [
            ('research', ()), ('content', ('research',)), ('design', ('content',)),
            ('qa', ('content',)),
        ])
        self.assertTrue(plan.blocked_actions)
        self.assertEqual(self.db.execute('SELECT count(*) FROM tasks').fetchone()[0], 0)

    def test_s02_and_project_ambiguity_use_existing_scope(self):
        result = plan_request(self.db, self.owner, 'Nghiên cứu đối thủ và SEO')
        self.assertEqual(result.status, 'needs_clarification')
        self.assertEqual({item[0] for item in result.candidates}, {1, self.other})
        plan = plan_request(self.db, self.editor, 'Nghiên cứu VIMICRO, đối thủ và SEO')
        self.assertEqual([(step.agent, step.depends_on) for step in plan.steps], [
            ('research', ()), ('seo', ('research',)),
        ])
        with self.assertRaises(HTTPException) as failure:
            plan_request(self.db, self.editor, 'SEO', self.other)
        self.assertEqual(failure.exception.status_code, 404)

    def test_single_research_agent_and_clarification_without_deliverable(self):
        plan = plan_request(self.db, self.editor, 'Tìm nguồn cho chủ đề cà phê', 1)
        self.assertEqual([step.agent for step in plan.steps], ['research'])
        self.assertEqual(plan_request(self.db, self.editor, 'Xin chào', 1).status, 'needs_clarification')

    def test_standalone_seo_and_design_do_not_depend_on_unrelated_outputs(self):
        seo = plan_request(self.db, self.editor, 'SEO từ báo cáo GSC đã có', 1)
        self.assertEqual([(step.agent, step.depends_on) for step in seo.steps], [('seo', ())])
        design = plan_request(self.db, self.editor, 'Tạo ảnh thumbnail', 1)
        self.assertEqual([(step.agent, step.depends_on) for step in design.steps], [('design', ())])
        self.assertIn('image_generation_requires_adapter', design.blocked_actions)
