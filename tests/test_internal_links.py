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
            self.assertIn("6 local reference issue(s)", warnings)
            self.assertIn("index.html:2: https://example.com/missing (missing HTML page)", warnings)
            self.assertIn("use /about/", warnings)
            self.assertIn("use /contact?x=1#details", warnings)
            self.assertIn("redirect source", warnings)
            self.assertIn("/contact.html?x=1#details (missing fragment target)", warnings)
            self.assertIn("#missing (missing fragment target)", warnings)
            self.assertNotIn("other.example", warnings)
            self.assertIn("build continues", warnings)

    def test_fragment_targets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sources = [root / name for name in ("index.html", "about/index.html", "guides/install.html")]
            sources[2].parent.mkdir()
            sources[2].write_text('<a href="../about/#team">Relative</a><a href="#absent">Missing</a>', encoding="utf-8")
            html = """
<div id="local"></div>
<a href="#local">Local</a>
<a href="#TOP">Top</a>
<a href="#">Empty</a>
<a href="#:~:text=example">Text</a>
<a href="/about/#team">Cross page</a>
<a href="/about/#caf%C3%A9">Encoded</a>
<a href="//example.com/about/#legacy">Legacy</a>
<a href="https://example.com/about/#team">Absolute</a>
<a href="/about#Team">Wrong case and slash</a>
<a href="/missing/#absent">Missing page</a>
<a href="/old/#absent">Redirect</a>
<a href="https://other.example/#absent">External</a>
<a href="/icon.svg#absent">Asset</a>
"""
            (root / "_redirects").write_text("/old/ /about/ 301\n", encoding="utf-8")
            (root / "icon.svg").write_text("<svg/>", encoding="utf-8")
            output = io.StringIO()
            with patch.object(build, "ROOT", root), redirect_stdout(output):
                build.check_internal_links(sources, {sources[0]: html, sources[1]: '<div id="team"></div><div id="café"></div><a name="legacy"></a>'}, {"url": "https://example.com/"})
            warnings = output.getvalue()
            self.assertIn("5 local reference issue(s)", warnings)
            self.assertIn("/about#Team (missing fragment target)", warnings)
            self.assertIn("use /about/#Team", warnings)
            self.assertIn("guides/install.html:1: #absent (missing fragment target)", warnings)
            self.assertEqual(warnings.count("(missing fragment target)"), 2)


if __name__ == "__main__":
    unittest.main()
