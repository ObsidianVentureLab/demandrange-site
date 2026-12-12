"""Tests for the EU manufacturing enterprises page's row and caption links.

    python -B .github/ci/test_enterprise_links.py

The page (eu-industrial-enterprises-by-country.html) is small on first load: it ships the EU-27
table and one closed <details> per member state, and enterprise-tables.js builds a state's table
from the published CSV when it is opened or linked to. These tests pin what that must preserve:

  * every one of the 868 row ids and 28 caption ids that the earlier full-page tables had still
    exists, and nothing on the page carries a duplicate id;
  * the rows are identical, cell for cell (numbers, "(E)", flags text, the Finland footnote), to
    the earlier tables. The digests below were taken from main at 80e8077, before the tables were
    cut; a Python reference renderer, the static EU-27 table and the browser renderer all have to
    reproduce them. If the CSV is corrected on purpose, update the digests and say why;
  * links from other pages into this one resolve, to a static id for no-script readers;
  * with Chrome and Node 22+ available (skipped, with a notice, otherwise) a real browser opens
    representative links, follows back/forward, and survives a failed CSV request.

Stdlib only. Needs `node` for the renderer tests and a Chrome/Chromium/Edge for the browser tests.
"""
import csv
import hashlib
import html
import http.server
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
from html.parser import HTMLParser
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PAGE = REPO / 'eu-industrial-enterprises-by-country.html'
CSV_NAME = 'eu-industrial-enterprises-by-country-nace-2024.csv'
JS_NAME = 'enterprise-tables.js'

# SHA-256 over the sorted <tr id=...>...</tr> / <caption id=...>...</caption> strings of main at 80e8077.
MAIN_ROWS_SHA256 = '2952c6ef6c5cb8de2fc3b30a005cdae175818c07a3a17d0d49a4c4026d774133'
MAIN_CAPTIONS_SHA256 = '3b1b93c896d6424e8a84be17c22f8bef224df0ed82db5d9508bccb6913461666'

COLS = ['enterprises_total', 'enterprises_10_19_persons', 'enterprises_20_49_persons',
        'enterprises_50_249_persons', 'enterprises_250plus_persons', 'persons_employed',
        'net_turnover_eur_million', 'gross_investment_machinery_equipment_eur_million']
LABEL = {'enterprises_total': 'Total', 'enterprises_10_19_persons': '10–19',
         'enterprises_20_49_persons': '20–49', 'enterprises_50_249_persons': '50–249',
         'enterprises_250plus_persons': '250+', 'persons_employed': 'Persons employed',
         'net_turnover_eur_million': 'Turnover',
         'gross_investment_machinery_equipment_eur_million': 'Investment'}
HEADS = ['NACE Rev. 2 activity', 'Enterprises, total', '10–19', '20–49', '50–249', '250+',
         'Persons employed', 'Net turnover (EUR m)',
         'Machinery and equipment investment (EUR m)', 'Eurostat flags']


# ---- independent reference renderer (spec: the earlier full tables) --------------------------

def load_csv():
    with open(REPO / CSV_NAME, encoding='utf-8', newline='') as fh:
        return list(csv.DictReader(fh))


def slug(code):
    return 'eu27' if code == 'EU27_2020' else code.lower()


def fmt(v):
    if v == '':
        return ''
    neg = v.startswith('-')
    ip, _, dp = v.lstrip('-').partition('.')
    ip = re.sub(r'\B(?=(\d{3})+(?!\d))', ',', ip)
    return ('−' if neg else '') + ip + ('.' + dp if dp else '')


def flag_pairs(f):
    return [tuple(p.strip().split('=', 1)) for p in f.split(';') if p.strip()]


def flag_text(f):
    groups = {}
    for col, status in flag_pairs(f):
        groups.setdefault(status, []).append(LABEL[col])
    words = {'C': 'Confidential (not published by Eurostat)', 'e': 'Estimate'}
    return '; '.join(f'{words[s]}: {", ".join(groups[s])}' for s in ('C', 'e') if s in groups)


