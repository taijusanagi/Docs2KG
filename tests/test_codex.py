# Copyright 2026 DeepMind Technologies Limited.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Codex backend tests: simulated subprocesses only, no live model calls."""

import ast
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock
from types import SimpleNamespace

from Docs2KG.agents import codex_client as codex_model
from Docs2KG.agents.codex import CodexAgent

_SERVER = r"""
import json, os, sys, time

def send(value):
  print(json.dumps(value), flush=True)

for line in sys.stdin:
  request = json.loads(line)
  with open(os.environ['FAKE_LOG'], 'a') as log:
    log.write(json.dumps(request) + '\n')
  method = request['method']
  if method == 'initialized':
    continue
  mode = os.environ.get('FAKE_MODE', 'ok')
  result = {}
  if method == 'initialize':
    assert 'OPENAI_API_KEY' not in os.environ
    assert 'CODEX_API_KEY' not in os.environ
    assert 'OPENAI_BASE_URL' not in os.environ
    if mode == 'timeout':
      time.sleep(30)
    if mode == 'exit':
      sys.exit(1)
    if mode == 'invalid':
      print('not json', flush=True)
      continue
  if method == 'account/read':
    result = {'account': {'type': 'chatgpt'}}
    if mode == 'apikey':
      result = {'account': {'type': 'apiKey'}}
    if mode == 'logged_out':
      result = {'account': None}
  if method == 'thread/start':
    assert request['params']['ephemeral']
    assert request['params']['modelProvider'] == 'openai'
    assert request['params']['sandbox'] == 'read-only'
    assert request['params']['approvalPolicy'] == 'never'
    result = {'thread': {'id': 'thread1'}}
    if mode == 'rpc_error':
      send({'id': request['id'], 'error': {'message': 'model unavailable'}})
      continue
  if method == 'account/rateLimits/read':
    result = {'rateLimits': {'primary': {'usedPercent': 10}}}
    if mode == 'exhausted':
      result['rateLimits']['primary']['usedPercent'] = 100
    if mode == 'unknown_limits':
      result = {}
    if mode == 'null_windows':
      result = {'rateLimits': {'primary': None, 'secondary': None}}
  if method != 'turn/start' or mode != 'early_events':
    send({'id': request['id'], 'result': result})
  if method == 'turn/start':
    if mode == 'interactive':
      send({'id': 99, 'method': 'item/commandExecution/requestApproval',
            'params': {}})
      continue
    if mode == 'auth_changed':
      send({'method': 'account/updated', 'params': {'authMode': 'apikey'}})
      continue
    if mode == 'quota':
      send({'method': 'turn/completed', 'params': {'threadId': 'thread1',
        'turn': {'status': 'failed', 'error': {'message': 'Usage limit reached'}}}})
      continue
    if mode != 'empty':
      send({'method': 'item/completed', 'params': {'threadId': 'thread1',
        'item': {'id': 'comment', 'type': 'agentMessage',
                 'phase': 'commentary', 'text': 'Thinking...'}}})
      send({'method': 'item/completed', 'params': {'threadId': 'thread1',
        'item': {'id': 'answer', 'type': 'agentMessage',
                 'phase': 'final_answer', 'text': 'Hello Ω!STOP ignored'}}})
    send({'method': 'turn/completed', 'params': {'threadId': 'thread1',
      'turn': {'status': 'completed'}}})
    if mode == 'early_events':
      send({'id': request['id'], 'result': result})
"""


