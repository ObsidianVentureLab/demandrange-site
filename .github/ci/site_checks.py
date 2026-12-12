"""Output-only checks for the built Demand Range site (this repo holds built output only).

    python -B .github/ci/site_checks.py [--baseline-ref REF | --baseline-sitemap FILE] [site-root]
                                                                        (default: repo root)

Stdlib only, read-only. Exit 1 on any failure. Checks:
  1. HTML: every page parses, starts with <!doctype html>, has <html lang>, exactly one
     <title>, at most one canonical, no duplicate id attributes.
  2. Internal links: every href/src that points inside the site (relative, root-relative or
     https://demandrange.com/...) resolves to a file in the output, using clean-URL mapping
     ('about' -> about.html, '/' -> index.html), and any #fragment exists as an id/name on the
     target page. Links to the retired redirect stubs are failures.
  3. sitemap.xml / llms.txt / robots.txt: every sitemap <loc> and every demandrange.com link in
     llms.txt resolves; the sitemap lists exactly the indexable pages (no noindex pages, no stubs,
     no 404); canonical of each sitemap page equals its <loc>; robots.txt points at the sitemap.
  4. Brand: no 'Demand.Range' variants (DemandRange, Demand-Range, Demand.Range, Demand_Range)
     in any text file or .xlsx member.
  5. Retired stubs: the 3 meta-refresh stub files exist, are noindex and point at their targets.
  6. Served-surface guard: outside .github/ no tooling files (.py/.yml/.yaml/.md/.sh/.ipynb)
     and no dot-directories other than .well-known (GitHub Pages serves dot-dirs; only .git
     and .github are excluded from the deployed site).
  7. Structured data: every <script type="application/ld+json"> block parses as JSON, and every
     node typed schema.org Dataset, at any depth (including nested isBasedOn items), has a
     description of 50-5000 characters, a license and a creator (Google Dataset rich-result
     required/recommended fields; GSC flags nested Datasets that lack them).
  8. Licence attribution: a page that says it reuses material under the Open Government Licence
     links to the licence (OGL v3.0 asks for a link where possible); a page carrying the data.gov.ie
     "Contains Irish Public Sector Data" statement links to data.gov.ie's licence page
     (/pages/opendatalicence) and the CC BY 4.0 licence; and every served CSV that a README.csv
     note accompanies (<name>-README.csv) still exists, so the credit travels with the download.
F15 ([data-f15] = 0, no F15-REVIEW-LINE) is checked separately by qa_post.py (strict, bs4).

The SEO and accessibility checks always run; they are not opt-in. --strict-seo is accepted only
so older invocations keep working. They enforce social metadata, dates and FAQ schema on
indexable pages, plus footer headings, table accessibility and a 2,500-opening-tag limit on all
HTML pages.

Date semantics (date policy in .github/docs/CHANGELOG.md):
  - dateModified on the page node (WebPage, TechArticle, ...) is the date of the last significant
    revision of the page's visible content. A page has exactly one, and its sitemap <lastmod>
    equals it. Dataset nodes keep their own dataset-specific dates and are not compared.
  - the #content-byline <time> is the "Last reviewed" (source-check) date. It may be older than
    dateModified, never later. datePublished may not be later than dateModified.
  - no page date or <lastmod> may be in the future (one day of time-zone slack).
  - with --baseline-ref REF (a git ref such as origin/main) or --baseline-sitemap FILE, no
    <lastmod> may move backwards from the baseline sitemap's value for the same <loc>.
"""
import argparse
import json
import re
import sys
import zipfile
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit, unquote
import subprocess
from datetime import date as _date, timedelta
from xml.etree import ElementTree

