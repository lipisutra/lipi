"""Isolation of checker calls that share the test runner's process."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests import support
from lipi import i18n
from lipi.checker import runner


class DirectCheckTests(unittest.TestCase):
    def test_exception_restores_caller_state(self):
        def fail(*args):
            self.assertEqual(Path.cwd(), root)
            self.assertNotIn("CI", os.environ)
            self.assertEqual(i18n.output_language(), "en")
            self.assertIs(sys.stdout, sys.stderr)
            raise RuntimeError("interrupted check")

        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, CI="1"):
            root = Path(tmp).resolve()
            cwd, argv, stdout, stderr = Path.cwd(), sys.argv, sys.stdout, sys.stderr
            with i18n.use_language("ru"), patch.object(runner, "load_config", fail):
                with self.assertRaisesRegex(RuntimeError, "interrupted check"):
                    support.check_direct(root, "--format", "json")
                self.assertEqual(i18n.output_language(), "ru")
            self.assertEqual(os.environ["CI"], "1")
            self.assertEqual(Path.cwd(), cwd)
            self.assertIs(sys.argv, argv)
            self.assertIs(sys.stdout, stdout)
            self.assertIs(sys.stderr, stderr)
