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

## HTML destinations

With the default `auto-trailing-slash` setting, link to `/file` for `file.html` and `/folder/` for `folder/index.html`. The build recognizes alternate paths such as `/file/`, `/folder.html`, and `/folder/index.html` and warns when a redirect points to one. For example, `/file /file/ 301` can loop because automatic HTML handling sends `/file/` back to `/file`. An explicit rule for the destination takes precedence over the assumed HTML redirect.

## Local proxies

A rule such as `/alias /file 200` serves local content at `/alias` without redirecting the browser. A redirect can point to that proxy. The build does not follow the proxy to validate its underlying content, and the proxy alone does not exclude a published page from the sitemap.

## Build warnings

Run `python3 build.py` to check local rules with or without a status code. Supported redirect codes are 301, 302, 303, 307, and 308. Each warning identifies the file and line, such as `_redirects:4`. The build continues and copies the original rules unchanged.

- **Duplicate source** — The same source appears twice. The checker uses its first occurrence and treats `/page` and `/page/` as distinct sources.
- **Missing local destination** — A fixed local path has no matching published page, static file, generated sitemap, recognized redirect, or local proxy. Query strings and fragments are ignored when checking the path.
- **Direct loop** — A rule points back to its own path.
- **Two-rule loop** — Two paths redirect to each other. The warning identifies both lines.
- **Redirect chain** — Two consecutive rules lead to a published destination. Consider pointing the first rule directly to that destination if both redirects serve the same purpose.

The build ignores blank lines and full-line comments. It warns about extra fields such as `Country=us` or `Cookie=preview`, unsupported status codes, multiple splats in a source, and external proxy targets. It skips these rules during validation and sitemap filtering. Fix them in the source file before deployment.

The checker skips external and dynamic destinations and avoids inferring chains or loops when an earlier wildcard or placeholder could match first. A later wildcard such as `/old/*` does not suppress loop warnings between earlier exact rules for `/old/a` and `/old/b`. It does not follow remote URLs, test custom routing, or detect cycles longer than two explicit rules. The HTML checks assume the supplied routing configuration. If you change it, verify any suggested paths against your deployed settings.

[Cloudflare Workers HTML handling](https://developers.cloudflare.com/workers/static-assets/routing/advanced/html-handling/) · [Cloudflare Workers redirect reference](https://developers.cloudflare.com/workers/static-assets/redirects/)
