#!/usr/bin/env python3
"""Copy or assemble static pages into the Cloudflare deployment directory."""

from datetime import date, datetime, timezone
from html import escape as escape_html
from html.parser import HTMLParser
from json import loads
from pathlib import Path
from posixpath import normpath
from re import compile, escape, finditer, search, sub
from shutil import copy2, copytree, rmtree
from tempfile import TemporaryDirectory, mkdtemp
from typing import NamedTuple, Optional
from urllib.parse import quote, unquote, urlsplit, urljoin, urlunsplit


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "public"
STATIC_FILES = ("_headers", "_redirects", "robots.txt")
UNPUBLISHED_FOLDERS = {"drafts", "templates"}
EXCLUDED_DIRS = {"assets", "docs", "public"} | UNPUBLISHED_FOLDERS
ROOT_ASSET_EXTENSIONS = {".ico", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".webmanifest", ".xml", ".txt", ".pdf", ".css", ".js"}
SITEMAP_FILENAME_PATTERN = compile(r"[a-z0-9]{12}\.xml")


def load_site():
    site = loads((ROOT / "site.json").read_text(encoding="utf-8"))
    if not isinstance(site, dict) or any(not isinstance(site.get(key), str) for key in ("name", "url", "description")):
        raise ValueError("site.json requires string name, url, and description fields")
    if not site["name"].strip() or not site["description"].strip():
        raise ValueError("site.json name and description cannot be empty")
    site["url"] = site["url"].strip()
    if site["url"]:
        url = urlsplit(site["url"])
        if url.scheme != "https" or not url.netloc or url.path not in ("", "/") or url.query or url.fragment:
            raise ValueError("site.json url must be an HTTPS site root, such as https://example.com/")
    sitemap_filename = site.get("sitemap_filename", "sitemap.xml")
    if not isinstance(sitemap_filename, str) or (
        sitemap_filename != "sitemap.xml" and not SITEMAP_FILENAME_PATTERN.fullmatch(sitemap_filename)
    ):
        raise ValueError("site.json sitemap_filename must be sitemap.xml or 12 lowercase letters/digits followed by .xml")
    if (ROOT / sitemap_filename).exists():
        raise ValueError(f"site.json sitemap_filename conflicts with root file: {sitemap_filename}")
    if sitemap_filename != "sitemap.xml" and (ROOT / "sitemap.xml").exists():
        raise ValueError("site.json custom sitemap_filename conflicts with root sitemap.xml")
    site["sitemap_filename"] = sitemap_filename
    return site


def expand_site(value, site, html=False):
    for key in ("name", "description", "year"):
        replacement = site[key]
        if html:
            replacement = escape_html(replacement, quote=True)
        token = "{{ year }}" if key == "year" else "{{ site_" + key + " }}"
        value = value.replace(token, replacement)
    return value


def unpublished_filename(name):
    return name.startswith(("_", "."))


def unpublished_path(path):
    return any(unpublished_filename(part) for part in path.parts)


def ignored_asset_files(_directory, names):
    return [name for name in names if unpublished_filename(name)]


def html_sources():
    sources = [path for path in ROOT.glob("*.html") if path.is_file() and not unpublished_filename(path.name)]
    for directory in ROOT.iterdir():
        if not directory.is_dir() or directory.name in EXCLUDED_DIRS or unpublished_filename(directory.name):
            continue
        sources.extend(
            path for path in directory.rglob("*.html")
            if path.is_file()
            and not unpublished_path(path.relative_to(ROOT))
            and UNPUBLISHED_FOLDERS.isdisjoint(path.relative_to(ROOT).parts[:-1])
        )
    return sorted(sources)


def route_for(source):
    relative = source.relative_to(ROOT)
    if relative.name == "index.html":
        return relative.parent.as_posix()
    return relative.with_suffix("").as_posix()


def asset_path(path):
    """Encode a decoded asset path using the static asset handler's safe characters."""
    return quote(path, safe="/!~*'()")


def published_path(source):
    route = route_for(source)
    if route == ".":
        return "/"
    return "/" + asset_path(route) + ("/" if source.name == "index.html" else "")


def published_url(source, site):
    return site["url"].rstrip("/") + published_path(source)