def esc(s):
    return html.escape(s, quote=False)


def row_html(r):
    est = {c for c, s in flag_pairs(r['eurostat_flags']) if s == 'e'}
    cells = ''
    for c in COLS:
        v = fmt(r[c]) + (' (E)' if c in est and r[c] != '' else '')
        if (r['country_code'], r['nace_r2_code'], c) == ('FI', 'C22', COLS[7]):
            v += '<sup><a href="#fn-fi-c22-investment" id="fn-fi-c22-investment-ref">1</a></sup>'
        cells += f'<td>{v}</td>'
    rid = f"{slug(r['country_code'])}-{r['nace_r2_code'].lower()}"
    return (f'<tr id="{rid}"><th scope="row">{esc(r["nace_r2_code"] + " " + r["nace_r2_activity"])}</th>'
            f'{cells}<td>{esc(flag_text(r["eurostat_flags"]))}</td></tr>')


def caption_html(rows):
    r = rows[0]
    who = 'EU-27 aggregate' if r['country_code'] == 'EU27_2020' else f"{r['country']} ({r['country_code']})"
    return (f'<caption id="caption-{slug(r["country_code"])}">'
            f'{esc(who)}: industrial enterprises by NACE activity and size band, 2024</caption>')


def table_html(rows):
    s = slug(rows[0]['country_code'])
    head = ''.join(f'<th scope="col">{h}</th>' for h in HEADS)
    body = ''.join(row_html(r) for r in rows)
    return (f'<div class="table-wrap" role="region" aria-labelledby="caption-{s}" tabindex="0">'
            f'<table class="eurostat-table">{caption_html(rows)}<thead><tr>{head}</tr></thead>'
            f'<tbody>{body}</tbody></table></div>')


def by_country(rows):
    out = {}
    for r in rows:
        out.setdefault(r['country_code'], []).append(r)
    return out


def digest(parts):
    return hashlib.sha256('\n'.join(sorted(parts)).encode('utf-8')).hexdigest()


# ---- static page ------------------------------------------------------------------------------

class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids = []
        self.tags = []   # (tag, attrs dict)
        self.links = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.tags.append((tag, a))
        if 'id' in a:
            self.ids.append(a['id'])
        if tag == 'a' and 'href' in a:
            self.links.append(a['href'])


def parse(text):
    p = Page()
    p.feed(text)
    return p