SITE = 'https://demandrange.com'
STUBS = {
    'pumps-flow-control.html': 'markets',
    'irish-prtr-industrial-account-research.html': 'irish-environmental-register-evidence#prtr-returns',
    'campaign-activation.html': 'methodology#what-is-out-of-scope',
}
TEXT_EXT = {'.html', '.txt', '.csv', '.json', '.xml', '.css', '.svg', '.js', ''}
TOOLING_EXT = {'.py', '.yml', '.yaml', '.md', '.sh', '.ipynb'}
BRAND_BAD = re.compile(r'Demand(?:[._\-/\u00b7]|)Range|DEMAND(?:[._\-/\u00b7]|)RANGE')
SKIP_SCHEMES = ('mailto:', 'tel:', 'javascript:', 'data:')
LDJSON = re.compile(r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.S | re.I)
DATASET_DESC_LEN = (50, 5000)
SOCIAL_FIELDS = ('twitter:title', 'twitter:description', 'twitter:image:alt', 'og:image:alt')
DOM_LIMIT = 2500
VOID_TAGS = frozenset('area base br col embed hr img input link meta param source track wbr'.split())
TABLE_SCOPES = {'col', 'row', 'colgroup', 'rowgroup'}
FAQ_TYPES = {'FAQPage', 'https://schema.org/FAQPage', 'http://schema.org/FAQPage'}
_PAGE_BASE_TYPES = ('WebPage', 'AboutPage', 'ContactPage', 'CollectionPage', 'Article', 'TechArticle', 'NewsArticle', 'BlogPosting')
PAGE_DATE_TYPES = {p + t for t in _PAGE_BASE_TYPES for p in ('', 'https://schema.org/', 'http://schema.org/')}
ISO_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


def _valid_iso_date(value):
    if not isinstance(value, str) or not ISO_DATE_RE.match(value):
        return False
    try:
        _date.fromisoformat(value)
        return True
    except ValueError:
        return False


def _types(node):
    """The node's @type values as a set of strings. Non-string values (a JSON object, a number,
    or such items inside a list) are ignored rather than crashing the whole check."""
    t = node.get('@type')
    items = t if isinstance(t, list) else [t]
    return {i for i in items if isinstance(i, str)}


def _filled(v):
    return bool(v.strip()) if isinstance(v, str) else bool(v)


OGL_URL = 'nationalarchives.gov.uk/doc/open-government-licence/version/3'
DGI_STATEMENT = 'Contains Irish Public Sector Data'
DGI_LICENCE = 'data.gov.ie/pages/opendatalicence'
CC_BY_URL = 'creativecommons.org/licenses/by/4.0'
DGI_RETIRED = re.compile(r'href=["\']https?://data\.gov\.ie/(?:[a-z]{2}(?:_[A-Z]{2})?/)?licen[cs]e/?["\']', re.I)
OGL_MENTION = re.compile(r'Open\s+Government\s+Licen[cs]e')


def readme_orphans(files):
    """Served <name>-README.csv notes whose <name>.csv is not served."""
    return sorted(r for r in files if r.endswith('-README.csv') and r[:-len('-README.csv')] + '.csv' not in files)


def attribution_problems(html):
    """Licence-attribution problems in one page's HTML. Returns a list of strings."""
    problems = []
    if OGL_MENTION.search(html) and OGL_URL not in html:
        problems.append('mentions the Open Government Licence but does not link to it (' + OGL_URL + '/)')
    if DGI_STATEMENT in html:
        if DGI_LICENCE not in html:
            problems.append('carries the data.gov.ie statement but does not link ' + DGI_LICENCE)
        if CC_BY_URL not in html:
            problems.append('carries the data.gov.ie statement but does not link the CC BY 4.0 licence')
    if DGI_RETIRED.search(html):
        problems.append('links data.gov.ie/license; the licence page is ' + DGI_LICENCE)
    return problems


def _json_nodes(node, path):
    if isinstance(node, list):
        for i, item in enumerate(node):
            yield from _json_nodes(item, f'{path}[{i}]')
    elif isinstance(node, dict):
        yield node, path
        for key, value in node.items():
            yield from _json_nodes(value, f'{path}.{key}')


