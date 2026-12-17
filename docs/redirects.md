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

Remove the leading `#` from a commented example to activate it. Use **301** for a permanent move or **302** for a temporary one. Put specific paths before wildcard rules; the first matching rule wins. Review wildcard rules carefully so they do not catch URLs you want to keep.

## Build warnings

Run `python3 build.py` to check local rules with an explicit 301, 302, 303, 307, or 308 status. Each warning identifies the file and line, such as `_redirects:4`. The build continues and copies the original rules unchanged.

- **Duplicate source** — The same source appears twice. The checker uses its first occurrence and treats `/page` and `/page/` as distinct sources.
- **Missing local destination** — A fixed local path has no matching published page, static file, generated sitemap, or recognized redirect. Query strings and fragments are ignored when checking the path.
- **Direct loop** — A rule points back to its own path.
- **Two-rule loop** — Two paths redirect to each other. The warning identifies both lines.
- **Redirect chain** — Two consecutive rules lead to a published destination. Consider pointing the first rule directly to that destination if both redirects serve the same purpose.

Comments are ignored. The checker skips external and dynamic destinations and avoids inferring chains or loops where wildcard or placeholder rules could apply. It does not follow remote URLs, test custom routing, or detect cycles longer than two rules. Review the deployed behavior separately.

[Cloudflare Workers redirect reference](https://developers.cloudflare.com/workers/static-assets/redirects/)
