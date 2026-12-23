"""Tests for the optional XML sitemap output filename."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

import build


class SitemapFilenameTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

        root_patch = patch.object(build, "ROOT", self.root)
        output_patch = patch.object(build, "OUTPUT", self.root / "public")
        root_patch.start()
        output_patch.start()
        self.addCleanup(output_patch.stop)
        self.addCleanup(root_patch.stop)

    def write_site(self, **overrides):
        site = {
            "name": "Example",
            "url": "https://example.com/",
            "description": "Example site",
        }
        site.update(overrides)
        (self.root / "site.json").write_text(json.dumps(site), encoding="utf-8")
        return build.load_site()

    def test_default_filename_when_omitted(self):
        site = self.write_site()
        self.assertEqual(site["sitemap_filename"], "sitemap.xml")

    def test_explicit_default_filename(self):
        site = self.write_site(sitemap_filename="sitemap.xml")
        self.assertEqual(site["sitemap_filename"], "sitemap.xml")

    def test_custom_filename_is_used_for_output(self):
        filename = "a7k2m9q4v6r8.xml"
        self.write_site(sitemap_filename=filename)
        with redirect_stdout(io.StringIO()):
            build.main()
        self.assertTrue((build.OUTPUT / filename).is_file())
        self.assertFalse((build.OUTPUT / "sitemap.xml").exists())

    def test_invalid_filenames_are_rejected(self):
        invalid = (
            "", "abc.xml", "abcdefghijklmnop.xml", "A7k2m9q4v6r8.xml",
            "a7k2m9q4v6r8.XML", "../a7k2m9q4v6r8.xml",
            "nested/a7k2m9q4v6r8.xml", "a7k2m9q4v6r8-x.xml",
            None, 12,
        )
        for filename in invalid:
            with self.subTest(filename=filename):
                with self.assertRaises(ValueError):
                    self.write_site(sitemap_filename=filename)

    def test_root_static_file_collision_is_rejected(self):
        filename = "a7k2m9q4v6r8.xml"
        (self.root / filename).write_text("<existing/>", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "conflicts with root file"):
            self.write_site(sitemap_filename=filename)

    def test_custom_filename_rejects_root_default_sitemap(self):
        (self.root / "sitemap.xml").write_text("<existing/>", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "conflicts with root sitemap.xml"):
            self.write_site(sitemap_filename="a7k2m9q4v6r8.xml")

    def test_filename_is_validated_without_production_url(self):
        with self.assertRaises(ValueError):
            self.write_site(url="", sitemap_filename="../a7k2m9q4v6r8.xml")

    def build_entries(self, rules):
        (self.root / "_redirects").write_text(rules, encoding="utf-8")
        with redirect_stdout(io.StringIO()):
            build.main()
        self.assertEqual((build.OUTPUT / "_redirects").read_text(encoding="utf-8"), rules)
        tree = ElementTree.parse(build.OUTPUT / "sitemap.xml")
        return {entry.findtext("{*}loc"): entry.findtext("{*}lastmod") for entry in tree.getroot()}

    def test_fragment_canonical_and_sitemap_agree(self):
        self.write_site()
        templates = self.root / "templates"
        templates.mkdir()
        for name, text in {
            "base": '<html lang="{{ lang }}">{{ head }}{{ header }}{{ content }}{{ footer }}</html>',
            "head": "<head><title>{{ title }}</title>{{ metadata }}</head>",
            "header": "", "footer": "",
        }.items():
            (templates / (name + ".html")).write_text(text, encoding="utf-8")
        page = "guide(1)!+more.html"
        (self.root / page).write_text("---\ntitle: Guide\nlang: en\n---\n<p>Guide</p>\n", encoding="utf-8")
        url = "https://example.com/guide(1)!%2Bmore"
        self.assertIn(url, self.build_entries(""))
        html = (build.OUTPUT / page).read_text(encoding="utf-8")
        self.assertIn(f'rel="canonical" href="{url}"', html)
        self.assertNotIn(url, self.build_entries("/guide(1)!%2Bmore / 301"))

    def test_none_robots_directive_excludes_pages(self):
        self.write_site()
        for filename, tag in (
            ("hidden.html", '<meta name="robots" content=" NONE ">'),
            ("google-hidden.html", '<meta name="googlebot" content="nofollow, none">'),
            ("visible.html", '<meta name="robots" content="nofollow">'),
        ):
            (self.root / filename).write_text(f"<head>{tag}</head>", encoding="utf-8")
        self.assertEqual(set(self.build_entries("")), {"https://example.com/visible"})
        self.assertNotIn("https://example.com/visible", self.build_entries("/visible /hidden 200"))

    def test_modern_root_image_formats_are_published(self):
        self.write_site(url="")
        for name in ("cover.webp", "cover.avif", "_private.webp", ".private.avif"):
            (self.root / name).touch()
        with redirect_stdout(io.StringIO()):
            build.main()
        self.assertTrue((build.OUTPUT / "cover.webp").is_file())
        self.assertTrue((build.OUTPUT / "cover.avif").is_file())
        self.assertFalse((build.OUTPUT / "_private.webp").exists())
        self.assertFalse((build.OUTPUT / ".private.avif").exists())

    def test_rejected_wildcard_preserves_sitemap(self):
        self.write_site()
        (self.root / "index.html").write_text("<html>Home</html>", encoding="utf-8")
        for suffix in ("", "?", "#", "?#"):
            with self.subTest(suffix=suffix):
                entries = self.build_entries("/* /index.html" + suffix)
                self.assertIn("https://example.com/", entries)

    def test_fixed_proxy_uses_served_page_metadata(self):
        self.write_site()
        (self.root / "legacy.html").write_text("<html>Original</html>", encoding="utf-8")
        target = self.root / "target.html"
        url = "https://example.com/legacy"
        target.write_text('<head><meta name="last-modified" content="2026-02-04"></head>', encoding="utf-8")
        self.assertEqual(self.build_entries("/legacy /target 200")[url], "2026-02-04")
        for dest in ("/missing", "/legacy.html", "/target/"):
            with self.subTest(dest=dest):
                self.assertNotIn(url, self.build_entries(f"/legacy {dest} 200"))
        for tag in ('<meta name="robots" content="noindex">',
                    '<link rel="canonical" href="https://example.com/target">'):
            with self.subTest(tag=tag):
                target.write_text(f"<head>{tag}</head>", encoding="utf-8")
                self.assertNotIn(url, self.build_entries("/legacy /target 200"))

    def test_encoded_paths_and_proxy_precedence(self):
        self.write_site()
        (self.root / "old").mkdir()
        for name in ("hello!", "guide(1)", "a+b", "café", "old/item", "target"):
            (self.root / (name + ".html")).write_text("<html>Page</html>", encoding="utf-8")
        entries = self.build_entries("/old/:id /target 200\n/old/* /other 301\n")
        for path in ("hello!", "guide(1)", "a%2Bb", "caf%C3%A9", "old/item"):
            self.assertIn("https://example.com/" + path, entries)
        entries = self.build_entries("/hello! /target 301\n/guide(1) /target # moved\n")
        self.assertNotIn("https://example.com/hello!", entries)
        self.assertNotIn("https://example.com/guide(1)", entries)


if __name__ == "__main__":
    unittest.main()