def check_conflicts(sources):
    routes = {}
    for source in sources:
        routes.setdefault(route_for(source), []).append(source.relative_to(ROOT))

    conflicts = {route: paths for route, paths in routes.items() if len(paths) > 1}
    if conflicts:
        details = "\n".join(
            f"/{route}: " + ", ".join(str(path) for path in paths)
            for route, paths in sorted(conflicts.items())
        )
        raise RuntimeError("Conflicting HTML routes:\n" + details)


def render_page(source, site):
    """Assemble front-matter HTML fragments; leave complete HTML files unchanged."""
    content = source.read_text(encoding="utf-8")
    if not content.startswith("---\n"):
        return None

    boundary = content.find("\n---\n", 4)
    if boundary == -1:
        raise ValueError(f"{source.relative_to(ROOT)}: missing closing front-matter --- line")

    metadata = {}
    allowed = {"title", "description", "lang", "robots", "canonical", "image", "lastmod"}
    for number, line in enumerate(content[4:boundary].splitlines(), start=2):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, separator, value = line.partition(":")
        key, value = key.strip(), value.strip()
        if not separator or key not in allowed or not value:
            raise ValueError(f"{source.relative_to(ROOT)}:{number}: expected a supported key: value field")
        if key in metadata:
            raise ValueError(f"{source.relative_to(ROOT)}:{number}: duplicate {key} field")
        metadata[key] = expand_site(value, site)

    if not metadata.get("title") or not metadata.get("lang"):
        raise ValueError(f"{source.relative_to(ROOT)}: fragment pages require title and lang fields")
    if "lastmod" in metadata:
        try:
            if date.fromisoformat(metadata["lastmod"]).isoformat() != metadata["lastmod"]:
                raise ValueError()
        except ValueError:
            raise ValueError(f"{source.relative_to(ROOT)}: lastmod must be a valid YYYY-MM-DD date") from None
    body = expand_site(content[boundary + len("\n---\n"):].strip(), site, html=True)
    if not body:
        raise ValueError(f"{source.relative_to(ROOT)}: fragment page has no HTML content")

    if "canonical" not in metadata and site["url"] and source.relative_to(ROOT) != Path("404.html"):
        metadata["canonical"] = published_url(source, site)

    tags = []
    for field in ("description", "robots"):
        if field in metadata:
            tags.append(f'  <meta name="{field}" content="{escape_html(metadata[field], quote=True)}">')
    if "canonical" in metadata:
        tags.append(f'  <link rel="canonical" href="{escape_html(metadata["canonical"], quote=True)}">')

    tags.append('  <meta property="og:type" content="website">')
    tags.append(f'  <meta property="og:title" content="{escape_html(metadata["title"], quote=True)}">')
    if "description" in metadata:
        tags.append(f'  <meta property="og:description" content="{escape_html(metadata["description"], quote=True)}">')
    if "canonical" in metadata:
        tags.append(f'  <meta property="og:url" content="{escape_html(metadata["canonical"], quote=True)}">')
    if "image" in metadata:
        tags.append(f'  <meta property="og:image" content="{escape_html(metadata["image"], quote=True)}">')

    templates = ROOT / "templates"
    head = (templates / "head.html").read_text(encoding="utf-8")
    for name, value in {
        "title": escape_html(metadata["title"], quote=True),
        "metadata": "\n".join(tags),
    }.items():
        token = "{{ " + name + " }}"
        if head.count(token) != 1:
            raise ValueError(f"templates/head.html must contain exactly one {token}")
        head = head.replace(token, value)

    rendered = (templates / "base.html").read_text(encoding="utf-8")
    sections = {
        "lang": escape_html(metadata["lang"], quote=True),
        "head": head.strip(),
        "header": expand_site((templates / "header.html").read_text(encoding="utf-8").strip(), site, html=True),
        "content": body,
        "footer": expand_site((templates / "footer.html").read_text(encoding="utf-8").strip(), site, html=True),
    }
    # Accept the earlier base template while its empty body-attributes token is removed.
    rendered = rendered.replace("{{ body_attributes }}", "")
    for name, value in sections.items():
        token = "{{ " + name + " }}"
        if rendered.count(token) != 1:
            raise ValueError(f"templates/base.html must contain exactly one {token}")
        rendered = rendered.replace(token, value)
    return rendered, metadata.get("lastmod")