class CodexClientTest(unittest.TestCase):

    def setUp(self):
            super().setUp()
            directory = tempfile.TemporaryDirectory()
            self.addCleanup(directory.cleanup)
            self.log = Path(directory.name) / 'requests.jsonl'
            server = Path(directory.name) / 'codex'
            server.write_text(f'#!{sys.executable}\n' + _SERVER)
            server.chmod(0o700)
            environment = mock.patch.dict(
                    os.environ,
                    {
                            'FAKE_LOG': str(self.log),
                            'FAKE_MODE': 'ok',
                            'OPENAI_API_KEY': 'must-not-be-used',
                            'CODEX_API_KEY': 'must-not-be-used',
                            'OPENAI_BASE_URL': 'https://must-not-be-used.invalid',
                    },
            )
            environment.start()
            self.addCleanup(environment.stop)
            self.model = codex_model.CodexClient(
                    model_name='subscription-model', codex_path=str(server)
            )

    def requests(self):
            return [json.loads(line) for line in self.log.read_text().splitlines()]

    def test_no_history_shared_between_calls(self):
            self.model.complete('First')
            self.model.complete('Second')
            inputs = [
                    r['params']['input'][0]['text']
                    for r in self.requests()
                    if r['method'] == 'turn/start'
            ]
            self.assertIn('First', inputs[0])
            self.assertNotIn('First', inputs[1])

    def test_refuses_api_key_or_missing_login_before_starting_thread(self):
            for mode in ('apikey', 'logged_out'):
                with self.subTest(mode=mode):
                    os.environ['FAKE_MODE'] = mode
                    with self.assertRaisesRegex(codex_model.CodexError, 'codex login'):
                        self.model.complete('Never send this')
            self.assertFalse(
                    any(r['method'] == 'thread/start' for r in self.requests())
            )

    def test_missing_cli_has_setup_instructions(self):
            with self.assertRaisesRegex(ValueError, 'Codex CLI not found'):
                codex_model.CodexClient('model', codex_path='/missing/codex')

    def test_exhausted_or_unknown_quota_stops_before_starting_thread(self):
            for mode in ('exhausted', 'unknown_limits', 'null_windows'):
                with self.subTest(mode=mode):
                    os.environ['FAKE_MODE'] = mode
                    with self.assertRaises(codex_model.CodexError):
                        self.model.complete('Never send this')
            self.assertFalse(
                    any(r['method'] == 'thread/start' for r in self.requests())
            )

    def test_timeout_terminates_process(self):
            os.environ['FAKE_MODE'] = 'timeout'
            start = time.monotonic()
            with self.assertRaises(TimeoutError):
                self.model.complete('Test', timeout=0.2)
            self.assertLess(time.monotonic() - start, 5)

    def test_invalid_timeout(self):
            for timeout in (0, -1, float('inf'), float('nan')):
                with self.subTest(timeout=timeout), self.assertRaises(ValueError):
                    self.model.complete('Test', timeout=timeout)

    def test_server_failures_are_reported(self):
            for mode, message in (
                    ('exit', 'exited unexpectedly'),
                    ('invalid', 'Invalid JSON'),
                    ('rpc_error', 'model unavailable'),
                    ('empty', 'without a text'),
                    ('interactive', 'unsupported interactive'),
                    ('auth_changed', 'no longer using ChatGPT'),
            ):
                with self.subTest(mode=mode):
                    os.environ['FAKE_MODE'] = mode
                    with self.assertRaisesRegex(codex_model.CodexError, message):
                        self.model.complete('Test')

    def test_notifications_before_turn_start_response_are_preserved(self):
            os.environ['FAKE_MODE'] = 'early_events'
            self.assertEqual(self.model.complete('Test'), 'Hello Ω!STOP ignored')

    def test_final_answer_matches_agent_response_contract(self):
        agent = object.__new__(CodexAgent)
        agent.name = 'subscription-model'
        agent.timeout = 5
        agent.client = self.model
        result = agent.process('Extract entities')
        self.assertEqual(result['response'], 'Hello Ω!STOP ignored')
        self.assertEqual(result['status'], 'processed')
        self.assertEqual(result['input'], 'Extract entities')
        self.assertIsNone(result['usage'])

    def test_failed_turn_does_not_retry(self):
        os.environ['FAKE_MODE'] = 'quota'
        with self.assertRaisesRegex(codex_model.CodexError, 'Usage limit reached'):
            self.model.complete('Test')
        self.assertEqual(sum(r['method'] == 'turn/start' for r in self.requests()), 1)

    def test_agent_uses_configured_settings(self):
        config = SimpleNamespace(codex=SimpleNamespace(codex_path='/custom/codex', timeout=42))
        module = SimpleNamespace(PROJECT_CONFIG=config)
        with mock.patch.dict(sys.modules, {'Docs2KG.utils.config': module}):
            with mock.patch('Docs2KG.agents.codex.CodexClient') as client:
                agent = CodexAgent('model')
                client.assert_called_once_with('model', '/custom/codex')
                agent.process('Extract')
                client.return_value.complete.assert_called_once_with('Extract', 42)


    def test_manager_dispatches_codex_without_other_backends(self):
        from Docs2KG.agents.manager import AgentManager
        config = SimpleNamespace(codex=SimpleNamespace(codex_path='/custom/codex', timeout=42))
        with mock.patch.dict(sys.modules, {'Docs2KG.utils.config': SimpleNamespace(PROJECT_CONFIG=config)}):
            with mock.patch('Docs2KG.agents.codex.CodexClient') as client:
                client.return_value.complete.return_value = '[{"text": "Wellington"}]'
                manager = AgentManager('model', 'CODEX')
                result = manager.process_input('Extract', reset_session=True)
                self.assertEqual(result['response'], '[{"text": "Wellington"}]')
                client.return_value.complete.assert_called_once_with('Extract', 42)


