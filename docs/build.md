# Build Process

Run `python3 build.py` from the repository root. Cloudflare Workers uses the same command before deploying the contents of `public/`.

## Site settings

Set the site name and default description in the root `site.json`. Its `url` field is required but may be an empty string: leave it empty until the production hostname is known, then use the site's HTTPS root URL (such as `https://example.com/`). The configuration file itself is not published.

The optional `sitemap_filename` field in `site.json` controls the generated XML sitemap's filename. It defaults to `sitemap.xml` when omitted; other values must use exactly 12 lowercase letters/digits followed by `.xml`, without a directory path. See [XML Sitemaps](sitemaps.md) for validation and submission guidance.

The fragment builder expands `{{ site_name }}`, `{{ site_description }}`, and `{{ year }}` in page metadata, fragment content, and shared header/footer templates. Site text is escaped for HTML output. A page's own title or description can use custom text instead; the site description is not automatically repeated on every page.

The default shared footer displays `© {{ year }} {{ site_name }}`. The site name comes from `site.json`, while `{{ year }}` is calculated once using the current UTC year when the build runs. The published footer keeps that year until the next build; no browser JavaScript or additional configuration is needed. Standalone HTML files are copied unchanged, so their footer content is not updated automatically.

When `site.json` has a production URL, fragment pages automatically receive canonical URLs matching their published routes, including the distinct slash forms of directory indexes and standalone `.html` filenames. An explicit `canonical` field overrides the automatic value. The root `404.html` has no automatic canonical. When `url` is empty, no canonical is invented. Standalone full HTML documents remain untouched and manage their own metadata.

## What the script does

1. Collects root-level and nested HTML files and checks for conflicting public routes **before** touching `public/`. For example, `about.html` and `about/index.html` cannot coexist because they share the same page slug, even though their canonical slash forms differ.
2. Reads `_redirects` once and shares the ordered rules across link checks, sitemap generation, and destination validation. Checks links in HTML `<a href="...">` elements for missing internal pages, redirect sources, noncanonical page paths, and missing fragment targets. Also checks for duplicate HTML IDs and missing image alt attributes within each page. Possible missing destinations are reported with the source file, line, and URL, but do not stop the build.
3. Checks local image, script, stylesheet, CSS `url()`, and other supported asset references under `assets/` and supported root-level static files, warning about missing files before staging the output.
4. Rejects a symlink or non-directory at `public/` and creates a fresh staging directory under `.build-*` in the repository root.
5. Assembles pages beginning with front-matter metadata using the shared templates and copies other publishable HTML unchanged, preserving their paths.
6. Copies `_headers`, `_redirects`, and `robots.txt` when present.
7. Copies the optional `assets/` directory and supported root-level static files (`.ico`, `.svg`, `.png`, `.jpg`, `.jpeg`, `.gif`, `.webp`, `.avif`, `.webmanifest`, `.xml`, `.txt`, `.pdf`, `.css`, `.js`), excluding files and directories within `assets/` whose names begin with `_` or `.`.
8. Generates `sitemap.xml` in the staged output by default for published indexable pages when `site.json` has a production URL. An optional `sitemap_filename` setting changes the output filename without editing `build.py`. Modification dates require explicit fragment front matter or a standalone HTML `<meta name="last-modified">` tag; dates are not inferred from Git history or build time.
9. Checks `_redirects` against the staged pages and files. Duplicate sources, missing local destinations, noncanonical HTML destinations, redirect loops, and redirect chains produce advisory warnings with line numbers. The HTML checks assume the default `auto-trailing-slash` setting. See [Redirects](redirects.md) for examples and limitations.
10. Replaces `public/` with the completed directory. Files removed from the source do not linger in the new build.

## Build recovery

If generation fails, the previous `public/` stays in place. For replacement, the builder briefly moves the previous directory to `.backup-*/public/` before renaming the staged directory to `public/`. During that interval, `public/` may be absent.

If replacement fails or you press Ctrl+C after the previous directory moves and before the new one takes its place, the builder tries to restore the previous directory before reporting the error or interruption. If `public/` is already occupied or restoration fails, the builder reports the retained backup path. Check that path and resolve any filesystem problem before moving the saved directory back to `public/`. An abrupt process termination or power loss can prevent automatic recovery.