def _read_json_ld(blocks):
    nodes, problems = [], []
    for i, block in enumerate(blocks):
        try:
            data = json.loads(block)
        except ValueError as e:
            problems.append(f'ld+json block {i}: invalid JSON ({e})')
            continue
        nodes.extend(_json_nodes(data, f'ld[{i}]'))
    return nodes, problems


def _dataset_fields_problems(nodes):
    problems = []
    for node, path in nodes:
        if 'Dataset' not in _types(node):
            continue
        label = f'Dataset {node.get("@id") or node.get("name") or path!r}'
        desc = node.get('description')
        lo, hi = DATASET_DESC_LEN
        if not isinstance(desc, str) or not lo <= len(desc.strip()) <= hi:
            n = len(desc.strip()) if isinstance(desc, str) else 'missing'
            problems.append(f'{label} at {path}: description must be {lo}-{hi} chars (got {n})')
        for field in ('license', 'creator'):
            if not _filled(node.get(field)):
                problems.append(f'{label} at {path}: missing {field}')
    return problems


def dataset_problems(html):
    """Report unparseable JSON-LD and Dataset nodes missing description, license or creator."""
    nodes, parse_problems = _read_json_ld(LDJSON.findall(html))
    return parse_problems + _dataset_fields_problems(nodes)


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids, self.dup_ids, self.links = set(), set(), []
        self.titles = self.canonicals = 0
        self.canonical = self.lang = self.refresh = None
        self.noindex = False

    def handle_starttag(self, tag, attrs):
        a = {k: (v or '') for k, v in attrs}
        for key in ('id', 'name') if tag in ('a',) else ('id',):
            if a.get(key):
                if key == 'id' and a[key] in self.ids:
                    self.dup_ids.add(a[key])
                self.ids.add(a[key])
        if tag == 'html':
            self.lang = a.get('lang')
        elif tag == 'title':
            self.titles += 1
        elif tag == 'link' and 'canonical' in a.get('rel', '').split():
            self.canonicals += 1
            self.canonical = a.get('href')
        elif tag == 'meta':
            if a.get('name', '').lower() == 'robots' and 'noindex' in a.get('content', '').lower():
                self.noindex = True
            if a.get('http-equiv', '').lower() == 'refresh':
                self.refresh = a.get('content', '')
        for attr in ('href', 'src'):
            if a.get(attr) and not (tag == 'link' and 'canonical' in a.get('rel', '').split()):
                if not (tag == 'link' and a.get('rel') in ('preconnect', 'dns-prefetch')):
                    self.links.append(a[attr])


@dataclass
class Table:
    line: int
    has_aria_label: bool
    labelledby_ids: list
    caption_parts: list
    has_th: bool = False
    has_scoped_th: bool = False


@dataclass
class OpenElement:
    tag: str
    byline: bool
    table: Table | None = None
    text: list | None = None


