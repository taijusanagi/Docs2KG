"""Exercise actual extractor code without model requests or heavyweight imports."""
import ast
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from typing import Any, Dict, List
from unittest.mock import MagicMock


class CheckpointTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.path = self.root / 'layout/report.json'
        self.path.parent.mkdir()
        source = Path(__file__).parents[1] / 'Docs2KG/kg_construction/semantic_kg/ner/ner_prompt_based.py'
        tree = ast.parse(source.read_text())
        nodes = [n for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef))]

        class Base:
            def load_layout_kg(self, path):
                return json.loads(path.read_text())

            def unique_entities(self, entities):
                return entities

        namespace = dict(json=json, hashlib=hashlib, os=os, tempfile=tempfile,
                         Path=Path, Any=Any, Dict=Dict, List=List, logger=MagicMock(),
                         SemanticKGConstructionBase=Base)
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), 'exec'), namespace)
        self.Extractor = namespace['NERLLMPromptExtractor']
        self.Interrupted = namespace['ExtractionInterrupted']

    def extractor(self, results, model='model', types=None):
        value = object.__new__(self.Extractor)
        value.project_folder = self.root
        value.entity_type_list = types or ['Company']
        value._checkpoint_model = {'name': model, 'type': 'codex'}
        value._checkpoint_dir = None
        value._checkpoint_block = 0
        value.llm_ner_extract_agent = MagicMock()
        value.llm_ner_extract_agent.process_input.side_effect = results
        return value

    def layout(self, text='Alpha. Beta.'):
        self.path.write_text(json.dumps({'data': [
            {'id': 'new-layout-id', 'text': text, 'entities': [], 'relations': []}
        ]}))

    def test_resume_after_credit_failure_and_recreated_layout(self):
        self.layout()
        first = self.extractor([
            {'response': '[{"text":"alpha","label":"Company","confidence":0.9}]'},
            RuntimeError('subscription allowance exhausted'),
        ])
        with self.assertRaises(self.Interrupted):
            first.construct_kg([self.path])
        self.assertEqual(first._progress, {'total': 2, 'saved': 0, 'new': 1})
        self.assertEqual(len(list((self.root/'checkpoints').rglob('*.json'))), 1)
        # The CLI regenerates layout IDs; checkpoint identity must survive that.
        self.layout()
        resumed = self.extractor([
            {'response': '[{"text":"beta","label":"Company","confidence":0.9}]'}
        ])
        resumed.construct_kg([self.path])
        self.assertEqual(resumed._progress, {'total': 2, 'saved': 1, 'new': 1})
        self.assertEqual(resumed.llm_ner_extract_agent.process_input.call_count, 1)
        entities = json.loads(self.path.read_text())['data'][0]['entities']
        self.assertEqual([e['text'] for e in entities], ['alpha', 'beta'])
        # A completely finished rerun, including empty results, costs no requests.
        self.layout()
        done = self.extractor([])
        done.construct_kg([self.path])
        done.llm_ner_extract_agent.process_input.assert_not_called()
        self.assertEqual(done._progress, {'total': 2, 'saved': 2, 'new': 0})

    def test_empty_result_is_checkpointed(self):
        self.layout('123')
        self.extractor([{'response': '[]'}]).construct_kg([self.path])
        self.layout('123')
        resumed = self.extractor([])
        resumed.construct_kg([self.path])
        resumed.llm_ner_extract_agent.process_input.assert_not_called()

    def test_changed_document_model_or_types_invalidate_checkpoint(self):
        for change in ('document', 'model', 'types'):
            with self.subTest(change=change):
                self.layout('Original ' + change)
                self.extractor([{'response': '[]'}]).construct_kg([self.path])
                self.layout('Changed' if change == 'document' else 'Original ' + change)
                modified = self.extractor(
                    [{'response': '[]'}], model='different' if change == 'model' else 'model',
                    types=['Person'] if change == 'types' else None,
                )
                modified.construct_kg([self.path])
                self.assertEqual(modified.llm_ner_extract_agent.process_input.call_count, 1)

    def test_ctrl_c_preserves_completed_chunk(self):
        self.layout()
        interrupted = self.extractor([{'response': '[]'}, KeyboardInterrupt()])
        with self.assertRaises(KeyboardInterrupt):
            interrupted.construct_kg([self.path])
        self.assertEqual(len(list((self.root/'checkpoints').rglob('*.json'))), 1)
        resumed = self.extractor([{'response': '[]'}])
        resumed.construct_kg([self.path])
        self.assertEqual(resumed.llm_ner_extract_agent.process_input.call_count, 1)


if __name__ == '__main__':
    unittest.main()