def srcset_urls(value):
    """Read srcset URL tokens without splitting commas inside URLs."""
    index = 0
    while index < len(value):
        while index < len(value) and (value[index].isspace() or value[index] == ","):
            index += 1
        start = index
        while index < len(value) and not value[index].isspace():
            index += 1
        url = value[start:index].rstrip(",")
        if url:
            yield url
        if index > start and value[index - 1] == ",":
            continue
        # Skip descriptors until the next candidate separator.
        while index < len(value) and value[index] != ",":
            index += 1
        index += 1


class LinkParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.assets = []
        self.targets = set()
        self.id_lines = {}
        self.duplicate_ids = []
        self.missing_image_alts = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "a":
            href = attributes.get("href")
            if href:
                self.links.append((self.getpos()[0], href))
        if tag.lower() == "img" and "alt" not in attributes:
            self.missing_image_alts.append((self.getpos()[0], attributes.get("src") or attributes.get("srcset") or "<img>"))
        if attributes.get("id"):
            identifier = attributes["id"]
            line = self.getpos()[0]
            if identifier in self.id_lines:
                self.duplicate_ids.append((line, identifier, self.id_lines[identifier]))
            else:
                self.id_lines[identifier] = line
            self.targets.add(identifier)
        if tag.lower() == "a" and attributes.get("name"):
            self.targets.add(attributes["name"])
        if tag.lower() in {"img", "source"} and attributes.get("srcset"):
            for url in srcset_urls(attributes["srcset"]):
                self.assets.append((self.getpos()[0], url))
        if tag.lower() in {"img", "script", "source", "video", "audio"} and attributes.get("src"):
            self.assets.append((self.getpos()[0], attributes["src"]))
        if tag == "video" and attributes.get("poster"):
            self.assets.append((self.getpos()[0], attributes["poster"]))
        if tag == "link" and attributes.get("href"):
            rel = (attributes.get("rel") or "").lower().split()
            if any(item in rel for item in ("stylesheet", "icon", "preload", "modulepreload", "manifest")):
                self.assets.append((self.getpos()[0], attributes["href"]))


REDIRECT_TOKEN = compile(r"\*|:[A-Za-z][A-Za-z0-9_]*")


def redirect_path(value):
    """Compare URL paths in encoded form, preserving case and trailing slashes."""
    path = value.split("#", 1)[0].split("?", 1)[0]
    # Resolve dot segments without collapsing other separators or decoding %2F.
    if path.startswith("/") and ("/." in path or "%2e" in path.lower()):
        parts = []
        for segment in path.split("/")[1:]:
            decoded = unquote(segment)
            if decoded == "..":
                if parts:
                    parts.pop()
            elif decoded != ".":
                parts.append(segment)
        if unquote(path.rsplit("/", 1)[1]) in (".", ".."):
            parts.append("")
        path = "/" + "/".join(parts)
    return quote(path, safe="/%:@!$&'()*+,;=[]")


class RedirectRule(NamedTuple):
    line: int
    source: str
    target: Optional[str]
    status: str


