"""Unit tests for Dataset fields, licence attribution, the always-on SEO checks and date semantics.

    python3 -B .github/ci/test_site_checks.py

Stdlib only. Also asserts every built page in this repository passes the rule.
"""
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
import site_checks  # noqa: E402

DESC = 'A' * 60
GOOD = {'@type': 'Dataset', 'name': 'x', 'description': DESC,
        'license': 'https://creativecommons.org/licenses/by/4.0/', 'creator': {'@id': 'https://demandrange.com/#organization'}}


def page(data):
    return f'<!doctype html><html><head><script type="application/ld+json">{json.dumps(data)}</script></head></html>'


class DatasetRule(unittest.TestCase):
    def test_complete_dataset_passes(self):
        self.assertEqual(site_checks.dataset_problems(page({'@context': 'https://schema.org', '@graph': [GOOD]})), [])

    def test_creative_work_sources_pass(self):
        d = dict(GOOD, isBasedOn=[{'@type': 'CreativeWork', 'name': 'Eurostat', 'url': 'https://ec.europa.eu/x'}])
        self.assertEqual(site_checks.dataset_problems(page(d)), [])

    def test_nested_dataset_without_fields_fails(self):
        # the shape Google Search Console flagged: isBasedOn items typed Dataset with name/url/identifier only
        d = dict(GOOD, isBasedOn=[{'@type': 'Dataset', 'name': 'Eurostat', 'url': 'https://ec.europa.eu/x'}])
        problems = site_checks.dataset_problems(page({'@graph': [d]}))
        self.assertEqual(len(problems), 3, problems)
        self.assertTrue(any('description' in p for p in problems))
        self.assertTrue(any('missing license' in p for p in problems))
        self.assertTrue(any('missing creator' in p for p in problems))

    def test_type_list_and_description_bounds(self):
        for desc, ok in (('A' * 49, False), ('A' * 50, True), ('A' * 5000, True), ('A' * 5001, False), (None, False)):
            d = dict(GOOD, **{'@type': ['Dataset', 'CreativeWork']})
            d['description'] = desc
            self.assertEqual(site_checks.dataset_problems(page(d)) == [], ok, desc and len(desc))

    def test_empty_license_or_creator_fails(self):
        self.assertTrue(site_checks.dataset_problems(page(dict(GOOD, license=''))))
        self.assertTrue(site_checks.dataset_problems(page(dict(GOOD, creator={}))))

    def test_non_string_type_does_not_crash(self):
        for bad in ({'@id': 'x'}, [{'@id': 'x'}, 'Dataset'], 7, None):
            with self.subTest(type=bad):
                problems = site_checks.dataset_problems(page({'@type': bad, 'name': 'x'}))
                # a dict/number @type is not a Dataset; 'Dataset' alongside it in a list still is
                expect_dataset = isinstance(bad, list)
                self.assertEqual(bool(problems), expect_dataset, problems)
        self.assertEqual(site_checks._types({'@type': [{'a': 1}, 'Dataset', 3]}), {'Dataset'})

    def test_invalid_json_fails(self):
        html = '<script type="application/ld+json">{"@type": "Dataset",</script>'
        self.assertTrue(site_checks.dataset_problems(html))

    def test_built_pages_pass(self):
        pages = sorted(REPO.glob('*.html'))
        self.assertTrue(pages)
        bad = {p.name: site_checks.dataset_problems(p.read_text(encoding='utf-8')) for p in pages}
        self.assertEqual({k: v for k, v in bad.items() if v}, {})
        text = (REPO / 'eu-industrial-enterprises-by-country.html').read_text(encoding='utf-8')
        self.assertIn('"@type":"Dataset"', text)  # the rule is actually exercised on a real Dataset page