class StrictPage(Page):
    CDATA_CONTENT_ELEMENTS = (*Page.CDATA_CONTENT_ELEMENTS, 'textarea', 'title')

    def __init__(self):
        super().__init__()
        self.tag_count = 0
        self.social_fields = set()
        self.byline_dates = []
        self.h2s = []
        self.footer_h2_lines = []
        self.tables = []
        self.json_ld = []
        self._open_elements = []

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        self.tag_count += 1
        a = {key: value or '' for key, value in attrs}
        if tag == 'meta' and a.get('content', '').strip():
            self.social_fields.update(a[attr].strip().lower() for attr in ('name', 'property') if attr in a)
        if tag in VOID_TAGS:
            return

        element = OpenElement(tag, a.get('id') == 'content-byline')
        if tag == 'time' and 'datetime' in a and any(parent.byline for parent in self._open_elements):
            self.byline_dates.append(a['datetime'])
        if tag == 'h2':
            element.text = []
            self.h2s.append(element.text)
            if any(parent.tag == 'footer' for parent in self._open_elements):
                self.footer_h2_lines.append(self.getpos()[0])
        elif tag == 'table':
            has_aria_label = bool(a.get('aria-label', '').strip())
            labelledby_ids = a.get('aria-labelledby', '').split()
            element.table = Table(self.getpos()[0], has_aria_label, labelledby_ids, [])
            self.tables.append(element.table)
        elif tag in ('caption', 'th'):
            table = next((parent.table for parent in reversed(self._open_elements) if parent.table), None)
            if table is not None:
                if tag == 'caption':
                    element.text = table.caption_parts
                else:
                    table.has_th = True
                    if a.get('scope', '').strip().lower() in TABLE_SCOPES:
                        table.has_scoped_th = True
        elif tag == 'script' and a.get('type', '').strip().lower() == 'application/ld+json':
            element.text = []
            self.json_ld.append(element.text)
        self._open_elements.append(element)

    def handle_endtag(self, tag):
        for i in range(len(self._open_elements) - 1, -1, -1):
            if self._open_elements[i].tag == tag:
                del self._open_elements[i:]
                break

    def handle_data(self, data):
        for element in reversed(self._open_elements):
            if element.text is not None:
                element.text.append(data)
                break
            if element.tag in self.CDATA_CONTENT_ELEMENTS:
                break


def _page_dates(nodes, field):
    return {node[field].strip() for node, _ in nodes
            if (_types(node) & PAGE_DATE_TYPES) and isinstance(node.get(field), str) and node[field].strip()}


def date_problems(page, nodes, lastmod, today=None):
    """Date semantics for an indexable page (see the module docstring)."""
    latest = (today or _date.today()) + timedelta(days=1)
    problems = []

    def future(label, value):
        if _date.fromisoformat(value) > latest:
            problems.append(f'{label} {value} is in the future')

    dates = _page_dates(nodes, 'dateModified')
    if not dates:
        problems.append('missing dateModified in JSON-LD')
    elif len(dates) > 1:
        problems.append(f'conflicting JSON-LD dateModified values {", ".join(sorted(dates))} (expected one)')
    for d in sorted(dates):
        if not _valid_iso_date(d):
            problems.append(f'invalid JSON-LD dateModified {d!r} (expected YYYY-MM-DD)')
        else:
            future('JSON-LD dateModified', d)
    modified = next(iter(dates)) if len(dates) == 1 and _valid_iso_date(next(iter(dates))) else None
    if not lastmod:
        problems.append('missing sitemap <lastmod>')
    elif not _valid_iso_date(lastmod):
        problems.append(f'invalid sitemap <lastmod> {lastmod!r} (expected YYYY-MM-DD)')
    elif dates and lastmod not in dates:
        problems.append(f'JSON-LD dateModified {", ".join(sorted(dates))} does not match sitemap <lastmod> {lastmod}')
    elif not dates:
        future('sitemap <lastmod>', lastmod)
    for d in sorted(_page_dates(nodes, 'datePublished')):
        if not _valid_iso_date(d):
            problems.append(f'invalid JSON-LD datePublished {d!r} (expected YYYY-MM-DD)')
        elif modified and d > modified:
            problems.append(f'JSON-LD datePublished {d} is later than dateModified {modified}')
        else:
            future('JSON-LD datePublished', d)
    for d in page.byline_dates:
        if not _valid_iso_date(d):
            problems.append(f'invalid #content-byline <time> datetime {d!r} (expected YYYY-MM-DD)')
        elif modified and d > modified:
            problems.append(f'#content-byline <time> datetime {d!r} (last reviewed) is later than '
                            f'the page dateModified {modified}')
        else:
            future('#content-byline <time> datetime', d)
    return problems


def sitemap_lastmods(xml):
    """{loc: lastmod} from sitemap XML text. Raises ElementTree.ParseError on invalid XML."""
    root = ElementTree.fromstring(xml)
    return {entry.findtext('{*}loc', '').strip(): entry.findtext('{*}lastmod', '').strip()
            for entry in root.findall('{*}url')}