class Redirects:
    """Keep the static prefix indexed and all subsequent rules in file order."""

    def __init__(self):
        self.rules = {}
        self.static = {}
        self.ordered = []
        path = ROOT / "_redirects"
        if not path.is_file():
            return
        static_count = dynamic_count = 0
        for line, text in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            text = text.strip()
            if not text or text.startswith("#"):
                continue
            prefix = f"Warning: _redirects:{line}:"
            if len(text) > 2000:
                print(f"{prefix} rule exceeds parser length limit, ignoring rule")
                continue
            if len(text) > 1000:
                print(f"{prefix} rule exceeds the documented 1,000-character limit")
            # Whitespace before # starts a comment. Keep destination fragments.
            fields = sub(r"\s+#.*$", "", text).split()
            if len(fields) not in (2, 3):
                print(f"{prefix} expected source destination [status], ignoring rule")
                continue
            source, destination = fields[:2]
            status = fields[2] if len(fields) == 3 else "302"
            if source.startswith(("https://", "//")):
                print(f"{prefix} expected a local source, ignoring rule")
                continue
            source = redirect_path("/" + source.lstrip("/"))
            tokens = list(REDIRECT_TOKEN.finditer(source))
            if dynamic_count or tokens:
                dynamic_count += 1
                if dynamic_count > 100:
                    print(f"{prefix} dynamic rule limit reached, ignoring remaining rules")
                    break
            else:
                static_count += 1
                if static_count > 2000:
                    print(f"{prefix} static rule limit reached, ignoring rule")
                    continue

            names = ["splat" if m[0] == "*" else m[0][1:] for m in tokens]
            if len(names) != len(set(names)):
                print(f"{prefix} repeated placeholder or splat, ignoring rule")
                continue
            if status not in {"200", "301", "302", "303", "307", "308"}:
                print(f"{prefix} unsupported status or condition, ignoring rule")
                continue
            local = destination.startswith("/") and not destination.startswith("//")
            if not local and (status == "200" or not search(r"^https://[^/]+", destination)):
                print(f"{prefix} invalid destination for status {status}, ignoring rule")
                continue
            target = None
            if local:
                url = urlsplit(destination)
                target = redirect_path(url.path)
                # Empty ? and # delimiters disappear when the SDK serializes the URL.
                if (
                    source.endswith(("/", "/*"))
                    and not url.query and not url.fragment
                    and target.endswith(("/index", "/index.html"))
                ):
                    print(f"{prefix} index target rejected under automatic HTML handling, ignoring rule")
                    continue
            if source in self.rules:
                first = self.rules[source].line
                print(f"{prefix} duplicate redirect source {source} (first on line {first})")
                continue

            if target and REDIRECT_TOKEN.search(target):
                target = None
            rule = RedirectRule(line, source, target, status)
            self.rules[source] = rule
            if not dynamic_count:
                self.static[source] = rule
                continue
            parts = []
            start = 0
            for token in tokens:
                parts.append(escape(source[start:token.start()]))
                parts.append(".*" if token[0] == "*" else "[^/]+")
                start = token.end()
            parts.append(escape(source[start:]))
            self.ordered.append((compile("".join(parts)), rule))

    def match(self, path):
        path = redirect_path(path)
        if path in self.static:
            return self.static[path]
        for pattern, rule in self.ordered:
            if pattern.fullmatch(path):
                return rule
        return None


def asset_html_sources():
    """HTML copied as assets has clean URLs but is not a sitemap source."""
    assets = ROOT / "assets"
    return [
        path for path in assets.rglob("*.html")
        if path.is_file() and not unpublished_path(path.relative_to(assets))
        and path.resolve().is_relative_to(assets.resolve())
    ]


def html_redirects(sources):
    """Resolve HTML aliases directly to their auto-trailing-slash destinations."""
    aliases = {}
    for source in sources:
        canonical = published_path(source)
        if canonical == "/":
            aliases["/index"] = aliases["/index.html"] = "/"
            continue
        path = canonical.rstrip("/")
        for alias in (path, path + "/", path + ".html", path + "/index", path + "/index.html"):
            if alias != canonical:
                aliases[alias] = canonical
    return aliases


def check_redirects(output, sources, redirects):
    if not redirects.rules:
        return
    aliases = html_redirects(sources)
    paths = {
        "/" + asset_path(path.relative_to(output).as_posix())
        for path in output.rglob("*")
        if path.is_file() and path.name not in {"_headers", "_redirects"}
    }
    paths.update(aliases.values())

    def resolve(rule):
        # Proxies look up assets directly. HTML handling may still redirect the browser.
        if rule.status != "200":
            match = redirects.match(rule.target)
            if match:
                return match, rule.target
        path = asset_path(unquote(rule.target))
        canonical = aliases.get(path, path)
        if canonical != rule.target and canonical in paths:
            return redirects.match(canonical), canonical
        return None, rule.target

    for rule in redirects.rules.values():
        line, source, target, status = rule
        if not target or (not REDIRECT_TOKEN.search(source) and redirects.match(source) != rule):
            continue
        prefix = f"Warning: _redirects:{line}:"
        following, path = resolve(rule)
        if following == rule:
            if path != target:
                print(f"{prefix} automatic HTML redirect loop: {target} redirects back to {path}")
            else:
                print(f"{prefix} direct redirect loop at {target}")
            continue
        if following and following.target:
            next_rule, final = resolve(following)
            if next_rule == rule:
                if line < following.line:
                    print(f"{prefix} two-rule redirect loop with line {following.line}: {source} -> {path} -> {final}")
                continue
            if status != "200" and following.status != "200" and not next_rule and final in paths:
                print(f"{prefix} redirect chain {source} -> {path} -> {final} (line {following.line})")
                continue
        if path != target:
            print(f"{prefix} noncanonical HTML destination {target} for {source}, redirects to {path}")
        elif not following and target not in paths:
            print(f"{prefix} missing local destination {target} for {source}")