class AttributionRule(unittest.TestCase):
    OGL = '<a href="https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/">Open Government Licence v3.0</a>'

    def test_ogl_mention_needs_a_link(self):
        self.assertEqual(site_checks.attribution_problems('<p>' + self.OGL + '</p>'), [])
        problems = site_checks.attribution_problems('<p>used under the Open Government Licence v3.0.</p>')
        self.assertEqual(len(problems), 1)
        self.assertIn('does not link', problems[0])

    def test_data_gov_ie_statement_needs_both_licence_links(self):
        good = ('<p>Contains Irish Public Sector Data licensed under a CC BY 4.0 licence.</p>'
                '<a href="https://data.gov.ie/pages/opendatalicence">x</a>'
                '<a href="https://creativecommons.org/licenses/by/4.0/">y</a>')
        self.assertEqual(site_checks.attribution_problems(good), [])
        self.assertEqual(len(site_checks.attribution_problems('<p>Contains Irish Public Sector Data</p>')), 2)

    def test_retired_data_gov_ie_licence_url_fails(self):
        problems = site_checks.attribution_problems('<a href="https://data.gov.ie/license">Open Data Licence</a>')
        self.assertTrue(any('data.gov.ie/license' in p for p in problems))

    def test_spacing_spelling_and_locale_variants_are_caught(self):
        self.assertTrue(site_checks.attribution_problems('<p>under the Open\nGovernment License v3.0</p>'))
        self.assertTrue(site_checks.attribution_problems('<a href="https://data.gov.ie/en_GB/license">x</a>'))

    def test_readme_note_without_its_csv_is_an_orphan(self):
        files = {'a.csv': 1, 'a-README.csv': 1, 'b-README.csv': 1}
        self.assertEqual(site_checks.readme_orphans(files), ['b-README.csv'])

    def test_pages_without_licence_text_pass(self):
        self.assertEqual(site_checks.attribution_problems('<p>Nothing reused here.</p>'), [])


