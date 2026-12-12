"""Characterization pin for `read_json_block` and the two callers it replaces.

`getbrolls.brief.load_brief` and `getbrolls.rules.read_rules_block` share the same
extraction of "exactly one ```json block", but with different error texts. This
test pins exception type + message, character by character, for both callers in the
three failure modes (no block, invalid JSON and, only in `rules`, a block that is not
an object) and for the success path, to guarantee that extracting the shared helper
changed no observable behavior.
"""

import unittest
from pathlib import Path

# The skill's personal folder goes to a temporary one: no test touches ~/.getbrolls.
import _isolation  # noqa: F401  (import side effect: sets GB_HOME)
from _paths import ROOT  # noqa: F401  (import side effect: adds scripts/ to sys.path)

from getbrolls import brief as brief_module
from getbrolls import rules as rules_module

BRIEF_MISSING = (
    "BRIEF.md needs exactly one ```json block — delete the extra blocks "
    "or run `init-brief` in a clean folder to start from a template."
)
BRIEF_SYNTAX = (
    "The BRIEF.md json block has a typo (a stray comma or quote). Fix that line and run `brief --validate` again."
)
RULES_MISSING = (
    "RULES.md needs exactly one ```json block — delete the extra "
    "blocks or run `init-rules --force` to generate a clean file."
)
RULES_SYNTAX = (
    "The RULES.md json block has a typo (a stray comma or quote). Run `init-rules --force` to generate a clean file."
)
RULES_NOT_OBJECT = (
    "The RULES.md json block has to be an object in braces. Run `init-rules --force` to generate a clean file."
)


def write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class LoadBriefJsonBlockTests(unittest.TestCase):
    """`getbrolls.brief.load_brief`, isolated from the file existence check."""

    def setUp(self):
        import tempfile

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "BRIEF.md"

    def _load(self):
        # load_brief() reads `brief_path(project)`; GB_BRIEF_FILE points straight
        # at the test's file without depending on the project layout.
        import os

        old = os.environ.get("GB_BRIEF_FILE")
        os.environ["GB_BRIEF_FILE"] = str(self.path)
        try:
            return brief_module.load_brief(str(self.path.parent))
        finally:
            if old is None:
                os.environ.pop("GB_BRIEF_FILE", None)
            else:
                os.environ["GB_BRIEF_FILE"] = old

    def test_no_block_raises_missing_message(self):
        write(self.path, "# Brief\n\nSem bloco nenhum.\n")
        with self.assertRaises(ValueError) as ctx:
            self._load()
        self.assertEqual(BRIEF_MISSING, str(ctx.exception))

    def test_two_blocks_raises_missing_message(self):
        write(
            self.path,
            '# Brief\n\n```json\n{"a": 1}\n```\n\nOutro:\n\n```json\n{"b": 2}\n```\n',
        )
        with self.assertRaises(ValueError) as ctx:
            self._load()
        self.assertEqual(BRIEF_MISSING, str(ctx.exception))

    def test_invalid_json_raises_syntax_message(self):
        write(self.path, '# Brief\n\n```json\n{"a": 1,}\n```\n')
        with self.assertRaises(ValueError) as ctx:
            self._load()
        self.assertEqual(BRIEF_SYNTAX, str(ctx.exception))

    def test_success_returns_the_decoded_value(self):
        write(self.path, '# Brief\n\n```json\n{"a": 1, "b": [1, 2]}\n```\n')
        self.assertEqual({"a": 1, "b": [1, 2]}, self._load())


class ReadRulesBlockTests(unittest.TestCase):
    """`getbrolls.rules.read_rules_block` takes the path directly, with no extra steps."""

    def setUp(self):
        import tempfile

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "RULES.md"

    def test_no_block_raises_missing_message(self):
        write(self.path, "# Regras\n\nSem bloco nenhum.\n")
        with self.assertRaises(ValueError) as ctx:
            rules_module.read_rules_block(self.path)
        self.assertEqual(RULES_MISSING, str(ctx.exception))

    def test_two_blocks_raises_missing_message(self):
        write(
            self.path,
            '# Regras\n\n```json\n{"a": 1}\n```\n\nOutro:\n\n```json\n{"b": 2}\n```\n',
        )
        with self.assertRaises(ValueError) as ctx:
            rules_module.read_rules_block(self.path)
        self.assertEqual(RULES_MISSING, str(ctx.exception))

    def test_invalid_json_raises_syntax_message(self):
        write(self.path, '# Regras\n\n```json\n{"a": 1,}\n```\n')
        with self.assertRaises(ValueError) as ctx:
            rules_module.read_rules_block(self.path)
        self.assertEqual(RULES_SYNTAX, str(ctx.exception))

    def test_non_object_raises_not_object_message(self):
        write(self.path, "# Regras\n\n```json\n[1, 2, 3]\n```\n")
        with self.assertRaises(ValueError) as ctx:
            rules_module.read_rules_block(self.path)
        self.assertEqual(RULES_NOT_OBJECT, str(ctx.exception))

    def test_success_returns_the_decoded_object(self):
        write(self.path, '# Regras\n\n```json\n{"a": 1, "b": [1, 2]}\n```\n')
        self.assertEqual({"a": 1, "b": [1, 2]}, rules_module.read_rules_block(self.path))


if __name__ == "__main__":
    unittest.main()