class RowAndCaptionIds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = PAGE.read_text(encoding='utf-8')
        cls.page = parse(cls.text)
        cls.rows = load_csv()
        cls.groups = by_country(cls.rows)
        cls.lazy_ids = ({row_id(r) for r in cls.rows if r['country_code'] != 'EU27_2020'}
                        | {f'caption-{slug(c)}' for c in cls.groups if c != 'EU27_2020'})

    def test_csv_shape_is_what_the_page_assumes(self):
        self.assertEqual(len(self.rows), 868)
        self.assertEqual(len(self.groups), 28)
        self.assertTrue(all(len(v) == 31 for v in self.groups.values()))

    def test_no_duplicate_ids_on_the_page(self):
        dup = sorted({i for i in self.page.ids if self.page.ids.count(i) > 1})
        self.assertEqual(dup, [])

    def test_reference_renderer_matches_the_earlier_full_tables(self):
        rows = [row_html(r) for r in self.rows]
        caps = [caption_html(v) for v in self.groups.values()]
        self.assertEqual(len(rows), 868)
        self.assertEqual(len(caps), 28)
        self.assertEqual(digest(rows), MAIN_ROWS_SHA256)
        self.assertEqual(digest(caps), MAIN_CAPTIONS_SHA256)

    def test_eu27_table_is_static_and_identical(self):
        expected = table_html(self.groups['EU27_2020'])
        self.assertEqual(self.text.count(expected), 1, 'static EU-27 table differs from the CSV rendering')
        for r in self.groups['EU27_2020']:
            self.assertIn(row_id(r), self.page.ids)
        self.assertIn('caption-eu27', self.page.ids)

    def test_lazy_ids_are_not_on_the_page_until_a_country_is_opened(self):
        self.assertEqual(len(self.lazy_ids), 27 * 31 + 27)
        self.assertEqual(sorted(self.lazy_ids & set(self.page.ids)), [])

    def test_historic_ids_have_no_other_owner_on_the_page(self):
        # country-xx must be the member-state headings (they were h3s on the earlier page), and
        # no table row or cell in the summary tables may reuse a historic row id.
        by_id = {a['id']: t for t, a in self.page.tags if 'id' in a}
        for c in self.groups:
            self.assertEqual(by_id.get(f'country-{slug(c)}'), 'h3', c)
        for i in self.page.ids:
            if re.fullmatch(r'[a-z0-9]+-[a-z]\d{0,2}', i) and i.split('-')[0] in {slug(c) for c in self.groups}:
                self.assertEqual(by_id[i], 'tr', i)

    def test_every_country_has_a_details_with_heading_and_panel(self):
        details = [a for t, a in self.page.tags if t == 'details' and 'data-country' in a]
        self.assertEqual([a['data-country'] for a in details],
                         [c for c in self.groups if c != 'EU27_2020'])
        names = {c: v[0]['country'] for c, v in self.groups.items()}
        for a in details:
            c = a['data-country']
            self.assertEqual(a['data-name'], names[c])
            self.assertIn(f'country-{c.lower()}', self.page.ids)
            self.assertIn(f'country-{c.lower()}-panel', self.page.ids)
            self.assertNotIn('open', a, 'member-state sections start closed')

    def test_script_csv_and_status_hooks_exist(self):
        scripts = [a['src'] for t, a in self.page.tags if t == 'script' and 'src' in a]
        self.assertIn('/enterprise-tables.js?v=202612', scripts)
        self.assertTrue((REPO / JS_NAME).is_file())
        browser = next(a for t, a in self.page.tags if a.get('id') == 'country-browser')
        self.assertEqual(browser['data-csv'], CSV_NAME)
        self.assertTrue((REPO / browser['data-csv']).is_file())
        status = next(a for t, a in self.page.tags if a.get('id') == 'country-status')
        self.assertEqual(status.get('role'), 'status')
        self.assertEqual(self.text.count('For offline access, filter the '), 27)

    def test_in_page_fragment_links_resolve_statically(self):
        ids = set(self.page.ids)
        missing = sorted({h for h in self.page.links if h.startswith('#') and len(h) > 1 and h[1:] not in ids})
        self.assertEqual(missing, [])

    def test_index_links_cover_every_country_and_sector(self):
        hrefs = set(self.page.links)
        for c in self.groups:
            self.assertIn(f'#country-{slug(c)}', hrefs)
        for r in self.groups['EU27_2020']:
            self.assertIn('#' + row_id(r), hrefs)

    def test_ireland_food_example_matches_its_row(self):
        ie = next(r for r in self.rows if (r['country_code'], r['nace_r2_code']) == ('IE', 'C10'))
        self.assertEqual((ie['enterprises_50_249_persons'], ie['enterprises_250plus_persons']), ('155', '52'))
        self.assertIn('155 + 52 = 207', self.text)
        link = next(a for t, a in self.page.tags if a.get('data-row') == 'ie-c10')
        self.assertEqual(link['href'], '#country-ie')  # valid without script; script retargets it to the row
        self.assertIn(link['data-row'], self.lazy_ids)

    def test_links_from_other_pages_resolve(self):
        static = set(self.page.ids)
        pat = re.compile(r'eu-industrial-enterprises-by-country(?:\.html)?#([A-Za-z0-9_-]+)')
        found = {}
        for p in sorted(REPO.glob('*.html')):
            if p == PAGE:
                continue
            for frag in pat.findall(p.read_text(encoding='utf-8')):
                found.setdefault(frag, []).append(p.name)
        bad = {f: n for f, n in found.items() if f not in static}
        self.assertEqual(bad, {}, 'links into the page that no static id answers (CI checks static ids)')