def check_asset(target, source, line, href, errors, redirects, request_path, planned):
    """Resolve routing before checking the physical file."""
    rule = redirects.match(request_path)
    if rule:
        if rule.status != "200":
            errors.append(f"{source.relative_to(ROOT)}:{line}: {href} (redirect source; link directly to the final destination)")
        return True
    if asset_path(target) in planned:
        return True
    relative = target.lstrip("/")
    if relative.startswith("assets/"):
        assets_root = ROOT / "assets"
        file = assets_root / relative[len("assets/"):]
        exists = file.is_file() and not unpublished_path(file.relative_to(assets_root)) and file.resolve().is_relative_to(assets_root.resolve())
    elif "/" not in relative and Path(relative).suffix.lower() in ROOT_ASSET_EXTENSIONS:
        file = ROOT / relative
        exists = file.is_file() and not unpublished_filename(file.name)
    else:
        return False
    if not exists:
        errors.append(f"{source.relative_to(ROOT)}:{line}: {href} (missing local asset)")
    return True


def check_css_assets(errors, redirects, planned, host):
    """Check simple CSS url() references relative to each stylesheet."""
    assets = ROOT / "assets"
    stylesheets = [
        path for path in ROOT.iterdir()
        if path.is_file() and path.suffix.lower() == ".css" and not unpublished_filename(path.name)
    ]
    if assets.is_dir():
        stylesheets.extend(
            path for path in assets.rglob("*.css")
            if path.is_file() and not unpublished_path(path.relative_to(assets))
        )
    for source in sorted(stylesheets):
        css = source.read_text(encoding="utf-8")
        # Consume comments and quoted strings before matching real url() tokens.
        tokens = r"""(?P<comment>/\*[\s\S]*?\*/)|(?P<url>url\(\s*(?:"([^"]*)"|'([^']*)'|([^\s)]*))\s*\))|(?P<string>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')"""
        for match in finditer(tokens, css, flags=2):
            if match.group("url") is None:
                continue
            href = next((part for part in match.groups()[2:5] if part is not None), "").strip()
            try:
                url = urlsplit(href)
            except ValueError:
                errors.append(f"{source.relative_to(ROOT)}:{css.count(chr(10), 0, match.start()) + 1}: {href} (invalid asset URL)")
                continue
            if url.scheme not in ("", "http", "https") or (url.netloc and url.netloc.lower() != host) or not url.path:
                continue
            path = unquote(url.path)
            if "\\" in path or "\x00" in path:
                continue
            parent = source.relative_to(ROOT).parent
            base = "/" if parent == Path(".") else "/" + parent.as_posix() + "/"
            target = normpath(path if path.startswith("/") else base + path)
            line = css.count("\n", 0, match.start()) + 1
            check_asset(target, source, line, href, errors, redirects, urljoin(base, url.path), planned)


