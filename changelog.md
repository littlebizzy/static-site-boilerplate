# Changelog

## 0.2.4

- Simplified the default shared header using MiddleClass's native header bar and brand link.
- Added a native skip-to-content link with focusable main content targets on both example pages.

## 0.2.3

- Updated bundled MiddleClass CSS to version 0.10.0.

## 0.2.2

- Added a `{{ year }}` template variable using the UTC year calculated once per build.
- Updated the default shared footer to show the copyright symbol, build year, and site name from `site.json`.

## 0.2.1

- Excluded pages with the `none` robots directive from XML sitemaps.
- Expanded advisory asset checks to cover absolute same-domain URLs, video poster images, and CSS references in root-level stylesheets.
- Added WebP and AVIF to supported root-level static asset formats.

## 0.2.0

- Unified redirect parsing, normalization, matching, and validation across build stages, including ordered rules, wildcards, named placeholders, inline comments, and default 302 responses.
- Added advisory warnings for duplicate redirect sources, missing local destinations, redirect loops and chains, and conflicts with automatic HTML redirects.
- Aligned redirect validation with Cloudflare static asset routing, HTML aliases, and fixed 200 proxy behavior. Sitemap eligibility now respects effective redirects and served-page indexing metadata.
- Standardized URL encoding across canonical links, sitemaps, and redirect checks. Internal link validation now recognizes generated sitemaps, HTML asset paths, and empty link attributes.

## 0.1.9

- Builds now finish generating files before replacing `public/`. If replacement fails, the builder attempts to restore the previous output and reports the backup path if recovery fails.

## 0.1.8

- Added advisory build-time warnings for images missing an alt attribute. Explicitly empty alt attributes remain valid for decorative images.

## 0.1.7

- Added build-time detection of duplicate HTML IDs within published pages, including IDs introduced by shared templates. Duplicate IDs produce advisory warnings identifying their original and repeated occurrences.

## 0.1.6

- Expanded internal link validation to detect missing fragment targets within and between published HTML pages, including legacy named anchors. Warnings remain advisory and never modify links or interrupt builds.

## 0.1.5

- Expanded internal link checks to cover absolute same-domain URLs, configured redirect sources, and noncanonical slash forms and HTML filenames.
- Added preferred-path suggestions preserving query strings and fragments where the published route is known. Warnings remain advisory; links are never rewritten automatically.

## 0.1.4

- Increased the default HTTPS HSTS `max-age` from six months (`15768000`) to one year (`31536000`).

## 0.1.3

- Added optional `sitemap_filename` configuration in `site.json`, retaining `sitemap.xml` by default and accepting fixed 12-character lowercase alphanumeric `.xml` names.
- Validated custom filenames and root-file collisions before cleaning build output, including a root `sitemap.xml` alongside a custom filename; the build log reports the selected filename.
- The generic XML CSP exception remains optional, not enabled by default.

## 0.1.2

- Added optional standalone HTML sitemap dates using a `<meta name="last-modified" content="YYYY-MM-DD">` tag in the page's `<head>`.
- Validated standalone dates and rejected duplicate tags before cleaning build output, including on pages excluded from the sitemap; fragment `lastmod:` behavior remains unchanged, and dates are omitted when unspecified.

## 0.1.1

- Changed sitemap `<lastmod>` generation to use only explicit `lastmod: YYYY-MM-DD` front matter. Pages without an explicit date remain in the sitemap without `<lastmod>`.
- Removed the automatic Git commit-date fallback.
- Added comments to `_headers` explaining that a path-specific CSP exception may be needed for XML sitemap styling. No exception is enabled by default.

## 0.1.0

- Initial HTML-first static site boilerplate for Cloudflare Workers, supporting both metadata-based fragments and standalone HTML pages.
- Added reusable page templates, clean URLs, per-page SEO metadata, automatic XML sitemaps, redirects, and security headers.
- Included build-time asset and internal-link checks, deployment configuration, and usage documentation.
- Added the MIT license. The project was still marked as under development and not yet production-tested.