def row_id(r):
    return f"{slug(r['country_code'])}-{r['nace_r2_code'].lower()}"


# ---- the browser renderer, run under Node -----------------------------------------------------

NODE = shutil.which('node')


def node_json(code, *args):
    out = subprocess.run([NODE, '-e', code, '--', *args], capture_output=True, check=True, timeout=60)
    return json.loads(out.stdout.decode('utf-8'))


@unittest.skipUnless(NODE, 'node not found: renderer tests skipped')
class BrowserRenderer(unittest.TestCase):
    RENDER = r'''
    const fs = require('fs'), api = require(process.argv[1]);
    const g = api.groupByCountry(fs.readFileSync(process.argv[2], 'utf8'));
    const rows = [], caps = [], tables = {};
    for (const code of g.order) {
      const t = api.renderTable(g.byCountry[code]); tables[code] = t;
      for (const m of t.matchAll(/<tr id="[^"]+">.*?<\/tr>/gs)) rows.push(m[0]);
      caps.push(/<caption id="[^"]+">.*?<\/caption>/s.exec(t)[0]);
    }
    process.stdout.write(JSON.stringify({ order: g.order, rows, caps, tables }));
    '''

    @classmethod
    def setUpClass(cls):
        cls.out = node_json(cls.RENDER, str(REPO / JS_NAME), str(REPO / CSV_NAME))
        cls.groups = by_country(load_csv())

    def test_all_868_rows_and_28_captions_match_the_earlier_tables(self):
        self.assertEqual(len(self.out['rows']), 868)
        self.assertEqual(len(self.out['caps']), 28)
        self.assertEqual(digest(self.out['rows']), MAIN_ROWS_SHA256)
        self.assertEqual(digest(self.out['caps']), MAIN_CAPTIONS_SHA256)

    def test_every_table_equals_the_python_reference(self):
        for code, rows in self.groups.items():
            self.assertEqual(self.out['tables'][code], table_html(rows), code)

    def test_edge_cases(self):
        code = r'''
        const api = require(process.argv[1]);
        const csv = '\ufeffa,"b,c",d\r\n1,"x ""q"" y",\r\n\r\n2,z,w';
        const bad = (() => { try { api.groupByCountry('a,b\n1,2'); return 'no error'; } catch (e) { return e.message; } })();
        process.stdout.write(JSON.stringify({
          csv: api.parseCsv(csv),
          fmt: ['', '0', '999', '1000', '1234567.5', '-6.77', '-1000', '0.05'].map(api.fmt),
          flags: [api.flagText('enterprises_total=e; persons_employed=C; net_turnover_eur_million=e; enterprises_20_49_persons=C'),
                  api.flagText('persons_employed=x'), api.flagText('')],
          classify: ['ie-c10', 'caption-ie', 'country-ie', 'country-index', 'sector-index', 'eu27-c20', 'sources', 'source-1', 'nace-division-caption', 'xx-c10']
            .map(i => api.classify(i, { ie: true, fr: true })),
          bad
        }));
        '''
        r = node_json(code, str(REPO / JS_NAME))
        self.assertEqual(r['csv'], [['a', 'b,c', 'd'], ['1', 'x "q" y', ''], ['2', 'z', 'w']])
        self.assertEqual(r['fmt'], ['', '0', '999', '1,000', '1,234,567.5', '−6.77', '−1,000', '0.05'])
        self.assertEqual(r['flags'], ['Confidential (not published by Eurostat): Persons employed, 20–49; Estimate: Total, Turnover',
                                      'Flag x: Persons employed', ''])
        self.assertEqual(r['classify'], [
            {'slug': 'ie', 'kind': 'row'}, {'slug': 'ie', 'kind': 'caption'}, {'slug': 'ie', 'kind': 'country'},
            None, None, {'slug': 'eu27', 'kind': 'row'}, None, None, None, None])
        self.assertIn('CSV column missing', r['bad'])

    def test_footnote_id_is_not_duplicated_when_the_note_already_has_one(self):
        code = r'''
        const fs = require('fs'), api = require(process.argv[1]);
        const g = api.groupByCountry(fs.readFileSync(process.argv[2], 'utf8'));
        const fi = g.byCountry.FI.find(r => r.nace_r2_code === 'C22');
        process.stdout.write(JSON.stringify([api.renderRow(fi), api.renderRow(fi, { footnoteRefId: false })]));
        '''
        with_id, without = node_json(code, str(REPO / JS_NAME), str(REPO / CSV_NAME))
        self.assertIn('id="fn-fi-c22-investment-ref"', with_id)
        self.assertNotIn('id="fn-fi-c22-investment-ref"', without)
        self.assertEqual(with_id.replace(' id="fn-fi-c22-investment-ref"', ''), without)
        self.assertIn('id="fn-fi-c22-investment-ref"', PAGE.read_text(encoding='utf-8'))  # the page's own ref