After successful installation, a backup cleanup error produces a warning with the remaining directory path. The new build stays in place and the command still succeeds. Git ignores the temporary `.build-*/` and `.backup-*/` directories at the repository root.

## Internal link checks

Both absolute links such as `/about/` and relative links such as `../about/` are checked against published HTML files. Relative links resolve from each page's actual clean URL under `auto-trailing-slash`: `guides/install.html` is served at `/guides/install`, while `guides/install/index.html` is served at `/guides/install/`. Thus `../about/` resolves to `/about/` from the standalone file and `/guides/about/` from the folder index. The checker recognizes alternate slash forms and explicit HTML filenames but warns when they differ from the published route, suggesting the preferred path while preserving query strings and fragments. Absolute HTTP(S) and protocol-relative links matching the configured site authority are also checked. The checker matches encoded request paths consistently while preserving case and trailing slashes.

The builder reads `source destination [status]` and defaults to 302. The first matching exact path, wildcard, or named placeholder determines how to handle the request. HTML and CSS references are checked for redirects before testing whether a local asset exists. For a fixed local 200 proxy, [sitemap checks](sitemaps.md) use the served HTML and its metadata.

Inline comments start with a hash after whitespace. A fragment attached to a URL remains part of that URL. Rules rejected during parsing, including unsupported conditions and rules beyond the ordering limits, do not affect link checks or sitemap entries. The builder copies `_redirects` unchanged.

Fragment links such as `#overview` and `/about/#team` are checked against HTML IDs and legacy named anchors (`<a name="...">`) in the destination page, including shared templates in assembled pages. Each page is parsed once before links are validated. Fragment identifiers are percent-decoded and matched case-sensitively. Empty fragments and the special target `#top` (case-insensitive) are accepted; browser text-fragment directives are ignored. Noncanonical page links can produce both a canonical path warning and a missing fragment target warning. Fragment checks are skipped for missing pages, redirect sources, and assets.

The check ignores external URLs, query strings on otherwise valid URLs, and non-HTML paths outside `/assets/` or the supported root-level static file types. It does not fetch remote URLs or inspect JavaScript-generated links. Anchor targets created dynamically by JavaScript may produce false warnings. The link check recognizes redirect sources. A separate check validates fixed local redirect destinations after generation. It checks fixed proxy destinations and accounts for automatic HTML redirects when identifying loops and chains. Neither check verifies live routing. Warnings are advisory because custom routing or future content can produce false positives; conflicting HTML routes and invalid or missing template requirements still stop the build. Prefer linking directly to the final page when practical. The checker never rewrites links or creates redirects.

## Duplicate HTML ID checks

The build warns when a nonempty HTML `id` appears more than once within a published page. Each repeated occurrence is reported with the source file, its line number, the ID, and the line of its first occurrence. IDs are case-sensitive and may be reused on different pages. The check uses the existing HTML parser and examines assembled HTML for fragments (including shared templates) and original HTML for standalone pages.

Legacy named anchors and CSS classes are not checked for duplicates. IDs generated dynamically by JavaScript are not inspected. These warnings are advisory; the build does not rename IDs or modify HTML.

## Image alt attribute checks

The build warns when an HTML `<img>` element has no `alt` attribute, including lazy-loaded images and images in shared templates. Explicitly empty alt attributes (`alt=""`) are accepted for decorative images. Warnings identify the page, line number, and image source when available. A missing attribute in a shared template may produce a warning for each page using that template.

The check does not assess alt text quality or determine whether images are decorative. Inline SVG, CSS background images, and images generated dynamically by JavaScript are outside its scope. Warnings are advisory and never modify HTML.

## Asset checks

The build checks `<a href>` links into `/assets/` as well, including downloads such as PDFs, ZIP archives, and images. It also checks local `src` references in `img`, `script`, `source`, `video`, and `audio` elements, video poster images in `poster`, responsive image candidates in `srcset` on `img` and `source` (including inside `picture`), plus `href` in stylesheet, icon, preload, modulepreload, and manifest `link` elements. It resolves relative URLs against the public clean page URL, then verifies references under `/assets/` exist in the root `assets/` directory. Missing files produce warnings identifying the referring HTML file and line; copying and deployment can continue.

The checker recognizes clean URLs for HTML copied under `assets/`. These files do not become standalone sitemap entries. It also recognizes the configured sitemap filename before generation when a production `url` is set. Without a production URL, a missing XML file still produces a warning.

