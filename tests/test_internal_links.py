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
                build.check_internal_links(sources, {sources[0]: html, sources[1]: "", sources[2]: ""}, {"url": "https://example.com/"}, build.Redirects(), [])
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
                build.check_internal_links(sources, {sources[0]: html, sources[1]: '<div id="team"></div><div id="café"></div><a name="legacy"></a>'}, {"url": "https://example.com/"}, build.Redirects(), [])
            warnings = output.getvalue()
            self.assertIn("5 local reference issue(s)", warnings)
            self.assertIn("/about#Team (missing fragment target)", warnings)
            self.assertIn("use /about/#Team", warnings)
            self.assertIn("guides/install.html:1: #absent (missing fragment target)", warnings)
            self.assertEqual(warnings.count("(missing fragment target)"), 2)

    def test_duplicate_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sources = [root / "index.html", root / "about.html"]
            sources[1].write_text('<div id="overview"></div>\n<div id="standalone"></div>\n<div id="standalone"></div>', encoding="utf-8")
            html = """<header id="overview"></header>
<main id="overview"></main>
<div id="Overview"></div>
<div id="overview"></div>
<a name="overview"></a>
<a name="overview"></a>
<div class="shared"></div>
<div class="shared"></div>
<a href="#overview">Valid fragment</a>
"""
            output = io.StringIO()
            with patch.object(build, "ROOT", root), redirect_stdout(output):
                build.check_internal_links(sources, {sources[0]: html}, {"url": "https://example.com/"}, build.Redirects(), [])
            warnings = output.getvalue()
            self.assertIn("3 local reference issue(s)", warnings)
            self.assertIn('index.html:2: duplicate HTML ID "overview" (first defined on line 1)', warnings)
            self.assertIn('index.html:4: duplicate HTML ID "overview" (first defined on line 1)', warnings)
            self.assertIn('about.html:3: duplicate HTML ID "standalone" (first defined on line 2)', warnings)
            self.assertNotIn("missing fragment target", warnings)
            self.assertIn("build continues", warnings)

    def test_missing_image_alt_attributes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sources = [root / "index.html", root / "about.html"]
            sources[1].write_text('<img src="https://example.org/photo.jpg" loading="lazy">', encoding="utf-8")
            html = """<header><img src="https://example.org/logo.svg"></header>
<img src="https://example.org/decorative.jpg" alt="">
<img src="https://example.org/team.jpg" alt="Our team">
<img srcset="https://example.org/photo.jpg 1x">
<svg></svg>
<div style="background-image: url(photo.jpg)"></div>
<script>const image = '<img src="photo.jpg">';</script>
"""
            output = io.StringIO()
            with patch.object(build, "ROOT", root), redirect_stdout(output):
                build.check_internal_links(sources, {sources[0]: html}, {"url": "https://example.com/"}, build.Redirects(), [])
            warnings = output.getvalue()
            self.assertIn("3 local reference issue(s)", warnings)
            self.assertIn("index.html:1: https://example.org/logo.svg (missing image alt attribute)", warnings)
            self.assertIn("index.html:4: https://example.org/photo.jpg 1x (missing image alt attribute)", warnings)
            self.assertIn("about.html:1: https://example.org/photo.jpg (missing image alt attribute)", warnings)
            self.assertIn("build continues", warnings)

    def test_sitemap_references_and_empty_attributes(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(build, "ROOT", Path(directory)):
            page = build.ROOT / "index.html"
            html = '<link rel href="/unused"><img src alt><a href="/abcdef123456.xml">Map</a>'
            site = {"url": "https://example.com", "sitemap_filename": "abcdef123456.xml"}
            for enabled in (True, False):
                if not enabled:
                    site["url"] = ""
                output = io.StringIO()
                with redirect_stdout(output):
                    build.check_internal_links([page], {page: html}, site, build.Redirects(), [])
                self.assertEqual(output.getvalue().count("missing local asset"), int(not enabled))

    def test_asset_urls_posters_and_root_css(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(build, "ROOT", Path(directory)):
            root = build.ROOT
            (root / "assets").mkdir()
            (root / "cover.webp").touch()
            (root / "assets/cover.avif").touch()
            (root / "style.css").write_text(
                "a { background: url(cover.webp) }\n"
                "b { background: url(missing.avif) }\n"
                "c { background: url(https://example.com/assets/css-missing.png) }\n"
                "d { background: url(https://other.example/assets/external.png) }", encoding="utf-8"
            )
            (root / "_private.css").write_text("a { background: url(private.webp) }", encoding="utf-8")
            (root / "assets/style.css").write_text(
                "a { background: url(//example.com/assets/nested-missing.png) }", encoding="utf-8"
            )
            (root / "_redirects").write_text("/assets/old.png /cover.webp 301\n", encoding="utf-8")
            page = root / "index.html"
            html = """<img src="https://EXAMPLE.com/cover.webp" alt="">
<img src="//example.com/assets/cover.avif" alt="">
<img src="https://example.com/assets/missing.png" alt="">
<img srcset="//example.com/assets/missing-2x.png 2x" alt="">
<script src="https://example.com/assets/missing.js"></script>
<link rel="stylesheet" href="https://example.com/style.css">
<video poster="/assets/missing-poster.jpg"></video>
<video poster="https://example.com/assets/old.png"></video>
<video poster="https://other.example/assets/external-poster.jpg"></video>
<img src="data:image/gif;base64,abc" alt="">
"""
            output = io.StringIO()
            with redirect_stdout(output):
                build.check_internal_links([page], {page: html}, {"url": "https://example.com/"}, build.Redirects(), [])
            warnings = output.getvalue()
            self.assertEqual(warnings.count("missing local asset"), 7)
            for name in ("missing.png", "missing-2x.png", "missing.js", "missing-poster.jpg",
                         "missing.avif", "css-missing.png", "nested-missing.png"):
                self.assertIn(name + " (missing local asset)", warnings)
            self.assertIn("old.png (redirect source", warnings)
            for name in ("private.webp", "external.png", "external-poster.jpg", "cover.webp", "cover.avif"):
                self.assertNotIn(name, warnings)
            output = io.StringIO()
            with redirect_stdout(output):
                build.check_internal_links([page], {page: html}, {"url": ""}, build.Redirects(), [])
            self.assertNotIn("https://example.com", output.getvalue())
            self.assertNotIn("//example.com", output.getvalue())
            self.assertEqual(output.getvalue().count("missing local asset"), 2)

    def test_redirect_order_and_inline_comments(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(build, "ROOT", Path(directory)):
            (build.ROOT / "_redirects").write_text(
                "/old/item /file 200\n/old/* /new/:splat 301\n"
                "/legacy /file#details # moved\n/ignored /file 301 Country=us\n"
                "/legacy /other 302\n", encoding="utf-8"
            )
            output = io.StringIO()
            with redirect_stdout(output):
                redirects = build.Redirects()
            self.assertEqual(redirects.match("/old/item").status, "200")
            self.assertEqual(redirects.match("/old/other").status, "301")
            self.assertEqual(redirects.match("/legacy").status, "302")
            self.assertIsNone(redirects.match("/ignored"))
            self.assertIn("_redirects:5: duplicate redirect source", output.getvalue())

    def test_fixed_destinations_and_html_assets(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(build, "ROOT", Path(directory)):
            root = build.ROOT
            (root / "assets/sub").mkdir(parents=True)
            (root / "assets/help.html").touch()
            (root / "assets/sub/index.html").touch()
            (root / "assets/old.css").write_text("a { background: url(/retired.png) }", encoding="utf-8")
            (root / "_redirects").write_text(
                "/a /assets/help 301\n/b /assets/sub/ 302\n/file /file/ 301\n"
                "/one /two 301\n/two /one 302\n/first /second 301\n/second /assets/help 301\n"
                "/missing /absent 301\n/retired.png /assets/help 302\n", encoding="utf-8"
            )
            page = root / "file.html"
            html = '<a href="/assets/help">Help</a><a href="/assets/sub/">More</a>'
            assets = build.asset_html_sources()
            redirects = build.Redirects()
            output = io.StringIO()
            with redirect_stdout(output):
                build.check_internal_links([page], {page: html}, {"url": ""}, redirects, assets)
                build.check_redirects(root, [page] + assets, redirects)
            warnings = output.getvalue()
            self.assertNotIn("missing local asset", warnings)
            self.assertIn("old.css:1: /retired.png (redirect source", warnings)
            self.assertIn("_redirects:3: automatic HTML redirect loop", warnings)
            self.assertEqual(warnings.count("two-rule redirect loop"), 1)
            self.assertIn("_redirects:6: redirect chain", warnings)
            self.assertEqual(warnings.count("missing local destination"), 1)
            self.assertIn("_redirects:8: missing local destination", warnings)


if __name__ == "__main__":
    unittest.main()