# ---- a real browser ---------------------------------------------------------------------------

def find_chrome():
    cands = [os.environ.get('CHROME_BIN', '')]
    cands += [shutil.which(n) or '' for n in ('google-chrome', 'google-chrome-stable', 'chromium',
                                              'chromium-browser', 'chrome', 'msedge')]
    cands += [r'C:\Program Files\Google\Chrome\Application\chrome.exe',
              r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
              r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
              '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome']
    return next((c for c in cands if c and os.path.isfile(c)), None)


def node_has_websocket():
    if not NODE:
        return False
    r = subprocess.run([NODE, '-e', 'process.exit(typeof WebSocket === "function" ? 0 : 1)'], capture_output=True)
    return r.returncode == 0


class QuietServer(http.server.ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        pass  # Chrome drops idle connections; that is not a test failure


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=str(REPO), **k)

    def log_message(self, *a):
        pass

    def translate_path(self, path):
        path = path.split('?', 1)[0].split('#', 1)[0]
        if path != '/' and '.' not in path.rsplit('/', 1)[-1]:
            path += '.html'  # clean URLs, as on the live site
        return super().translate_path(path)


# Drives Chrome over the DevTools protocol (Node's global WebSocket). Prints JSON results.
CDP_SCRIPT = r'''
const [wsUrl, base] = process.argv.slice(1);
const ws = new WebSocket(wsUrl);
let id = 0; const pending = new Map();
ws.onmessage = ev => { const m = JSON.parse(ev.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); } };
const send = (method, params = {}) => new Promise(res => { const i = ++id; pending.set(i, res); ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async expr => { const r = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true }); if (r.result.exceptionDetails) throw new Error(JSON.stringify(r.result.exceptionDetails)); return r.result.result.value; };
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function until(expr, what, ms = 8000) {
  const end = Date.now() + ms; let last;
  while (Date.now() < end) { try { last = await ev(expr); if (last) return last; } catch (e) { last = String(e); } await sleep(50); }
  throw new Error('timeout waiting for ' + what + ' (last: ' + JSON.stringify(last) + ')');
}
async function open(hash) {
  await send('Page.navigate', { url: 'about:blank' }); await sleep(100);
  await send('Page.navigate', { url: base + '/eu-industrial-enterprises-by-country' + hash });
  await until('document.readyState === "complete" && !!window.DREnterpriseTables', 'page load');
}
const rowState = i => `(() => { const e = document.getElementById(${JSON.stringify(i)}); if (!e) return null; const r = e.getBoundingClientRect();
  return { tag: e.tagName, target: e.classList.contains('is-target'), focused: document.activeElement === e, top: Math.round(r.top), vh: innerHeight, text: e.textContent.slice(0, 60) }; })()`;
const noDupIds = `(() => { const ids = [...document.querySelectorAll('[id]')].map(e => e.id); return ids.length === new Set(ids).size; })()`;
const openCountries = `[...document.querySelectorAll('details[data-country]')].filter(d => d.open).map(d => d.dataset.country)`;
const visible = i => `(() => { const e = document.getElementById(${JSON.stringify(i)}); if (!e) return false; const r = e.getBoundingClientRect(); return r.top >= 0 && r.top < innerHeight; })()`;
const results = {};
(async () => {
  await new Promise(r => ws.onopen = r);
  await send('Page.enable'); await send('Runtime.enable'); await send('Network.enable');
  await send('Emulation.setDeviceMetricsOverride', { width: 1200, height: 800, deviceScaleFactor: 1, mobile: false });

  await open('#ie-c10');
  await until(visible('ie-c10'), 'ie-c10 in view');
  results.freshRow = { state: await ev(rowState('ie-c10')), open: await ev(openCountries), caption: await ev('!!document.getElementById("caption-ie")'),
    rows: await ev('document.querySelectorAll("#country-ie-panel tbody tr").length'), cells: await ev('[...document.querySelectorAll("#ie-c10 td")].map(t => t.textContent).slice(3, 5)'), dup: await ev(noDupIds) };

  await open('#caption-fi');
  await until(visible('caption-fi'), 'caption-fi in view');
  results.freshCaption = { open: await ev(openCountries), fi22: await ev('document.getElementById("fi-c22").lastElementChild.previousElementSibling.textContent'),
    refs: await ev('document.querySelectorAll("#fn-fi-c22-investment-ref").length'), dup: await ev(noDupIds) };

  await open('#country-it');
  await until('document.querySelectorAll("#country-it-panel tbody tr").length === 31', 'Italy rows');
  await until(visible('country-it'), 'Italy heading in view');
  results.freshCountry = { open: await ev(openCountries), inView: await ev(visible('country-it')), label: await ev('document.getElementById("country-it-panel").getAttribute("aria-busy")') };

  await open('#eu27-c20');
  await until(visible('eu27-c20'), 'eu27-c20 in view');
  results.staticRow = { state: await ev(rowState('eu27-c20')), open: await ev(openCountries), csvRequested: await ev('performance.getEntriesByType("resource").some(e => e.name.endsWith(".csv"))') };

  await open('#IE-C10');
  await until(visible('ie-c10'), 'upper-case id');
  results.upperCase = await ev(openCountries);

  await open('#ie-zz9');
  await until('document.getElementById("country-status").textContent.includes("no row")', 'missing row message');
  results.missingRow = await ev('document.getElementById("country-status").textContent');

  await open('#sources');
  await sleep(300);
  results.untouched = { open: await ev(openCountries), csvRequested: await ev('performance.getEntriesByType("resource").some(e => e.name.endsWith(".csv"))') };

  await open('#ie-c10');
  await until(visible('ie-c10'), 'ie-c10 again');
  await ev('location.hash = "#it-c25"');
  await until(visible('it-c25'), 'it-c25 in view');
  results.second = { open: await ev(openCountries), state: await ev(rowState('it-c25')), ieMark: await ev('document.getElementById("ie-c10").classList.contains("is-target")') };
  await ev('history.back()');
  await until(`location.hash === "#ie-c10" && ${visible('ie-c10')} && document.getElementById("ie-c10").classList.contains("is-target")`, 'back to ie-c10');
  results.back = { hash: await ev('location.hash'), itMark: await ev('document.getElementById("it-c25").classList.contains("is-target")'), open: await ev(openCountries) };
  await ev('history.forward()');
  await until(`location.hash === "#it-c25" && ${visible('it-c25')}`, 'forward to it-c25');
  results.forward = { hash: await ev('location.hash'), open: await ev(openCountries) };
  await ev('document.querySelector("#country-it-panel").parentElement.open = false');
  await ev('history.back()'); await ev('history.forward()');
  await until('document.getElementById("country-it").closest("details").open', 'reopened by history');
  results.reopened = true;

  await open('');
  await ev('document.querySelector("#country-de").click()');
  await until('document.querySelectorAll("#country-de-panel tbody tr").length === 31', 'Germany rows after click');
  results.click = { hash: await ev('location.hash'), open: await ev(openCountries), dup: await ev(noDupIds) };
  await ev('document.querySelector("#country-de").click()');
  await sleep(150);
  results.collapse = { open: await ev(openCountries), hash: await ev('location.hash') };

  await open('');
  await ev('document.querySelector("a[data-row]").click()');
  await until(visible('ie-c10'), 'ie-c10 from page link');
  results.pageLink = { hash: await ev('location.hash'), href: await ev('document.querySelector("a[data-row]").getAttribute("href")') };

  await open('');
  await ev('location.hash = "#country-ie"'); await sleep(200);
  await ev('document.querySelector("#country-ie").closest("details").open = false');
  await ev('document.querySelector("a[href=\\"#country-ie\\"]").click()');
  await until('document.getElementById("country-ie").closest("details").open', 'same-hash click reopens');
  results.sameHash = true;

  await send('Network.setBlockedURLs', { urls: ['*enterprises-by-country-nace-2024.csv'] });
  await open('#fr-c25');
  await until('!!document.querySelector("#country-fr-panel .country-retry")', 'error message with retry');
  await until('document.activeElement.matches("#country-fr-panel .country-retry") && document.activeElement.getBoundingClientRect().top < innerHeight && document.activeElement.getBoundingClientRect().top >= 0', 'retry button visible with focus');
  results.retryFocus = await ev('document.activeElement.matches("#country-fr-panel .country-retry")');
  results.failed = { text: await ev('document.getElementById("country-fr-panel").textContent'), status: await ev('document.getElementById("country-status").textContent'),
    link: await ev('document.querySelector("#country-fr-panel a[download]").getAttribute("href")'), busy: await ev('document.getElementById("country-fr-panel").getAttribute("aria-busy")') };
  await send('Network.setBlockedURLs', { urls: [] });
  await ev('document.querySelector("#country-fr-panel .country-retry").click()');
  await until('document.querySelectorAll("#country-fr-panel tbody tr").length === 31', 'retry works');
  await until(visible('fr-c25'), 'retried row in view');
  results.retryStatus = await ev('document.getElementById("country-status").textContent');
  results.retried = await ev(rowState('fr-c25'));

  process.stdout.write(JSON.stringify(results));
  process.exit(0);
})().catch(e => { process.stdout.write(JSON.stringify({ error: String(e && e.stack || e) })); process.exit(1); });
'''


