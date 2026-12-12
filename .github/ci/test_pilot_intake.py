"""Guard for the pilot enquiry experience.

    python -B .github/ci/test_pilot_intake.py [site-root]        (default: repo root)

Stdlib only, read-only. Fails if the served page or script drift from the safety contract:
  * form markup keeps every required field, the consent and version fields, the honeypot and the
    existing action URL; no second form, no new named control outside the form;
  * no checkbox is pre-ticked and no <details> starts open (nothing chosen for the visitor);
  * the pilot panel exists once, with the email fallback and the #quote-form jump link;
  * pilot-intake.js exists, is referenced once, and uses no network, storage, cookie, eval or
    third-party API, and contains no e-mail address;
  * every request-a-quote link inside <main> that carries attribution has asset_ref equal to its own
    file name and only the water-watch-pilot campaign.
"""
import re
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(sys.argv[1] if __name__ == '__main__' and len(sys.argv) > 1 and not sys.argv[1].startswith('-') else Path(__file__).resolve().parents[2])
if __name__ == "__main__":
    sys.argv = sys.argv[:1]
CAMPAIGN = 'water-watch-pilot'
REQUIRED = {'full_name', 'work_email', 'company_name', 'product_or_service', 'industries', 'regions', 'seniority',
            'email_acknowledgement'}
HIDDEN = {'form_version', 'privacy_notice_version', 'consent_text_version', 'source_page', 'submission_token',
          'form_load_ms', 'asset_ref', 'campaign_ref'}
BANNED_JS = ('fetch(', 'XMLHttpRequest', 'sendBeacon', 'WebSocket', 'localStorage', 'sessionStorage', 'indexedDB',
             'document.cookie', 'eval(', 'new Function', 'innerHTML', 'insertAdjacentHTML', 'document.write',
             'http://', 'https://', 'gtag', 'dataLayer', 'fbq')
LINK = re.compile(r'^(?:https?://(?:www\.)?demandrange\.com)?(?:\./|/)?request-a-quote(?:\.html)?(?:\?([^#]*))?(?:#.*)?$')


class Doc(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_form = 0
        self.forms = 0
        self.inside = []
        self.form_controls = []
        self.outside_named = []
        self.checked = self.open_details = 0
        self.ids = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        a = {k: (v or '') for k, v in attrs}
        if a.get('id'):
            self.ids.append(a['id'])
        if tag == 'form':
            self.forms += 1
            if a.get('id') == 'quote-request-form':
                self.in_form += 1
                self.action = a.get('action', '')
        if tag in ('input', 'textarea', 'select'):
            (self.form_controls if self.in_form else self.outside_named).append(a)
        if tag == 'input' and 'checked' in a:
            self.checked += 1
        if tag == 'details' and 'open' in a:
            self.open_details += 1
        if tag not in ('meta', 'link', 'br', 'img', 'input', 'hr'):
            self.inside.append(tag)
        if tag == 'a' and 'href' in a:
            ctx = set(self.inside)
            self.links.append((a['href'], 'main' in ctx and not ({'nav', 'header', 'footer'} & ctx)))

    def handle_endtag(self, tag):
        if tag == 'form' and self.in_form:
            self.in_form -= 1
        while self.inside and tag in self.inside:
            if self.inside.pop() == tag:
                break


def parse(path):
    d = Doc()
    text = path.read_text(encoding='utf-8')
    d.feed(text)
    d.close()
    return d, text


class PilotIntake(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc, cls.html = parse(ROOT / 'request-a-quote.html')
        cls.js = (ROOT / 'pilot-intake.js').read_text(encoding='utf-8')

    def test_form_contract(self):
        d = self.doc
        names = {c.get('name') for c in d.form_controls}
        self.assertTrue(REQUIRED <= names, REQUIRED - names)
        self.assertTrue(HIDDEN <= names, HIDDEN - names)
        self.assertIn('website_confirm', names)
        self.assertEqual(d.forms, 1)
        self.assertTrue(d.action.startswith('https://script.google.com/macros/s/'))
        self.assertEqual([c for c in d.outside_named if c.get('name')], [])
        self.assertEqual(d.checked, 0)
        self.assertEqual(d.open_details, 0)
        required = {c['name'] for c in d.form_controls if 'required' in c}
        self.assertTrue({'full_name', 'work_email', 'company_name', 'product_or_service', 'email_acknowledgement'} <= required)

    def test_ids_unique(self):
        self.assertEqual(len(self.doc.ids), len(set(self.doc.ids)))

    def test_panel_and_fallbacks(self):
        self.assertEqual(self.html.count('id="pilot-enquiry"'), 1)
        self.assertEqual(len(re.findall(r'data-pilot-mailto', self.html)), 2)
        self.assertIn('href="#stage-contact">Go to the enquiry form', self.html)
        self.assertIn('id="stage-contact"', self.html)
        self.assertIn('id="quote-form"', self.html)
        self.assertEqual(self.html.count('pilot-intake.js'), 1)
        self.assertRegex(self.html, r"/\^\[A-Za-z0-9\._-\]\{1,64\}\$/\.test\(raw\)\?raw:''")

    def test_uninitialised_form_offers_email_instead(self):
        for name in ('quote-entry', 'pilot-jump', 'pilot-steps'):
            self.assertIn('id="' + name + '" hidden>', self.html)
        self.assertIn('id="quote-email-fallback">', self.html)
        fallback = self.html.split('id="quote-email-fallback">', 1)[1].split('</div>', 1)[0]
        self.assertIn('href="mailto:partners@demandrange.com"', fallback)
        self.assertIn('href="#pilot-email"', fallback)
        reveal = self.html.index("['quote-entry','pilot-jump','pilot-steps']")
        for init in ('token.value=', 'loadField.value=', "form.addEventListener('submit'"):
            self.assertLess(self.html.index(init), reveal)
        self.assertIn("document.getElementById(id).hidden=false", self.html[reveal:])

    def test_script_hygiene(self):
        for banned in BANNED_JS:
            self.assertNotIn(banned, self.js, banned)
        self.assertNotIn('@', self.js)

    def test_attribution_on_every_page(self):
        bad = []
        for p in sorted(ROOT.glob('*.html')):
            if p.name == 'request-a-quote.html':
                continue
            d, _ = parse(p)
            for href, contextual in d.links:
                m = LINK.match(href)
                if not (m and contextual):
                    continue
                if not m.group(1):
                    bad.append('%s: contextual quote link needs an asset_ref' % p.name)
                    continue
                q = dict(x.split('=', 1) for x in m.group(1).replace('&amp;', '&').split('&') if '=' in x)
                if q.get('asset_ref') != p.stem:
                    bad.append('%s: asset_ref %s' % (p.name, q.get('asset_ref')))
                if q.get('campaign_ref', CAMPAIGN) != CAMPAIGN:
                    bad.append('%s: campaign_ref %s' % (p.name, q.get('campaign_ref')))
                if set(q) - {'asset_ref', 'campaign_ref'}:
                    bad.append('%s: unexpected parameters %s' % (p.name, sorted(q)))
        self.assertEqual(bad, [])


if __name__ == '__main__':
    unittest.main(verbosity=1)