def regression_problems(current, baseline):
    """<lastmod> values that moved backwards for a <loc> listed in both sitemaps."""
    problems = []
    for loc, new in sorted(current.items()):
        old = baseline.get(loc, '')
        if _valid_iso_date(old) and _valid_iso_date(new) and new < old:
            problems.append(f'sitemap.xml: <lastmod> for {loc} moved backwards from {old} (baseline) to {new}')
    return problems


def read_baseline(root, ref=None, path=None):
    """Baseline sitemap text from a file, or from `git show REF:sitemap.xml` run in the site root."""
    if path:
        return Path(path).read_text(encoding='utf-8')
    result = subprocess.run(['git', '-C', str(root), 'show', f'{ref}:sitemap.xml'],
                            capture_output=True, text=True, encoding='utf-8')
    if result.returncode:
        raise SystemExit(f'site_checks: cannot read baseline sitemap at {ref}: {result.stderr.strip()}')
    return result.stdout


def strict_seo_problems(page, nodes, indexable, lastmod, today=None):
    problems = [f'<h2> inside <footer> at line {line}' for line in page.footer_h2_lines]
    for table in page.tables:
        has_caption = bool(''.join(table.caption_parts).strip())
        has_labelledby = any(ref in page.ids for ref in table.labelledby_ids)
        if not (table.has_aria_label or has_caption or has_labelledby):
            problems.append(f'<table> at line {table.line} needs a <caption>, aria-label or aria-labelledby')
        if table.has_th and not table.has_scoped_th:
            problems.append(f'<table> at line {table.line} needs at least one <th> with a valid scope')
    if page.tag_count > DOM_LIMIT:
        problems.append(f'{page.tag_count:,} HTML opening tags exceed the {DOM_LIMIT:,} tag limit')
    if not indexable:
        return problems

    for field in SOCIAL_FIELDS:
        if field not in page.social_fields:
            problems.append(f'missing social metadata {field}')

    problems.extend(date_problems(page, nodes, lastmod, today))

    has_faq_heading = any('frequently asked questions' in ' '.join(''.join(parts).casefold().split())
                          for parts in page.h2s)
    if has_faq_heading and not any(_types(node) & FAQ_TYPES for node, _ in nodes):
        problems.append('<h2> contains "Frequently asked questions" but JSON-LD has no FAQPage node')
    return problems


def resolve(root, files, base_rel, url):
    """Return (target_rel or None, fragment) for an internal URL; ('EXTERNAL', None) otherwise."""
    if url.startswith(SKIP_SCHEMES):
        return 'EXTERNAL', None
    if url.startswith('#'):
        return base_rel, url[1:]
    parts = urlsplit(url)
    if parts.scheme or parts.netloc:
        if parts.netloc.lower() not in ('demandrange.com', 'www.demandrange.com'):
            return 'EXTERNAL', None
        path = parts.path or '/'
    else:
        path = parts.path
        if not path.startswith('/'):
            base_dir = base_rel.rsplit('/', 1)[0] + '/' if '/' in base_rel else ''
            path = '/' + base_dir + path
    path = unquote(path).lstrip('/')
    if path == '' or path.endswith('/'):
        path += 'index.html'
    for cand in (path, path + '.html'):
        if cand in files:
            return cand, parts.fragment or None
    return None, parts.fragment