if os.environ.get('REQUIRE_TABLE_BROWSER') == '1' and not (find_chrome() and node_has_websocket()):
    raise RuntimeError('Table navigation tests require Chrome and a Node runtime with WebSocket support')


@unittest.skipUnless(find_chrome() and node_has_websocket(),
                     'Chrome/Chromium/Edge and Node 22+ (global WebSocket) needed: browser tests skipped')
class RealBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = QuietServer(('127.0.0.1', 0), QuietHandler)
        cls.addClassCleanup(cls.server.server_close)
        cls.base = f'http://127.0.0.1:{cls.server.server_address[1]}'
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.server.shutdown)
        cls.profile = tempfile.mkdtemp(prefix='dr-chrome-')
        cls.addClassCleanup(shutil.rmtree, cls.profile, ignore_errors=True)
        log = tempfile.TemporaryFile()
        cls.addClassCleanup(log.close)
        cls.chrome = subprocess.Popen(
            [find_chrome(), '--headless=new', '--disable-dev-shm-usage', '--disable-gpu', '--no-first-run',
             '--remote-debugging-port=0', f'--user-data-dir={cls.profile}', '--disable-extensions', 'about:blank'],
            stdout=subprocess.DEVNULL, stderr=log)
        cls.addClassCleanup(cls.chrome.wait, timeout=10)
        cls.addClassCleanup(cls.chrome.kill)
        port_file = Path(cls.profile) / 'DevToolsActivePort'
        for _ in range(200):
            if cls.chrome.poll() is not None:
                log.seek(0)
                raise RuntimeError('Chrome exited during startup: ' + log.read(1400).decode(errors='replace'))
            if port_file.is_file() and len(port_file.read_text().split()) >= 2:
                break
            threading.Event().wait(0.1)
        else:
            raise RuntimeError('Chrome did not start')
        port = port_file.read_text().split()[0]
        import urllib.request
        req = urllib.request.Request(f'http://127.0.0.1:{port}/json/new?about:blank', method='PUT')
        with urllib.request.urlopen(req, timeout=10) as resp:
            ws_url = json.loads(resp.read())['webSocketDebuggerUrl']
        out = subprocess.run([NODE, '-e', CDP_SCRIPT, '--', ws_url, cls.base], capture_output=True, timeout=180)
        if out.returncode and not out.stdout:
            raise RuntimeError(out.stderr.decode('utf-8', errors='replace'))
        cls.results = json.loads(out.stdout.decode('utf-8') or '{}')
        if 'error' in cls.results:
            raise RuntimeError(cls.results['error'])

    def test_row_link_opens_country_and_scrolls_to_the_row(self):
        r = self.results['freshRow']
        self.assertEqual(r['open'], ['IE'])
        self.assertEqual((r['state']['tag'], r['state']['target'], r['state']['focused']), ('TR', True, True))
        self.assertTrue(0 <= r['state']['top'] < r['state']['vh'])
        self.assertIn('C10 Manufacture of food products', r['state']['text'])
        self.assertEqual(r['cells'], ['155', '52'])
        self.assertTrue(r['caption'])
        self.assertEqual(r['rows'], 31)
        self.assertTrue(r['dup'])

    def test_caption_link_and_footnote_without_duplicate_ids(self):
        r = self.results['freshCaption']
        self.assertEqual(r['open'], ['FI'])
        self.assertEqual(r['refs'], 1)
        self.assertIn('−6.77', r['fi22'])
        self.assertTrue(r['dup'])

    def test_country_heading_link_loads_the_whole_table(self):
        r = self.results['freshCountry']
        self.assertEqual(r['open'], ['IT'])
        self.assertTrue(r['inView'])
        self.assertIsNone(r['label'])  # aria-busy cleared

    def test_static_eu27_row_needs_no_csv_and_opens_nothing(self):
        r = self.results['staticRow']
        self.assertEqual(r['open'], [])
        self.assertFalse(r['csvRequested'])
        self.assertTrue(0 <= r['state']['top'] < r['state']['vh'])

    def test_case_missing_rows_and_unrelated_fragments(self):
        self.assertEqual(self.results['upperCase'], ['IE'])
        self.assertIn('no row', self.results['missingRow'])
        self.assertEqual(self.results['untouched'], {'open': [], 'csvRequested': False})

    def test_back_and_forward_follow_the_fragment(self):
        self.assertEqual(self.results['second']['open'], ['IE', 'IT'])
        self.assertFalse(self.results['second']['ieMark'])
        self.assertEqual(self.results['back'], {'hash': '#ie-c10', 'itMark': False, 'open': ['IE', 'IT']})
        self.assertEqual(self.results['forward']['hash'], '#it-c25')
        self.assertTrue(self.results['reopened'])

    def test_toggle_updates_address_and_collapse_keeps_it(self):
        self.assertEqual(self.results['click']['hash'], '#country-de')
        self.assertEqual(self.results['click']['open'], ['DE'])
        self.assertTrue(self.results['click']['dup'])
        self.assertEqual(self.results['collapse']['open'], [])

    def test_page_row_link_and_repeat_click_on_current_hash(self):
        self.assertEqual(self.results['pageLink'], {'hash': '#ie-c10', 'href': '#ie-c10'})
        self.assertTrue(self.results['sameHash'])

    def test_failed_csv_request_shows_a_retry_and_the_download_link(self):
        r = self.results['failed']
        self.assertIn('could not be loaded', r['text'])
        self.assertIn('could not be loaded', r['status'])
        self.assertEqual(r['link'], CSV_NAME)
        self.assertIsNone(r['busy'])
        self.assertTrue(self.results['retryFocus'])
        self.assertTrue(self.results['retried']['focused'])
        self.assertTrue(self.results['retried']['target'])
        self.assertIn('31 activity rows loaded', self.results['retryStatus'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
