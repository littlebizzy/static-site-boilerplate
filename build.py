#!/usr/bin/env python3
"""Copy or assemble static pages into the Cloudflare deployment directory."""

from datetime import date
from html import escape as escape_html
from html.parser import HTMLParser
from json import loads
from pathlib import Path
from posixpath import normpath
from re import compile, escape, finditer, search
from shutil import copy2, copytree, rmtree
from tempfile import TemporaryDirectory, mkdtemp
from urllib.parse import quote, unquote, urlsplit, urljoin, urlunsplit


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "public"
STATIC_FILES = ("_headers", "_redirects", "robots.txt")
UNPUBLISHED_FOLDERS = {"drafts", "templates"}
EXCLUDED_DIRS = {"assets", "docs", "public"} | UNPUBLISHED_FOLDERS
ROOT_ASSET_EXTENSIONS = {".ico", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".webmanifest", ".xml", ".txt", ".pdf", ".css", ".js"}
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
    for key in ("name", "description"):
        replacement = site[key]
        if html:
            replacement = escape_html(replacement, quote=True)
        value = value.replace("{{ site_" + key + " }}", replacement)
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


def published_url(source, site):
    route = route_for(source)
    path = "/" if route == "." else "/" + route + ("/" if source.name == "index.html" else "")
    return site["url"].rstrip("/") + quote(path, safe="/")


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
        if tag.lower() == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append((self.getpos()[0], href))
        attributes = dict(attrs)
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
        if tag.lower() == "link" and attributes.get("href") and any(
            item in attributes.get("rel", "").lower().split() for item in ("stylesheet", "icon", "preload", "modulepreload", "manifest")
        ):
            self.assets.append((self.getpos()[0], attributes["href"]))


def redirect_rules(warn=False):
    """Read local redirects and proxies. Report unsupported syntax once per build."""
    redirects = ROOT / "_redirects"
    if not redirects.is_file():
        return
    for line, text in enumerate(redirects.read_text(encoding="utf-8").splitlines(), 1):
        fields = text.split()
        if not fields or fields[0].startswith("#"):
            continue
        if len(fields) not in (2, 3):
            if warn:
                print(f"Warning: _redirects:{line}: expected source destination [status], ignoring rule")
            continue
        source, destination = fields[:2]
        status = fields[2] if len(fields) == 3 else "302"
        if not source.startswith("/") or source.startswith("//"):
            continue
        if source.count("*") > 1:
            if warn:
                print(f"Warning: _redirects:{line}: multiple splats in source, ignoring rule")
            continue
        if status == "200":
            if not destination.startswith("/") or destination.startswith("//"):
                if warn:
                    print(f"Warning: _redirects:{line}: proxy destination must be local, ignoring rule")
                continue
        elif status not in {"301", "302", "303", "307", "308"}:
            if warn:
                print(f"Warning: _redirects:{line}: unsupported status or condition, ignoring rule")
            continue
        yield line, source, destination, status


def redirect_sources():
    patterns = []
    for _, source, _, status in redirect_rules():
        if source.endswith("/*"):
            patterns.append((compile(escape(source[:-1]) + ".*"), status))
        elif "*" not in source and ":" not in source:
            patterns.append((compile(escape(source)), status))
    return patterns


def redirect_status(path, patterns):
    for pattern, status in patterns:
        if pattern.fullmatch(path):
            return status
    return None


def fixed_redirect_path(destination):
    """Only compare literal root-relative paths, without queries or fragments."""
    path = destination.split("#", 1)[0].split("?", 1)[0]
    if path.startswith("/") and not path.startswith("//") and "*" not in path and ":" not in path:
        return path
    return None


def html_redirects(sources):
    """Map HTML aliases to the next path under auto-trailing-slash."""
    aliases = {}
    for source in sources:
        route = route_for(source)
        if route == ".":
            aliases["/index"] = aliases["/index.html"] = "/"
            continue
        path = "/" + route
        aliases[path + ".html"] = path
        aliases[path + "/index"] = aliases[path + "/index.html"] = path
        if source.name == "index.html":
            aliases[path] = path + "/"
        else:
            aliases[path + "/"] = path
    return aliases