def main(argv, today=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('site_root', nargs='?', default='.', help='site output directory')
    parser.add_argument('--strict-seo', action='store_true', help='compatibility flag (SEO and accessibility checks always run)')
    baseline = parser.add_mutually_exclusive_group()
    baseline.add_argument('--baseline-ref', help='git ref whose sitemap.xml no <lastmod> may move backwards from')
    baseline.add_argument('--baseline-sitemap', help='baseline sitemap.xml file (same rule as --baseline-ref)')
    args = parser.parse_args(argv[1:])
    if any(v is not None and not v.strip() for v in (args.baseline_ref, args.baseline_sitemap)):
        parser.error('baseline reference or path must not be empty')
    root = Path(args.site_root).resolve()
    fails = []
    files = {}
    for p in root.rglob('*'):
        rel = p.relative_to(root).as_posix()
        top = rel.split('/')[0]
        if top in ('.git', '.github') or not p.is_file():  # .git may be a dir or a file (worktree/submodule)
            continue
        files[rel] = p
    if 'index.html' not in files:
        raise SystemExit(f'site_checks: no index.html under {root}')

    # 6. served-surface guard
    for rel in files:
        top = rel.split('/')[0]
        if top.startswith('.') and top not in ('.well-known', '.nojekyll'):
            fails.append(f'{rel}: dot-path outside .github/ would be publicly served')
        if Path(rel).suffix.lower() in TOOLING_EXT:
            fails.append(f'{rel}: tooling file outside .github/ would be publicly served')

    # 1. parse pages
    pages = {}
    for rel in sorted(r for r in files if r.endswith('.html')):
        text = files[rel].read_text(encoding='utf-8')
        pg = StrictPage()
        try:
            pg.feed(text)
            pg.close()
        except Exception as e:  # html.parser is lenient; this is a hard parse error
            fails.append(f'{rel}: parse error {e}')
            continue
        pages[rel] = (pg, text)
        if not text.lstrip().lower().startswith('<!doctype html>'):
            fails.append(f'{rel}: missing <!doctype html>')
        if not pg.lang:
            fails.append(f'{rel}: <html> has no lang')
        if pg.titles != 1:
            fails.append(f'{rel}: {pg.titles} <title> elements (must be 1)')
        if pg.canonicals > 1:
            fails.append(f'{rel}: {pg.canonicals} canonical links')
        if pg.dup_ids:
            fails.append(f'{rel}: duplicate ids {sorted(pg.dup_ids)[:5]}')

    # 2. internal links + fragments
    nlinks = 0
    for rel, (pg, _) in pages.items():
        for url in pg.links:
            target, frag = resolve(root, files, rel, url)
            if target == 'EXTERNAL':
                continue
            nlinks += 1
            if target is None:
                fails.append(f'{rel}: broken internal link {url!r}')
            elif target in STUBS and rel not in STUBS:
                fails.append(f'{rel}: links to retired redirect stub {url!r}')
            elif frag and target.endswith('.html') and frag not in pages[target][0].ids:
                fails.append(f'{rel}: missing fragment {url!r} (no id {frag!r} in {target})')

    # 5. stubs
    for stub, dest in STUBS.items():
        if stub not in pages:
            fails.append(f'{stub}: retired redirect stub missing from output')
            continue
        pg = pages[stub][0]
        if not pg.noindex:
            fails.append(f'{stub}: stub is not noindex')
        m = re.search(r'url=(\S+)', pg.refresh or '')
        if not m or m.group(1).strip('\'"') != dest:
            fails.append(f'{stub}: meta refresh {pg.refresh!r} != url={dest}')

    # 3. sitemap / llms / robots
    sm = files.get('sitemap.xml')
    sitemap = sm.read_text(encoding='utf-8') if sm else ''
    locs = re.findall(r'<loc>([^<]+)</loc>', sitemap)
    if not locs:
        fails.append('sitemap.xml: missing or empty')
    in_sitemap = set()
    for loc in locs:
        target, _ = resolve(root, files, 'index.html', loc)
        if target in (None, 'EXTERNAL'):
            fails.append(f'sitemap.xml: <loc> {loc} does not resolve to a page')
            continue
        in_sitemap.add(target)
        pg = pages.get(target, (None,))[0]
        if pg and pg.noindex:
            fails.append(f'sitemap.xml: lists noindex page {target}')
        if pg and pg.canonical and pg.canonical != loc:
            fails.append(f'{target}: canonical {pg.canonical} != sitemap <loc> {loc}')
    if len(in_sitemap) != len(locs):
        fails.append('sitemap.xml: duplicate <loc> entries')
    indexable = {r for r, (pg, _) in pages.items() if not pg.noindex and r != '404.html'}
    for r in sorted(indexable - in_sitemap):
        fails.append(f'sitemap.xml: indexable page {r} not listed')
    llms = files.get('llms.txt')
    if not llms:
        fails.append('llms.txt: missing')
    else:
        for url in re.findall(r'https://(?:www\.)?demandrange\.com[^\s)\]>"\']*', llms.read_text(encoding='utf-8')):
            url = url.rstrip('.,;:')
            target, _ = resolve(root, files, 'index.html', url)
            if target is None:
                fails.append(f'llms.txt: {url} does not resolve')
            elif target in STUBS:
                fails.append(f'llms.txt: {url} points at a retired stub')
    rb = files.get('robots.txt')
    if not rb or f'Sitemap: {SITE}/sitemap.xml' not in rb.read_text(encoding='utf-8'):
        fails.append('robots.txt: missing or no Sitemap line')

    lastmods = {}
    if sitemap:
        try:
            sitemap_root = ElementTree.fromstring(sitemap)
        except ElementTree.ParseError as e:
            fails.append(f'sitemap.xml: invalid XML ({e})')
        else:
            for entry in sitemap_root.findall('{*}url'):
                loc = entry.findtext('{*}loc', '').strip()
                target, _ = resolve(root, files, 'index.html', loc)
                lastmod = entry.findtext('{*}lastmod', '').strip()
                if loc and target in indexable:
                    lastmods[target] = lastmod
            if args.baseline_ref or args.baseline_sitemap:
                try:
                    base = sitemap_lastmods(read_baseline(root, args.baseline_ref, args.baseline_sitemap))
                except ElementTree.ParseError as e:
                    fails.append(f'baseline sitemap.xml: invalid XML ({e})')
                else:
                    fails.extend(regression_problems(sitemap_lastmods(sitemap), base))

    # 7. structured data and per-page SEO and accessibility checks
    for rel, (pg, _) in pages.items():
        nodes, problems = _read_json_ld(''.join(parts) for parts in pg.json_ld)
        problems.extend(_dataset_fields_problems(nodes))
        problems.extend(strict_seo_problems(pg, nodes, rel in indexable, lastmods.get(rel), today))
        for problem in problems:
            fails.append(f'{rel}: {problem}')

    # 8. licence attribution
    for rel, (_, text) in pages.items():
        for problem in attribution_problems(text):
            fails.append(f'{rel}: {problem}')
    for rel in readme_orphans(files):
        fails.append(f'{rel}: README note for a CSV that is not served')

    # 4. brand over text files and xlsx members
    scanned = 0
    for rel, p in sorted(files.items()):
        ext = p.suffix.lower()
        blobs = []
        if ext in TEXT_EXT:
            blobs.append((rel, p.read_text(encoding='utf-8', errors='replace')))
        elif ext == '.xlsx':
            with zipfile.ZipFile(p) as z:
                for n in z.namelist():
                    blobs.append((f'{rel}!{n}', z.read(n).decode('utf-8', 'replace')))
        for name, text in blobs:
            scanned += 1
            for m in sorted(set(BRAND_BAD.findall(text))):
                fails.append(f'{name}: brand variant {m!r} (must be "Demand Range")')

    for f in fails:
        print('FAIL:', f)
    status = 'FAIL' if fails else 'PASS'
    print(f'site_checks {status}: {len(files)} files, {len(pages)} HTML pages, {nlinks} internal '
          f'links, {len(locs)} sitemap URLs, {scanned} text blobs scanned, {len(fails)} failure(s)')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
