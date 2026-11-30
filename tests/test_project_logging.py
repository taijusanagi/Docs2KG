import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from loguru import logger
from Docs2KG.utils.project_logging import project_logging


class ProjectLogTest(unittest.TestCase):
    def test_append_and_capture_failure_without_leaking_sink(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = SimpleNamespace(data=SimpleNamespace(output_dir=root))

            @project_logging
            def command(project_id, fail=False):
                logger.info('LLM progress: 1/10 chunks completed')
                if fail:
                    raise RuntimeError('test failure')
                return 123

            with patch.dict(sys.modules, {'Docs2KG.utils.config': SimpleNamespace(PROJECT_CONFIG=config)}):
                self.assertEqual(command('sample'), 123)
                with self.assertRaisesRegex(RuntimeError, 'test failure'):
                    command('sample', fail=True)
                path = root / 'projects/sample/run.log'
                text = path.read_text()
                self.assertEqual(text.count('Starting command'), 2)
                self.assertIn('LLM progress: 1/10', text)
                self.assertIn('test failure', text)
                logger.info('Outside command')
                self.assertEqual(path.read_text(), text)


if __name__ == '__main__':
    unittest.main()
