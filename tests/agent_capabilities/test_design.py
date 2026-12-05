from dataclasses import replace
from hashlib import sha256

from fastapi import HTTPException

from aibotmanh.agents.design import ImageAsset, prepare_design, validate_output

from .fixtures import Workspace


class DesignCapabilityTests(Workspace):
    def test_normalizes_brief_but_never_returns_artificial_asset(self):
        result = prepare_design(self.db, self.editor, 1, 'Scene TEST FIXTURE', layout='Portrait', image_format=' JPG ')
        self.assertEqual((result.status, result.reason, result.assets), ('unavailable', 'image_adapter_unavailable', ()))
        self.assertEqual((result.brief.width, result.brief.height, result.brief.media_type), (1024, 1536, 'image/jpeg'))
        with self.assertRaises(ValueError):
            prepare_design(self.db, self.editor, 1, 'Scene TEST FIXTURE', image_format='svg')

    def test_validates_output_metadata_scope_format_dimensions_and_hash(self):
        brief = prepare_design(self.db, self.editor, 1, 'Scene TEST FIXTURE').brief
        asset = ImageAsset(1, 'metadata-fixture', sha256(b'TEST FIXTURE METADATA ONLY').hexdigest(), 1024, 1024, 'image/png')
        self.assertEqual(validate_output(self.editor, brief, asset), asset)
        self.assertEqual(validate_output(self.editor, brief, replace(asset, asset_id=' metadata-fixture ')), asset)
        for changes in ({'project_id': self.other}, {'asset_id': 'https://example.org/asset'}, {'width': 1024.0},
                        {'media_type': 'image/jpeg'}, {'content_sha256': 'missing'}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate_output(self.editor, brief, replace(asset, **changes))
        with self.assertRaises(HTTPException):
            prepare_design(self.db, self.reader, 1, 'Scene TEST FIXTURE')