def check_redirects(output, sources):
    rules = {}
    dynamic = []
    for line, source, destination, status in redirect_rules(warn=True):
        if source in rules:
            print(f"Warning: _redirects:{line}: duplicate redirect source {source} (first on line {rules[source][0]})")
            continue
        # Proxies accept incoming links but do not start a redirect hop.
        target = None if status == "200" else fixed_redirect_path(destination)
        rules[source] = (line, target)
        if "*" in source or ":" in source:
            # Avoid guessing which rule wins where a dynamic source could match.
            parts = []
            start = 0
            for token in finditer(r"\*|:[A-Za-z]\w*", source):
                parts.append(escape(source[start:token.start()]))
                parts.append(".*" if token.group() == "*" else "[^/]+")
                start = token.end()
            parts.append(escape(source[start:]))
            dynamic.append((line, compile("".join(parts))))

    if not rules:
        return

    def matches_dynamic(path):
        # An exact rule takes precedence over later wildcard and placeholder rules.
        for number, pattern in dynamic:
            if path in rules and number >= rules[path][0]:
                break
            if pattern.fullmatch(path):
                return True
        return False

    paths = {
        "/" + path.relative_to(output).as_posix()
        for path in output.rglob("*")
        if path.is_file() and path.name not in {"_headers", "_redirects"}
    }
    aliases = html_redirects(sources)
    paths.update(aliases)
    paths.update(aliases.values())

    for source, (line, target) in rules.items():
        if target is None or matches_dynamic(source) or matches_dynamic(target):
            continue
        prefix = f"Warning: _redirects:{line}:"
        if target not in rules:
            path = unquote(target)
            if path in aliases:
                # A folder alias can take two hops, e.g. /docs.html -> /docs -> /docs/.
                next_path = aliases[path]
                if next_path in aliases and next_path not in rules and not matches_dynamic(next_path):
                    next_path = aliases[next_path]
                if next_path == unquote(source):
                    print(f"{prefix} automatic HTML redirect loop: {target} redirects back to {source}")
                else:
                    print(f"{prefix} noncanonical HTML destination {target} for {source}, redirects to {quote(next_path)}")
            elif path not in paths:
                print(f"{prefix} missing local destination {target} for {source}")
            continue
        if "*" in source or ":" in source:
            continue
        next_line, final = rules[target]
        if target == source:
            print(f"{prefix} direct redirect loop at {source}")
        elif final == source:
            if line < next_line:
                print(f"{prefix} two-rule redirect loop {source} -> {target} -> {source} (line {next_line})")
        elif final and final not in rules and not matches_dynamic(final) and unquote(final) in paths:
            print(f"{prefix} redirect chain {source} -> {target} -> {final} (line {next_line})")


def check_asset(target, source, line, href, errors):
    """Check a deployed /assets/ path; return whether it is an asset reference."""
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


def check_css_assets(errors):
    """Check simple CSS url() references relative to each stylesheet."""
    assets = ROOT / "assets"
    if not assets.is_dir():
        return
    for source in sorted(assets.rglob("*.css")):
        if unpublished_path(source.relative_to(assets)):
            continue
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
            if url.scheme or url.netloc or not url.path:
                continue
            path = unquote(url.path)
            if "\\" in path or "\x00" in path:
                continue
            base = "/" + source.relative_to(ROOT).parent.as_posix() + "/"
            target = normpath(path if path.startswith("/") else base + path)
            line = css.count("\n", 0, match.start()) + 1
            check_asset(target, source, line, href, errors)


def check_internal_links(sources, rendered_pages, site):
    routes = {route_for(source): urlsplit(published_url(source, site)).path for source in sources}
    host = urlsplit(site['url']).netloc.lower()
    redirects = redirect_sources()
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
            if url.scheme or url.netloc or not url.path:
                continue
            path = unquote(url.path)
            if "\\" in path or "\x00" in path:
                continue
            target = normpath(path if path.startswith("/") else base + path)
            check_asset(target, source, line, href, errors)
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
            status = redirect_status(actual, redirects)
            if status == "200" or check_asset(target, source, line, href, errors):
                continue
            if status:
                errors.append(f"{location} (redirect source; link directly to the final destination)")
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
    check_css_assets(errors)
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
                if any(directive.strip() == "noindex" for directive in directives):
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


def write_sitemap(output, site, sources, rendered_pages, lastmod_overrides):
    if not site["url"]:
        return

    redirects = redirect_sources()
    entries = []
    missing_dates = 0
    for source in sources:
        if source.relative_to(ROOT) == Path("404.html"):
            continue
        url = published_url(source, site)
        if redirect_status(urlsplit(url).path, redirects) not in (None, "200"):
            continue
        parser = SitemapParser()
        parser.feed(rendered_pages.get(source) or source.read_text(encoding="utf-8"))
        if parser.noindex or (parser.canonical and parser.canonical != url):
            continue
        lastmod = lastmod_overrides.get(source)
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
    check_internal_links(sources, rendered_pages, site)

    check_output()
    with TemporaryDirectory(prefix=".build-", dir=ROOT) as directory:
        staging = Path(directory) / "public"
        staging.mkdir()
        build_output(staging, site, sources, rendered_pages, lastmod_overrides)
        replace_output(staging)

    print("Static files copied to public/")


def build_output(output, site, sources, rendered_pages, lastmod_overrides):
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

    write_sitemap(output, site, sources, rendered_pages, lastmod_overrides)
    check_redirects(output, sources)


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
