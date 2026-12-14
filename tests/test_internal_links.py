"""Regression tests for advisory internal link checks."""

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import build


class InternalLinkTests(unittest.TestCase):
    def test_link_warnings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sources = [root / name for name in ("index.html", "about/index.html", "contact.html")]
            html = """
<a href="https://example.com/missing">Missing</a>
<a href="/about">Wrong slash</a>
<a href="/contact.html?x=1#details">Extension</a>
<a href="/old/">Redirect</a>
<a href="/about/">Correct</a>
<a href="https://other.example/missing">External</a>
<a href="#missing">Fragment</a>
"""
            (root / "_redirects").write_text("/old/ /about/ 301\n", encoding="utf-8")
            output = io.StringIO()
            with patch.object(build, "ROOT", root), redirect_stdout(output):
                build.check_internal_links(sources, {sources[0]: html, sources[1]: "", sources[2]: ""}, {"url": "https://example.com/"})
            warnings = output.getvalue()
            self.assertIn("4 local reference issue(s)", warnings)
            self.assertIn("index.html:2: https://example.com/missing (missing HTML page)", warnings)
            self.assertIn("use /about/", warnings)
            self.assertIn("use /contact?x=1#details", warnings)
            self.assertIn("redirect source", warnings)
            self.assertNotIn("other.example", warnings)
            self.assertIn("build continues", warnings)


if __name__ == "__main__":
    unittest.main()