def check_internal_links(sources, rendered_pages, site, redirects, asset_pages):
    routes = {route_for(source): published_path(source) for source in sources}
    planned = set(html_redirects(asset_pages))
    planned.update(published_path(source) for source in asset_pages)
    if site["url"]:
        planned.add("/" + site.get("sitemap_filename", "sitemap.xml"))
    host = urlsplit(site['url']).netloc.lower()
    errors = []
    parsed = {}
    targets = {}
    for source in sources:
        parser = LinkParser()
        html = rendered_pages[source] if source in rendered_pages else source.read_text(encoding="utf-8")
        parser.feed(html)
        parsed[source] = parser
        targets[route_for(source)] = parser.targets
    for source, parser in parsed.items():
        for line, image in parser.missing_image_alts:
            errors.append(f"{source.relative_to(ROOT)}:{line}: {image} (missing image alt attribute)")
        for line, identifier, first_line in parser.duplicate_ids:
            errors.append(f'{source.relative_to(ROOT)}:{line}: duplicate HTML ID "{identifier}" (first defined on line {first_line})')
        parent = source.relative_to(ROOT).parent
        # Flat page.html URLs omit the slash; index.html folders retain it.
        # Both resolve relative links from their containing URL directory.
        base = "/" if parent == Path(".") else "/" + parent.as_posix() + "/"
        for line, href in parser.assets:
            try:
                url = urlsplit(href.strip())
            except ValueError:
                errors.append(f"{source.relative_to(ROOT)}:{line}: {href} (invalid asset URL)")
                continue
            if url.scheme not in ("", "http", "https") or (url.netloc and url.netloc.lower() != host) or not url.path:
                continue
            path = unquote(url.path)
            if "\\" in path or "\x00" in path:
                continue
            target = normpath(path if path.startswith("/") else base + path)
            check_asset(target, source, line, href, errors, redirects, urljoin(base, url.path), planned)
        for line, href in parser.links:
            try:
                url = urlsplit(href.strip())
            except ValueError:
                continue
            if url.scheme not in ("", "http", "https") or (url.netloc and url.netloc.lower() != host):
                continue
            fragment = unquote(url.fragment.split(":~:", 1)[0])
            if not url.path and not url.netloc:
                if fragment and fragment.lower() != "top" and fragment not in parser.targets:
                    errors.append(f"{source.relative_to(ROOT)}:{line}: {href} (missing fragment target)")
                continue
            path = unquote(url.path or "/")
            if "\\" in path or "\x00" in path:
                continue
            resolved = urlsplit(urljoin(base, url.path or "/")).path
            target = normpath(unquote(resolved))
            actual = target + "/" if resolved.endswith("/") and target != "/" else target
            location = f"{source.relative_to(ROOT)}:{line}: {href}"
            if check_asset(target, source, line, href, errors, redirects, resolved, planned):
                continue
            route = target.lstrip("/") or "."
            if route == "index.html" or route.endswith("/index.html"):
                route = route[:-11] or "."
            elif route.endswith(".html"):
                route = route[:-5] or "."
            if route not in routes:
                if target.endswith(".html") or not Path(route).suffix:
                    errors.append(f"{location} (missing HTML page)")
                continue
            preferred = routes[route]
            if actual != unquote(preferred):
                suggestion = urlunsplit(("", "", preferred, url.query, url.fragment))
                errors.append(f"{location} (noncanonical page path; use {suggestion})")
            if fragment and fragment.lower() != "top" and fragment not in targets[route]:
                errors.append(f"{location} (missing fragment target)")
    check_css_assets(errors, redirects, planned, host)
    if errors:
        print(f"Warning: {len(errors)} local reference issue(s) (build continues):\n" + "\n".join(errors))


class SitemapParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.noindex = False
        self.canonical = None
        self.in_head = False
        self.lastmod_dates = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == "head":
            self.in_head = True
        attributes = dict(attrs)
        if tag == "meta":
            name = (attributes.get("name") or "").lower()
            if name in {"robots", "googlebot"}:
                directives = (attributes.get("content") or "").lower().split(",")
                if any(directive.strip() in {"noindex", "none"} for directive in directives):
                    self.noindex = True
            if self.in_head and name == "last-modified":
                self.lastmod_dates.append(attributes.get("content") or "")
        if tag == "link" and "canonical" in (attributes.get("rel") or "").lower().split():
            self.canonical = attributes.get("href")

    def handle_endtag(self, tag):
        if tag.lower() == "head":
            self.in_head = False


def read_standalone_lastmod(source):
    parser = SitemapParser()
    parser.feed(source.read_text(encoding="utf-8"))

    if len(parser.lastmod_dates) > 1:
        raise ValueError(f"{source.relative_to(ROOT)}: duplicate last-modified meta tags")
    if not parser.lastmod_dates:
        return None

    lastmod = parser.lastmod_dates[0]
    try:
        if date.fromisoformat(lastmod).isoformat() != lastmod:
            raise ValueError()
    except ValueError:
        raise ValueError(f"{source.relative_to(ROOT)}: last-modified must be a valid YYYY-MM-DD date") from None
    return lastmod