class StrictSeo(unittest.TestCase):
    DATE = '2026-12-04'
    SOCIAL = {
        'twitter:title': '<meta name="twitter:title" content="Title">',
        'twitter:description': '<meta name="twitter:description" content="Description">',
        'twitter:image:alt': '<meta name="twitter:image:alt" content="Image alt text">',
        'og:image:alt': '<meta property="og:image:alt" content="Image alt text">',
    }

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dated_page = {'@type': 'WebPage', 'dateModified': self.DATE}
        self.write_page()
        self.write_sitemap()
        self.write('robots.txt', f'Sitemap: {site_checks.SITE}/sitemap.xml')
        self.write('llms.txt', '')
        for stub, dest in site_checks.STUBS.items():
            self.write_page(stub, social='', json_ld='', extra_head=(
                '<meta name="robots" content="noindex">'
                f'<meta http-equiv="refresh" content="0;url={dest}">'))

    def write(self, name, text):
        (self.root / name).write_text(text, encoding='utf-8')

    def write_page(self, name='index.html', *, social=None, json_ld=None, body='', extra_head=''):
        if social is None:
            social = ''.join(self.SOCIAL.values())
        if json_ld is None:
            json_ld = self.script(self.dated_page)
        self.write(name, '<!doctype html><html lang="en"><head><title>Test</title>'
                   f'{extra_head}{social}{json_ld}</head><body>{body}</body></html>')

    def write_sitemap(self, lastmod=DATE, more_entries=''):
        date = '' if lastmod is None else f'<lastmod>{lastmod}</lastmod>'
        self.write('sitemap.xml', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                   f'<url><loc>{site_checks.SITE}/</loc>{date}</url>{more_entries}</urlset>')

    def script(self, data):
        return f'<script type="application/ld+json">{json.dumps(data)}</script>'

    def check(self, *expected, legacy_flag=False, flags=(), today=None):
        flags = [*flags, *(['--strict-seo'] if legacy_flag else [])]
        with redirect_stdout(io.StringIO()) as out:
            status = site_checks.main(['site_checks.py', str(self.root), *flags], today=today)
        output = out.getvalue()
        self.assertEqual(status, 1 if expected else 0, output)
        for message in expected:
            self.assertIn(message, output)
        return output

    def test_default_strict_seo_passes_for_a_complete_site(self):
        output = self.check()
        self.assertIn('site_checks PASS', output)

    def test_default_enforces_strict_rules_and_legacy_flag_matches(self):
        self.write_page(social='', json_ld='', body=(
            '<footer><h2>Frequently asked questions</h2></footer><table></table>'
            + '<span></span>' * 2501))
        self.write_sitemap(lastmod=None)
        expected = ('twitter:title', 'missing dateModified', 'missing sitemap <lastmod>',
                    '<h2> inside <footer>', 'needs a <caption>', 'no FAQPage', 'exceed the 2,500 tag limit')
        self.assertEqual(self.check(*expected), self.check(*expected, legacy_flag=True))

    def test_each_social_field_requires_nonempty_content(self):
        for key, meta in self.SOCIAL.items():
            rest = ''.join(value for field, value in self.SOCIAL.items() if field != key)
            for bad in ('', meta.replace('content="', 'data-content="'),
                        f'<meta name="{key}" content="  ">'):
                with self.subTest(field=key, bad=bad):
                    self.write_page(social=rest + bad)
                    self.check(f'missing social metadata {key}')

    def test_lastmod_requires_date_modified_and_matches_it_per_url(self):
        self.write_page(json_ld=self.script({'@graph': [{'dateModified': []}]}))
        self.check('index.html: missing dateModified in JSON-LD')
        self.write_page()
        self.write_sitemap(lastmod=None)
        self.check('index.html: missing sitemap <lastmod>')
        other_date = '2026-12-03'
        self.write_sitemap(more_entries=(
            f'<url><loc>{site_checks.SITE}/other</loc><lastmod>{other_date}</lastmod></url>'))
        self.write_page('other.html')
        self.check(f'other.html: JSON-LD dateModified {self.DATE} does not match sitemap <lastmod> {other_date}')
        self.write_page('other.html', json_ld=self.script([{'@graph': [{'@type': 'WebPage', 'dateModified': other_date}]}]))
        self.check()

    def test_byline_is_last_reviewed_and_may_be_older_but_not_later_than_date_modified(self):
        byline = '<div id="content-byline"><div><time datetime="{}">Reviewed</time></div></div>'
        older, later = '2026-11-03', '2026-12-05'
        data = {'@graph': [self.dated_page, dict(GOOD, dateModified='2026-12-01')]}
        unrelated = f'<time datetime="{later}">Another time</time>'
        for ok in (self.DATE, older):
            with self.subTest(datetime=ok):
                self.write_page(json_ld=self.script(data), body=byline.format(ok) + unrelated)
                self.check()
        self.write_page(json_ld=self.script(data), body=byline.format(later))
        self.check(f"#content-byline <time> datetime '{later}' (last reviewed) is later than the page dateModified")
        self.write_page(json_ld=self.script(data), body=byline.format(''))
        self.check("invalid #content-byline <time> datetime ''")

    def test_regression_substantive_update_keeps_old_review_date_but_not_old_lastmod(self):
        # PR #215: pages revised on 2026-12-10 had dateModified/<lastmod> forced back to the
        # byline "Last reviewed" date. The revision date must win; the review date stays.
        revised = '2026-12-10'
        byline = '<p id="content-byline">Last reviewed <time datetime="2026-11-04">4 November 2026</time></p>'
        node = {'@type': ['WebPage', 'TechArticle'], 'dateModified': revised, 'datePublished': '2026-09-30'}
        self.write_page(json_ld=self.script({'@graph': [node]}), body=byline)
        self.write_sitemap(lastmod=revised)
        self.write('base.xml', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                   f'<url><loc>{site_checks.SITE}/</loc><lastmod>2026-12-03</lastmod></url></urlset>')
        self.check(flags=['--baseline-sitemap', str(self.root / 'base.xml')], today=date(2026, 12, 12))
        self.write_page(json_ld=self.script({'@graph': [dict(node, dateModified='2026-11-04')]}), body=byline)
        self.write_sitemap(lastmod='2026-11-04')
        self.check(f'<lastmod> for {site_checks.SITE}/ moved backwards from 2026-12-03 (baseline) to 2026-11-04',
                   flags=['--baseline-sitemap', str(self.root / 'base.xml')], today=date(2026, 12, 12))

    def test_baseline_ignores_new_urls_and_allows_equal_or_later_dates(self):
        base = ('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                f'<url><loc>{site_checks.SITE}/</loc><lastmod>{self.DATE}</lastmod></url>'
                f'<url><loc>{site_checks.SITE}/gone</loc><lastmod>2027-01-01</lastmod></url></urlset>')
        self.write('base.xml', base)
        self.check(flags=['--baseline-sitemap', str(self.root / 'base.xml')])
        self.write('base.xml', '<urlset')
        self.check('baseline sitemap.xml: invalid XML', flags=['--baseline-sitemap', str(self.root / 'base.xml')])

    def test_date_published_must_not_follow_date_modified(self):
        for published, expected in (('2026-01-01', ()), (self.DATE, ()),
                                    ('2026-12-05', ('JSON-LD datePublished 2026-12-05 is later than dateModified',)),
                                    ('soon', ("invalid JSON-LD datePublished 'soon'",))):
            with self.subTest(published=published):
                self.write_page(json_ld=self.script(dict(self.dated_page, datePublished=published)))
                self.check(*expected)

    def test_conflicting_page_date_modified_values_fail(self):
        nodes = [self.dated_page, {'@type': 'TechArticle', 'dateModified': '2026-12-01'}]
        self.write_page(json_ld=self.script({'@graph': nodes}))
        self.check('conflicting JSON-LD dateModified values 2026-12-01, 2026-12-04')

    def test_future_dates_fail_with_one_day_of_slack(self):
        byline = f'<p id="content-byline"><time datetime="{self.DATE}">x</time></p>'
        self.write_page(body=byline)
        self.check(today=date(2026, 12, 3))
        self.check('JSON-LD dateModified 2026-12-04 is in the future',
                   '#content-byline <time> datetime 2026-12-04 is in the future', today=date(2026, 12, 2))

    def test_dataset_dates_are_preserved_and_not_compared(self):
        dataset = dict(GOOD, dateModified='2025-06-30', datePublished='2027-01-01')
        self.write_page(json_ld=self.script({'@graph': [self.dated_page, dataset]}))
        self.check()

    def test_footer_check_only_counts_descendant_h2s(self):
        self.write_page(body='<footer><div><h3>Footer</h3></div></footer><h2>Main</h2>')
        self.check()
        self.write_page(body='<footer><div><h2>Footer</h2></div></footer>')
        self.check('<h2> inside <footer>')

    def test_tables_accept_caption_or_aria_name_and_one_scoped_header(self):
        self.write_page(body=(
            '<table><caption>One</caption><tr><th scope="COL">Key</th><th>Value</th></tr></table>'
            '<table aria-label="Two"><tr><td>Value</td></tr></table>'
            '<p id="table-name">Three</p>'
            '<table aria-labelledby="table-name"><tr><th scope="row">Key</th></tr></table>'))
        self.check()

    def test_tables_require_nonempty_names_and_valid_scope(self):
        for attrs, scope in (('', ''), (' aria-label=" "', 'wrong'), (' aria-labelledby=""', '')):
            with self.subTest(attrs=attrs, scope=scope):
                self.write_page(body=f'<table{attrs}><tr><th scope="{scope}">Key</th></tr></table>')
                self.check('needs a <caption>, aria-label or aria-labelledby',
                           'needs at least one <th> with a valid scope')

    def test_nested_table_caption_and_scope_do_not_satisfy_outer_table(self):
        self.write_page(body=(
            '<table><tr><th>Outer key</th><td>'
            '<table><caption>Inner</caption><tr><th scope="col">Inner key</th></tr></table>'
            '</td></tr></table>'))
        output = self.check('needs a <caption>', 'needs at least one <th>')
        self.assertEqual(sum(line.startswith('FAIL: ') for line in output.splitlines()), 2, output)

    def test_faq_heading_matches_text_across_elements_and_whitespace(self):
        faq_heading = '<h2>Guide: FREQUENTLY <em>asked</em>\n questions for buyers</h2>'
        self.write_page(body=faq_heading, json_ld=self.script(
            {'@graph': [self.dated_page, {'@type': 'Thing', 'name': 'FAQPage'}]}))
        self.check('JSON-LD has no FAQPage node')
        faq = {'@type': ['Thing', 'https://schema.org/FAQPage']}
        self.write_page(body=faq_heading, json_ld=self.script({'@graph': [self.dated_page, faq]}))
        self.check()

    def test_faq_schema_not_required_without_an_h2_with_the_phrase(self):
        self.write_page(body=('<h3>Frequently asked questions</h3>'
                              '<!-- <h2>Frequently asked questions</h2> -->'))
        self.check()

    def test_noindex_and_404_skip_indexable_checks_but_keep_accessibility_and_dom_budget(self):
        for name, head in (('private.html', '<meta name="robots" content="noindex,follow">'), ('404.html', '')):
            self.write_page(name, social='', json_ld='', extra_head=head, body=(
                '<footer><h2>Frequently asked questions</h2></footer><table></table>'
                + '<div></div>' * 2501))
        output = self.check(*(f'{name}: {problem}' for name in ('private.html', '404.html') for problem in (
            '<h2> inside <footer>', '<table>')))
        self.assertEqual(output.count('exceed the 2,500 tag limit'), 2)
        self.assertEqual(sum(line.startswith('FAIL: ') for line in output.splitlines()), 6, output)

    def test_dom_budget_counts_opening_tags_once_at_the_boundary(self):
        # Nine opening tags from the fixture, plus a script, textarea and self-closing br.
        extra = ('<!-- <a> -->' '<script>const text = "<a>";</script>'
                 '<textarea><a></textarea><br/>')
        self.write_page(body=extra + '<span></span>' * 2488)
        self.check()
        self.write_page(body=extra + '<span></span>' * 2489)
        self.check('2,501 HTML opening tags exceed the 2,500 tag limit')

    def test_strict_json_ld_accepts_attribute_spacing_and_reports_invalid_json(self):
        tag = '<script type = "application/ld+json">'
        self.write_page(json_ld=tag + json.dumps(self.dated_page) + '</script>')
        self.check()
        self.write_page(json_ld=tag + '{invalid}</script>')
        self.check('invalid JSON', 'missing dateModified')

    def test_tables_reject_empty_caption_and_missing_labelledby_target(self):
        self.write_page(body='<table><caption>   </caption><tr><th scope="col">K</th></tr></table>')
        self.check('needs a <caption>, aria-label or aria-labelledby')
        self.write_page(body='<table aria-labelledby="no-such-id"><tr><th scope="col">K</th></tr></table>')
        self.check('needs a <caption>, aria-label or aria-labelledby')

    def test_date_sync_ignores_non_page_nodes_and_rejects_invalid_iso_dates(self):
        stale_page = {'@type': 'WebPage', 'dateModified': '2026-11-01'}
        dataset_only = {'@graph': [stale_page, dict(GOOD, dateModified=self.DATE)]}
        self.write_page(json_ld=self.script(dataset_only))
        self.check('does not match sitemap <lastmod>')
        bad_date = {'@type': 'WebPage', 'dateModified': 'potato'}
        self.write_page(json_ld=self.script(bad_date))
        self.write_sitemap(lastmod='potato')
        self.check('invalid JSON-LD dateModified', 'invalid sitemap <lastmod>')