Published root-level stylesheets and stylesheets under `assets/` are also scanned for simple local CSS `url()` references, with relative URLs resolved from the stylesheet directory. CSS comments, external URLs, data URLs, and `@import` rules are ignored. This is not a complete CSS parser; complex escaped URLs are not supported.

Absolute HTTP(S) and protocol-relative asset URLs matching the configured site authority are checked in HTML and CSS. External URLs, dynamic resources, and local paths outside `/assets/` or the supported root-level static file types are not checked. `srcset` candidates are parsed as URL tokens followed by optional descriptors, preserving commas inside URL tokens, including data URLs. This is a lightweight check of deployed static assets, not a complete resource crawler.

Only HTML pages are published from other top-level directories. The HTML scan skips `drafts/` and `templates/` folders at any depth, plus every file or directory whose name begins with `_` or `.`, at any depth. It also skips root-level `docs/`, `assets/`, and `public/` as HTML sources. For example, `pages/_drafts/preview.html`, `pages/.private/preview.html`, and `_notes.html` stay unpublished. The same prefix rule excludes ordinary root static files and files or directories within `assets/`; links to excluded assets are reported as missing. The required root `_headers` and `_redirects` are copied explicitly as exceptions. Python source files and documentation in the root `docs/` directory are not copied into the output.

## Page formats

### Fragments with metadata (recommended)

Start a page with a simple `---` metadata block, followed by its HTML content:

```html
---
title: About | {{ site_name }}
description: Learn about this site and the people behind it.
lang: en
---
<main id="main-content" tabindex="-1">
  <h1>About</h1>
  <p>Page-specific content goes here.</p>
</main>
```

The `title` and `lang` fields are required. `description`, `robots` (for example, `noindex`), `canonical`, `image`, and `lastmod` (`YYYY-MM-DD` for the sitemap) are optional. Use an absolute, publicly accessible URL for `image`. Each field is a single `key: value` line; this is a small built-in parser, not full YAML. Unsupported or duplicate fields, missing required values, empty page content, and missing closing `---` stop the build.

The builder reuses `title` for `og:title`, `description` for `og:description`, and the resolved canonical URL for `og:url`. It sets `og:type` to `website`, and includes `og:image` only when `image` is provided. It does not require an image or invent a canonical URL without a configured site URL or explicit override.

The builder inserts page metadata into `templates/head.html` and page HTML into `templates/base.html`, alongside `templates/header.html` and `templates/footer.html`. The template supplies the doctype, `html`, `head`, and `body` elements; a fragment supplies its own `<main id="main-content" tabindex="-1">` so the shared skip link has a focusable target. Do not add a complete HTML document or the old `<!-- template: base -->` marker to a fragment.

### Standalone HTML (optional)

An HTML file without a starting `---` block is copied to `public/` unchanged. Use this for self-contained pages that already include `<!doctype html>`, `<html>`, `<head>`, and `<body>`. No template parsing, reordering, or shared header/footer injection occurs. If the page needs shared navigation or metadata, include those elements in the source yourself.

Both formats use the same file paths and clean URLs. The starter `index.html` and `404.html` demonstrate fragments; standalone files can coexist in any publishable directory.

To include a modification date in the sitemap for a standalone page, add `<meta name="last-modified" content="YYYY-MM-DD">` inside its `<head>`. The builder validates dates and rejects duplicate tags on scanned standalone HTML pages before replacing `public/`, even if those pages are omitted from the sitemap or no production URL is configured. Drafts are not scanned. The tag remains in the published HTML; it is builder-specific metadata, not a standard search-engine meta tag. See [XML Sitemaps](sitemaps.md).

Fragment content is inserted **before** the shared footer. Place scripts that must run after the footer in the base template after `{{ footer }}`, or load appropriate external scripts with `defer`. Template errors stop the build before `public/` is replaced. Link checks examine assembled HTML for fragments, so their warning line numbers refer to generated output.

## Extending the build

Add site-specific generation steps inside `build_output()` in `build.py` and write to its `output` directory before replacement. For example, generate additional site-specific pages. Do not write source files into `public/` by hand: the next build deletes them. If your build generates HTML pages, run link validation after those pages exist.

See [File Structure](file-structure.md) for example page layouts and [Cloudflare Workers Deployment](cloudflare-workers.md) for deployment settings.
