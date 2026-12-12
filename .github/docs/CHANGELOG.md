# Changelog

What changed on demandrange.com and in this repository's CI, newest first. Related pull requests are grouped by release. Dates are merge dates in UTC. Short SHAs identify commits on `main`, whose merges deploy the site (ADR 0001).

Started on 2026-11-04. Entries before r20 are summarised from the merged pull-request titles, so they are less detailed.

## Unreleased
- **Enterprise data guide (12 December 2026).** The EU summary and aggregate stay available in HTML. Opening a country or following a saved row link loads the national table from the same CSV available for download. Without JavaScript, readers can still use the CSV. CI checks the original 868 rows and 28 captions. The guide revision date reflects this later change.
- **CI** always runs the SEO and accessibility checks: social metadata, page dates, footer headings, table accessibility, FAQ schema and page size. They are not opt-in. `--strict-seo` is still accepted so older commands keep working, but it changes nothing. The live sitemap check ignores CRLF/LF differences. Served-asset tests cover public JavaScript and web manifests alongside the existing publication safeguards.
- **Page dates (#215).** Each page's JSON-LD `dateModified` and its sitemap `<lastmod>` are now the date of the page's last significant content revision. Before this fix, 103 sitemap dates had been set back to the "Last reviewed" date, even on pages that changed substantively on 2026-12-10. Policy: take the later of the page's `<lastmod>` on `main` and 2026-12-10, but use 2026-12-10 only if at least 10 words of visible `<main>` text changed (navigation, breadcrumbs, scripts and the byline do not count). Under this rule, 107 pages move to 2026-12-10. Ten pages keep their `main` date: eight with no text change and two that only gained a "Short answer:" label. The "Last reviewed" byline, `datePublished` and Dataset dates are unchanged. `site_checks.py` now allows the byline date to be earlier than `dateModified` (never later). It also requires one `dateModified` per page, a `datePublished` no later than `dateModified`, and no future dates. With `--baseline-ref`/`--baseline-sitemap`, it fails any `<lastmod>` that moves backwards.
- **Privacy notice 2026-11-06-v1** (#79, draft, gated):
  - one lawful basis per purpose;
  - named service providers and a definite transfer mechanism;
  - retention as it actually runs;
  - discloses the Google-hosted form confirmation page.

  Merge only after the quote backend that accepts version `2026-11-06-v1` is deployed and the retention job is enabled.
- **Quote-form handler fix** (#56, on a source branch): the handler and schema accept the live form's regions `IE`/`UK`/`EU`. Live only once Sean redeploys the Apps Script (ADR 0002).

## 2026-12-04

- Added visible breadcrumb trails to 116 pages and the 404 page (#214, `80e8077`).
- Revised the energy-audit and EU wastewater research introductions to answer the reader's question first. Updated Finland coverage in Nordic supplier research and the source-check date on the UK water page (#210–#213).

## 2026-12-02 to 2026-12-03

- Added the Ofwat AMP8 final determination section to UK water supplier research and shortened its section label (#205, #207).
- Improved keyboard focus contrast in the footer. Added links to the country hub and sales resources and retitled five pages (#206, #208, #209).

## 2026-12-01

- Published the country research and manufacturing data guides hubs, added 185 contextual cross-links and followed up with more inbound hub links. Aligned `llms.txt` with the sitemap and filled gaps in structured-data and sitemap dates (#192, #193, #195, #199, #200, #204).
- Rewrote titles and descriptions on seven pages already appearing on page one in Search Console. Revised CPV and EPC/EPCM introductions, clarified eTenders licensing and added CSO division counts to the Irish NACE page (#194, #197, #198, #203).
- Added suggested citations and Dataset structured data to research guides, plus suggested citations on 18 worksheet pages. Refreshed UK SIC against the 30 November ONS correspondence table and added a citation and Dataset metadata (#196, #201, #202).

## 2026-11-23 to 2026-11-27

- Published EU Prodcom and industrial energy-use guides and refreshed manufacturing GVA and sourcing on France, UK water and EPC pages. Refined the public tenders, emissions, pharma and other research guides and updated their FAQs and discovery links (#136, #155–#172).
- Published the Next-20 guides in four waves, ending with business electricity prices and Ireland's e-invoicing mandate. Added internal links and corrected Eurostat flag casing and process wording (#173–#182).
- Published 20 Round 3 guides covering country research, manufacturing indicators and account signals such as state aid, insolvency and decarbonisation grants. Added hub and `llms.txt` links and fixed nested source links and wording (#183–#191).

## 2026-11-09 to 2026-11-10

- Updated About and industrial lead research FAQs. Released 23 reviewed content packs covering source interpretation, classification, sourcing and page copy (#82, #84).
- Published guides on EU manufacturing GVA, enterprise churn and purchases, emissions registers and EU ETS, UK manufacturing and Companies House, public tenders, project and investment signals, country research, and industrial sectors including wastewater and medical devices. Added cross-links and `llms.txt` entries for the new guides (#85–#154, grouped).
- Added Dataset structured data to the churn guide, clarified its CSV timezone, updated the sample brief PDF and revised the TED tender and FAQ guidance (#94, #112, #152, #153).

## 2026-11-06 to 2026-11-07

- Recorded the 5 November deployment run and corrected ADR 0001 and the live-check comment (#80).
- Added Open Government Licence and data.gov.ie attribution links, shipped a CC BY 4.0 UK SIC CSV licence sidecar and clarified NACE Rev. 2 on the EU dataset and related pages. Added a licence-attribution check to CI (#81, `bfb1851`).

## 2026-11-05: merge run (11 PRs, each pinned to its commit; main green and Pages deployed after each)
- **ADR corrections** (#78, 22b638d8): ADR 0002 no longer claims the deployed handler's sha256 is recorded. ADR 0003 is accepted, with wider scope.
- **ADR log 0001–0003** (#71, 7d8ca354): records the static Pages site, the Apps Script quote backend and the move of internal tooling to a private repository.
- **CI: live-check time limit** (#77, 4d3bae0d): the live job gets 15 minutes, so a slow site is reported rather than killed.
- **CI: PR preview ships no code** (#76, 9cc073f3): the preview artifact holds site files only. Reviewers serve it with `serve.py` from their own checkout of `main`.
- **CI: served-data guard** (#75, c29be0e4): site checks fail if any served file contains an email address outside demandrange.com and the reserved example domains.
- **PR preview follow-up** (#65, f9e3abb4): the preview artifact includes hidden files, never follows symlinks, outputs a top-level `_site`, and stamps the PR head sha.
- **r23** (#68, f6a97382):
  - UK SIC page recounted from the 1 November 2026 Companies House snapshot;
  - content fixes 55, 57, 58, 59 and 60: the lead-generation re-angle, an FAQ step-5 resources note, the prioritisation link hub and its sources, inbound links to the hub, and duplicate FAQ questions removed.
- **CI: daily live-site check** (#70, 4c63f339): key pages return 200, the live sitemap equals `main`, and the TLS certificate has at least 14 days left.
- **Dataset structured data** (#67, 4ad64354):
  - nested `isBasedOn` sources on `/eu-industrial-enterprises-by-country` are typed as CreativeWork rather than Dataset;
  - a CI rule for Dataset fields.

  The matching generator change must ship with it.
- **CI: served-bundle guard** (#69, 83628400): blocks source trees, Apps Script files, database files, keys and internal docs from ever being served.
- **CI: blocking full-history secret scan** (#72, 1b5df9bf): gitleaks, pinned and checksum-verified, runs over the full history on every PR and push to `main`.

## r22 (2026-11-04, #66, 3aea7f18)
- `/european-chemical-manufacturer-research`: coverage wording.
- `/eu-industrial-enterprises-by-country`: new licence README sidecar for the CSV download; the data CSV itself is unchanged.

## r21 (2026-11-04, #63, 9734495a)
- Fix 53 Rev 3: `/sample-account-research` GEO and freshness updates.
- Fix 54: `/industrial-sales-resources` regrouped.

## CI: PR preview (2026-11-04, #57, 4addefd5)
- Every PR to `main` builds a noindex preview of the site as a workflow artifact (there is no staging host). `.github/` only; served output unchanged.

## r20 (2026-11-03, #55, e4608791)
- New and revised pages from the r19/r19b writing round; fixes 49 to 52 (Rev 2).

## r19 (2026-11-03, #54, 6d7ace45)
- `/request-a-quote`: FAQ from fix 39 rendered on the page.

## r18 (2026-11-03, #53, 417f815a)
- Fixes 20, 28, 32, 39 and 42 to 48; `llms.txt` update.

## r17 (2026-11-03, #52, 6c04604d)
- Review-date guard (F15/F27); Organization description; fixes 26 to 41; Rev 3 pages.

## 2026-10-28
- r16 (#51, 318f3498): revisions on 12 pages; "How Demand Range helps" label.
- r15 (#49, 864016e1): key facts and FAQ additions on 8 pages.
- r14 (#50, c53c9f15): sitemap `lastmod` taken from reviewed dates.
- CI: output-only site checks (#48, 7868813c).
- r13 (#47), r12 (#46), r11 (#45), r10 (#44), r9 (#43), round 8 (#42), 7b (#41), 6c (#40), 5 (#39), chem v1.3 (#38), 4b (#37): QA-cleared content releases (account prioritisation, Irish and German industry codes, EU food plants, MRO, EPC/EPCM, eTenders, NACE Rev. 2.1, CPV licence, contact page and others).

## 2026-10-27
- Releases 3 and 4 (#35, #36), the Eurostat dataset page (#33), Organization `sameAs` (#34), SEO/GEO guides 1 and 2 (#30, #32), batch 1 (#29) and week 1 entity schema, brand spelling, `en-IE` and `llms.txt` (#28).