class RepositoryDates(unittest.TestCase):
    """The built pages in this repository against the date rules and, where git has it, main."""

    def run_checks(self, *flags):
        with redirect_stdout(io.StringIO()) as out:
            status = site_checks.main(['site_checks.py', str(REPO), *flags])
        return status, out.getvalue()

    def test_explicit_blank_baseline_fails(self):
        import contextlib
        for flag in ('--baseline-ref', '--baseline-sitemap'):
            with self.subTest(flag=flag), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.run_checks(flag, ' ')

    def test_repository_dates_pass(self):
        status, output = self.run_checks()
        self.assertNotIn('dateModified', output)
        self.assertNotIn('<lastmod>', output)
        self.assertNotIn('content-byline', output)
        self.assertEqual(status, 0, output)

    def test_no_lastmod_moves_backwards_from_main(self):
        for ref in ('origin/main', 'main'):
            found = subprocess.run(['git', '-C', str(REPO), 'rev-parse', '--verify', '--quiet', ref + ':sitemap.xml'],
                                   capture_output=True)
            if found.returncode == 0:
                status, output = self.run_checks('--baseline-ref', ref)
                self.assertEqual(status, 0, output)
                self.assertNotIn('moved backwards', output)
                return
        self.skipTest('no main ref in this checkout')


if __name__ == '__main__':
    unittest.main(verbosity=2)