class PipelineBackendTest(unittest.TestCase):
    def test_selected_backend_reaches_both_extraction_stages(self):
        # Isolate orchestration from heavyweight parsers and live inference.
        source = Path(__file__).parents[1] / 'Docs2KG' / 'cli.py'
        tree = ast.parse(source.read_text())
        function = next(node for node in tree.body
                        if isinstance(node, ast.FunctionDef)
                        and node.name == 'process_single_file')
        namespace = {name: mock.MagicMock() for name in (
            'DocumentProcessor', 'PROJECT_CONFIG', 'LayoutKGConstruction',
            'NERSpacyMatcher', 'NERLLMPromptExtractor', 'logger', 'click')}
        namespace['DocumentProcessor'].get_processor.return_value.__name__ = 'FakeProcessor'
        namespace['Path'] = Path
        namespace['PROJECT_CONFIG'].data.output_dir = Path('/fake/output')
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(source), 'exec'), namespace)
        with mock.patch.object(Path, 'exists', return_value=True), mock.patch.object(Path, 'read_text', return_value='document'):
            namespace['process_single_file'](Path('/fake/input.pdf'), 'project', 'chosen-model', 'codex')
        namespace['NERSpacyMatcher'].assert_called_once_with(
            'project', agent_name='chosen-model', agent_type='codex')
        namespace['NERLLMPromptExtractor'].assert_called_once_with(
            project_id='project', agent_name='chosen-model', agent_type='codex')


    def test_skip_docling_reuses_markdown_and_rejects_missing_file(self):
        import click
        source = Path(__file__).parents[1] / 'Docs2KG' / 'cli.py'
        tree = ast.parse(source.read_text())
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                        and n.name == 'process_single_file')
        namespace = {name: mock.MagicMock() for name in (
            'DocumentProcessor', 'PROJECT_CONFIG', 'LayoutKGConstruction',
            'NERSpacyMatcher', 'NERLLMPromptExtractor', 'logger')}
        processor = namespace['DocumentProcessor'].get_processor.return_value
        processor.__name__ = 'PDFDocling'
        namespace.update(Path=Path, click=click)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            namespace['PROJECT_CONFIG'].data.output_dir = output
            exec(compile(ast.Module(body=[function], type_ignores=[]), str(source), 'exec'), namespace)
            process = namespace['process_single_file']
            with self.assertRaisesRegex(click.ClickException, 'missing or empty'):
                process(Path('report.pdf'), 'project', 'model', 'codex', skip_docling=True)
            namespace['LayoutKGConstruction'].assert_not_called()
            markdown = output / 'report/PDFDocling/report.md'
            markdown.parent.mkdir(parents=True)
            markdown.write_text('')
            with self.assertRaises(click.ClickException):
                process(Path('report.pdf'), 'project', 'model', 'codex', skip_docling=True)
            markdown.write_text('Existing converted document')
            layout = output / 'projects/project/layout/report.json'
            layout.parent.mkdir(parents=True)
            layout.write_text('{}')
            process(Path('report.pdf'), 'project', 'model', 'codex', skip_docling=True)
            processor.assert_not_called()
            namespace['LayoutKGConstruction'].return_value.construct.assert_called_once_with(
                [{'content': 'Existing converted document', 'filename': 'report'}])
            namespace['NERLLMPromptExtractor'].return_value.construct_kg.assert_called_once_with([layout])


if __name__ == '__main__':
    unittest.main()
