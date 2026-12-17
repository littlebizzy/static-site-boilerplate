# Redirects

Edit `_redirects` in the repository root. The build script copies it into `public/`, where Cloudflare Workers reads the rules. Each active rule goes on its own line:

```text
/source/ /destination/ 301
```

Common examples:

```text
# Permanent move
/old-page/ /new-page/ 301

# Temporary move
/temporary-page/ /new-page/ 302

# Keep the remaining path when moving a section
/old-section/* /new-section/:splat 301

# Send all URLs in a retired section to the homepage
/retired-section/* / 301
```

Remove the leading `#` from a commented example to activate it. Use **301** for a permanent move or **302** for a temporary one. Omitting the status defaults to **302**, so `/old/ /new/` and `/old/ /new/ 302` are equivalent. Put specific paths before wildcard rules because the first matching rule wins. Review wildcard rules carefully so they do not catch URLs you want to keep.

Use a root-relative path or an HTTPS URL for the destination. A hash after whitespace starts an inline comment. In `/old /new#details 301 # moved`, the browser still receives `#details`. Avoid query strings and fragments in source paths because the checker matches the path alone.

Keep static rules first. The checker allows up to 2,000 initial static rules. The first wildcard or named placeholder starts a separate allowance of 100 rules, including any later exact paths. Rules past these limits do not participate in link or sitemap checks. Stay within the documented 1,000 characters per line. The builder warns above that length and skips lines longer than 2,000 characters to match the SDK parser.

## HTML destinations

With the default `auto-trailing-slash` setting, link to `/file` for `file.html` and `/folder/` for `folder/index.html`. The build recognizes alternate paths such as `/file/`, `/folder.html`, and `/folder/index.html` and warns when a redirect points to one. For example, `/file /file/ 301` can loop because automatic HTML handling sends `/file/` back to `/file`. A matching rule for the destination takes precedence over automatic HTML handling. The checker maps folder aliases directly to the folder URL, so `/folder.html` leads to `/folder/`. It also recognizes clean paths for published HTML under `assets/`, including `/assets/help` for `assets/help.html` and `/assets/help/` for `assets/help/index.html`.

Avoid pointing sources ending in `/` or `/*` at a local path ending in `/index` or `/index.html`. With the supplied HTML settings, the SDK rejects these rules. The builder warns and ignores them when checking links and filtering the sitemap.

## Local proxies

A rule such as `/alias /file 200` serves local content at `/alias` without redirecting the browser. A redirect can point to that proxy. The builder checks fixed proxy targets against staged files and clean HTML paths without applying a second rule to the internal lookup. Use the canonical target because automatic HTML handling can still redirect the browser. For an existing page with a fixed proxy, [sitemap eligibility](sitemaps.md) depends on the HTML served at the target. An absent target or one that sends the browser to another URL disqualifies the page.

## Build warnings

Run `python3 build.py` to check local rules with or without a status code. Supported redirect codes are 301, 302, 303, 307, and 308. Each warning identifies the file and line, such as `_redirects:4`. The build continues and copies the original rules unchanged.

- **Duplicate source** — The same source appears twice. The checker uses its first occurrence and treats `/page` and `/page/` as distinct sources.
- **Missing local destination** — A fixed local path has no matching published page, static file, generated sitemap, recognized redirect, or local proxy. Query strings and fragments are ignored when checking the path.
- **Direct loop** — A rule points back to its own path.
- **Two-rule loop** — Two paths redirect to each other. The warning identifies both lines.
- **Redirect chain** — Two consecutive rules lead to a published destination. Consider pointing the first rule directly to that destination if both redirects serve the same purpose.

The builder warns and skips unsupported conditions, invalid destinations, repeated placeholders or splats, and external proxy targets. Fix the source file before deployment because these checks leave its contents unchanged.

Exact paths, wildcards and named placeholders participate in first-match routing. A later wildcard cannot hide a loop between earlier exact rules. The checker evaluates fixed local destinations and accounts for automatic HTML redirects when checking up to two rules. It does not expand dynamic destinations, fetch external URLs, or simulate custom Worker code. If you change the HTML handling settings, verify the suggested paths against your deployment.

[Cloudflare Workers HTML handling](https://developers.cloudflare.com/workers/static-assets/routing/advanced/html-handling/) · [Cloudflare Workers redirect reference](https://developers.cloudflare.com/workers/static-assets/redirects/)