def write_sitemap(output, site, sources, rendered_pages, lastmod_overrides, redirects, asset_pages):
    if not site["url"]:
        return

    pages = {}
    if any(rule.status == "200" and rule.target for rule in redirects.rules.values()):
        pages = {published_path(page): page for page in sources + asset_pages}
    entries = []
    missing_dates = 0
    for source in sources:
        if source.relative_to(ROOT) == Path("404.html"):
            continue
        url = published_url(source, site)
        rule = redirects.match(urlsplit(url).path)
        effective = source
        if rule:
            if rule.status != "200":
                continue
            if rule.target:
                # A fixed proxy serves the target directly. Only clean HTML paths
                # are eligible, since HTML aliases redirect the browser again.
                effective = pages.get(rule.target)
                if effective is None or effective == ROOT / "404.html":
                    continue
        parser = SitemapParser()
        parser.feed(rendered_pages.get(effective) or effective.read_text(encoding="utf-8"))
        if parser.noindex or (parser.canonical and parser.canonical != url):
            continue
        lastmod = lastmod_overrides.get(effective)
        entry = f"  <url>\n    <loc>{escape_html(url, quote=True)}</loc>"
        if lastmod:
            entry += f"\n    <lastmod>{lastmod}</lastmod>"
        else:
            missing_dates += 1
        entries.append(entry + "\n  </url>")

    xml = '<?xml version="1.0" encoding="UTF-8"?>\n'
    xml += '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    xml += "\n".join(entries) + ("\n" if entries else "") + "</urlset>\n"
    (output / site["sitemap_filename"]).write_text(xml, encoding="utf-8")
    print(f"Generated {site['sitemap_filename']} with {len(entries)} URL(s)")
    if missing_dates:
        print(f"Note: <lastmod> omitted for {missing_dates} URL(s) without an explicit date")


def main():
    site = load_site()
    site["year"] = str(datetime.now(timezone.utc).year)
    sources = html_sources()
    check_conflicts(sources)
    rendered_pages = {}
    lastmod_overrides = {}
    for source in sources:
        page = render_page(source, site)
        if page is not None:
            rendered, lastmod = page
            rendered_pages[source] = rendered
            if lastmod:
                lastmod_overrides[source] = lastmod
        else:
            lastmod = read_standalone_lastmod(source)
            if lastmod:
                lastmod_overrides[source] = lastmod
    redirects = Redirects()
    asset_pages = asset_html_sources()
    check_internal_links(sources, rendered_pages, site, redirects, asset_pages)

    check_output()
    with TemporaryDirectory(prefix=".build-", dir=ROOT) as directory:
        staging = Path(directory) / "public"
        staging.mkdir()
        build_output(staging, site, sources, rendered_pages, lastmod_overrides, redirects, asset_pages)
        replace_output(staging)

    print("Static files copied to public/")


def build_output(output, site, sources, rendered_pages, lastmod_overrides, redirects, asset_pages):
    for name in STATIC_FILES:
        source = ROOT / name
        if source.is_file():
            copy2(source, output / name)

    for source in ROOT.iterdir():
        if (
            source.is_file()
            and source.name not in STATIC_FILES
            and source.suffix.lower() in ROOT_ASSET_EXTENSIONS
            and not unpublished_filename(source.name)
        ):
            copy2(source, output / source.name)

    for source in sources:
        destination = output / source.relative_to(ROOT)
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source in rendered_pages:
            destination.write_text(rendered_pages[source], encoding="utf-8")
        else:
            copy2(source, destination)

    assets = ROOT / "assets"
    if assets.is_dir():
        copytree(assets, output / "assets", ignore=ignored_asset_files, dirs_exist_ok=True)

    write_sitemap(output, site, sources, rendered_pages, lastmod_overrides, redirects, asset_pages)
    check_redirects(output, sources + asset_pages, redirects)


def check_output():
    if OUTPUT.is_symlink() or (OUTPUT.exists() and not OUTPUT.is_dir()):
        raise RuntimeError("Refusing to replace a symlink or non-directory at public/")


def replace_output(staging):
    check_output()
    if not OUTPUT.exists():
        staging.rename(OUTPUT)
        return

    # Keep the backup outside automatic cleanup in case restoration fails.
    backup = Path(mkdtemp(prefix=".backup-", dir=ROOT))
    previous = backup / "public"
    try:
        OUTPUT.rename(previous)
        staging.rename(OUTPUT)
    except (OSError, KeyboardInterrupt):
        if not previous.exists():
            backup.rmdir()
            raise
        if OUTPUT.exists() or OUTPUT.is_symlink():
            print(f"Warning: public/ is occupied. Previous build saved at {previous}")
            raise
        try:
            previous.rename(OUTPUT)
        except OSError as exc:
            raise RuntimeError(f"Could not restore public/. Previous build saved at {previous}") from exc
        backup.rmdir()
        raise

    try:
        rmtree(backup)
    except OSError as exc:
        print(f"Warning: Build installed, but could not remove backup {backup} ({exc})")


if __name__ == "__main__":
    main()
