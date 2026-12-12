/* Country tables for /eu-industrial-enterprises-by-country.
 *
 * The page ships only the EU-27 table and a closed <details> per member state. This file builds a
 * state's table, on demand, from the published CSV (the same file the download link serves), so
 * every historical row id (for example #ie-c10) and caption id (#caption-ie) still resolves, and
 * back/forward and shared links open the right country and scroll to the row.
 *
 * Rendering is a pure function of the CSV text so it can be tested exactly against the earlier
 * full-page tables (.github/ci/test_enterprise_links.py). Without JavaScript the page keeps the
 * EU-27 table and the CSV download.
 */
(function (root) {
  'use strict';

  var COLS = [
    'enterprises_total', 'enterprises_10_19_persons', 'enterprises_20_49_persons',
    'enterprises_50_249_persons', 'enterprises_250plus_persons', 'persons_employed',
    'net_turnover_eur_million', 'gross_investment_machinery_equipment_eur_million'
  ];
  var LABEL = {
    enterprises_total: 'Total',
    enterprises_10_19_persons: '10–19',
    enterprises_20_49_persons: '20–49',
    enterprises_50_249_persons: '50–249',
    enterprises_250plus_persons: '250+',
    persons_employed: 'Persons employed',
    net_turnover_eur_million: 'Turnover',
    gross_investment_machinery_equipment_eur_million: 'Investment'
  };
  var HEADS = [
    'NACE Rev. 2 activity', 'Enterprises, total', '10–19', '20–49', '50–249', '250+',
    'Persons employed', 'Net turnover (EUR m)', 'Machinery and equipment investment (EUR m)',
    'Eurostat flags'
  ];
  var FLAG_WORD = { C: 'Confidential (not published by Eurostat)', e: 'Estimate' };
  var FOOTNOTE_REF_ID = 'fn-fi-c22-investment-ref';

  /* ---- pure rendering -------------------------------------------------------------------- */

  function parseCsv(text) {
    var rows = [], row = [], field = '', i = 0, n = text.length, quoted = false, c;
    if (text.charCodeAt(0) === 0xFEFF) { i = 1; }
    for (; i < n; i++) {
      c = text.charAt(i);
      if (quoted) {
        if (c === '"') {
          if (text.charAt(i + 1) === '"') { field += '"'; i++; } else { quoted = false; }
        } else { field += c; }
      } else if (c === '"') { quoted = true; }
      else if (c === ',') { row.push(field); field = ''; }
      else if (c === '\n' || c === '\r') {
        if (c === '\r' && text.charAt(i + 1) === '\n') { i++; }
        row.push(field); field = '';
        if (row.length > 1 || row[0] !== '') { rows.push(row); }
        row = [];
      } else { field += c; }
    }
    if (field !== '' || row.length) { row.push(field); rows.push(row); }
    return rows;
  }

  /* CSV text -> { order: [country_code...], byCountry: {code: [record...]} } */
  function groupByCountry(text) {
    var table = parseCsv(text), head = table[0] || [], idx = {}, i, need, out = { order: [], byCountry: {} };
    for (i = 0; i < head.length; i++) { idx[head[i]] = i; }
    need = ['country_code', 'country', 'nace_r2_code', 'nace_r2_activity', 'eurostat_flags'].concat(COLS);
    for (i = 0; i < need.length; i++) {
      if (!(need[i] in idx)) { throw new Error('CSV column missing: ' + need[i]); }
    }
    for (i = 1; i < table.length; i++) {
      var r = {}, k;
      for (k in idx) { if (Object.prototype.hasOwnProperty.call(idx, k)) { r[k] = table[i][idx[k]] || ''; } }
      if (!out.byCountry[r.country_code]) { out.byCountry[r.country_code] = []; out.order.push(r.country_code); }
      out.byCountry[r.country_code].push(r);
    }
    return out;
  }

  function esc(s) { return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }

  function slug(code) { return code === 'EU27_2020' ? 'eu27' : String(code).toLowerCase().replace(/[^a-z0-9]/g, ''); }

  function fmt(v) {
    var neg, parts;
    if (v === '') { return ''; }
    if (!/^-?\d+(\.\d+)?$/.test(v)) { return esc(v); }
    neg = v.charAt(0) === '-';
    if (neg) { v = v.slice(1); }
    parts = v.split('.');
    return (neg ? '−' : '') + parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ',') + (parts[1] !== undefined ? '.' + parts[1] : '');
  }

  function flagPairs(flags) {
    var out = [], parts = String(flags).split(';'), i, p, at;
    for (i = 0; i < parts.length; i++) {
      p = parts[i].replace(/^\s+|\s+$/g, '');
      if (!p) { continue; }
      at = p.indexOf('=');
      out.push(at < 0 ? [p, ''] : [p.slice(0, at), p.slice(at + 1)]);
    }
    return out;
  }

  function flagText(flags) {
    var groups = {}, order = [], pairs = flagPairs(flags), i, s, label, out = [];
    for (i = 0; i < pairs.length; i++) {
      s = pairs[i][1];
      label = LABEL[pairs[i][0]] || pairs[i][0];
      if (!groups[s]) { groups[s] = []; order.push(s); }
      groups[s].push(label);
    }
    // Confidential first, then estimates, then any other status letter Eurostat adds later.
    order.sort(function (a, b) { return rank(a) - rank(b); });
    for (i = 0; i < order.length; i++) {
      s = order[i];
      out.push((FLAG_WORD[s] || 'Flag ' + s) + ': ' + groups[s].join(', '));
    }
    return out.join('; ');
  }
  function rank(s) { return s === 'C' ? 0 : s === 'e' ? 1 : 2; }

  function renderRow(r, opts) {
    var est = {}, pairs = flagPairs(r.eurostat_flags), i, cells = '', col, v, id;
    for (i = 0; i < pairs.length; i++) { if (pairs[i][1] === 'e') { est[pairs[i][0]] = true; } }
    for (i = 0; i < COLS.length; i++) {
      col = COLS[i];
      v = fmt(r[col]);
      if (est[col] && r[col] !== '') { v += ' (E)'; }
      if (r.country_code === 'FI' && r.nace_r2_code === 'C22' && col === COLS[7] && r[col] !== '') {
        v += '<sup><a href="#fn-fi-c22-investment"' +
          (!opts || opts.footnoteRefId !== false ? ' id="' + FOOTNOTE_REF_ID + '"' : '') + '>1</a></sup>';
      }
      cells += '<td>' + v + '</td>';
    }
    id = slug(r.country_code) + '-' + String(r.nace_r2_code).toLowerCase().replace(/[^a-z0-9]/g, '');
    return '<tr id="' + id + '"><th scope="row">' + esc(r.nace_r2_code + ' ' + r.nace_r2_activity) + '</th>' +
      cells + '<td>' + esc(flagText(r.eurostat_flags)) + '</td></tr>';
  }

  function captionText(rows) {
    var r = rows[0];
    return (r.country_code === 'EU27_2020' ? 'EU-27 aggregate' : r.country + ' (' + r.country_code + ')') +
      ': industrial enterprises by NACE activity and size band, 2024';
  }

  /* The scrollable region, table, caption and rows for one country's records. */
  function renderTable(rows, opts) {
    var s = slug(rows[0].country_code), i, head = '', body = '';
    for (i = 0; i < HEADS.length; i++) { head += '<th scope="col">' + HEADS[i] + '</th>'; }
    for (i = 0; i < rows.length; i++) { body += renderRow(rows[i], opts); }
    return '<div class="table-wrap" role="region" aria-labelledby="caption-' + s + '" tabindex="0">' +
      '<table class="eurostat-table"><caption id="caption-' + s + '">' + esc(captionText(rows)) + '</caption>' +
      '<thead><tr>' + head + '</tr></thead><tbody>' + body + '</tbody></table></div>';
  }

  /* ---- fragments ------------------------------------------------------------------------- */

  /* Which country slug (and what kind of target) an element id belongs to, or null. */
  function classify(id, slugs) {
    var m = /^country-([a-z0-9]+)$/.exec(id);
    if (m && (m[1] === 'eu27' || slugs[m[1]])) { return { slug: m[1], kind: 'country' }; }
    m = /^caption-([a-z0-9]+)$/.exec(id);
    if (m && (m[1] === 'eu27' || slugs[m[1]])) { return { slug: m[1], kind: 'caption' }; }
    m = /^([a-z0-9]+)-([a-z0-9]+)$/.exec(id);
    if (m && (m[1] === 'eu27' || slugs[m[1]])) { return { slug: m[1], kind: 'row' }; }
    return null;
  }

  var api = {
    parseCsv: parseCsv, groupByCountry: groupByCountry, renderRow: renderRow, renderTable: renderTable,
    flagText: flagText, fmt: fmt, slug: slug, classify: classify, COLS: COLS
  };

  /* ---- page behaviour -------------------------------------------------------------------- */

  function init(doc, win) {
    var wrap = doc.getElementById('country-browser');
    if (!wrap) { return; }
    var csvUrl = wrap.getAttribute('data-csv');
    var status = doc.getElementById('country-status');
    var details = {}, slugs = {}, dataPromise = null, token = 0, marked = null;
    var list = wrap.querySelectorAll('details[data-country]'), i;
    for (i = 0; i < list.length; i++) {
      var key = slug(list[i].getAttribute('data-country'));
      details[key] = list[i];
      slugs[key] = true;
    }

    function say(msg) { if (status) { status.textContent = msg || ''; } }

    function getData() {
      if (!dataPromise) {
        dataPromise = win.fetch(csvUrl, { credentials: 'same-origin' }).then(function (res) {
          if (!res.ok) { throw new Error('HTTP ' + res.status); }
          return res.text();
        }).then(groupByCountry);
        dataPromise.catch(function () { dataPromise = null; });
      }
      return dataPromise;
    }

    function panelOf(d) { return d.querySelector('.country-panel'); }

    function load(key) {
      var d = details[key], panel = panelOf(d);
      var name = d.getAttribute('data-name') || key.toUpperCase();
      if (panel.getAttribute('data-state') === 'ready') { return Promise.resolve(true); }
      if (panel._pending) { return panel._pending; }
      panel.setAttribute('data-state', 'loading');
      panel.setAttribute('aria-busy', 'true');
      panel.innerHTML = '<p class="country-loading">Loading ' + esc(name) + '…</p>';
      say('Loading ' + name + '…');
      panel._pending = getData().then(function (data) {
        var code = d.getAttribute('data-country'), rows = data.byCountry[code];
        if (!rows || !rows.length) { throw new Error('No rows for ' + code); }
        panel.innerHTML = renderTable(rows, { footnoteRefId: !doc.getElementById(FOOTNOTE_REF_ID) });
        panel.setAttribute('data-state', 'ready');
        panel.removeAttribute('aria-busy');
        say(name + ': ' + rows.length + ' activity rows loaded.');
        return true;
      }).catch(function () {
        panel.setAttribute('data-state', 'error');
        panel.removeAttribute('aria-busy');
        panel.innerHTML = '<p class="country-error">The ' + esc(name) + ' rows could not be loaded. ' +
          '<button type="button" class="country-retry" data-retry="' + key + '">Try again</button> or ' +
          '<a download href="' + esc(csvUrl).replace(/"/g, '&quot;') + '">download the CSV</a> and filter <code>country_code</code> to <code>' +
          esc(d.getAttribute('data-country')) + '</code>.</p>';
        say('The ' + name + ' rows could not be loaded.');
        return false;
      }).then(function (ok) { panel._pending = null; return ok; });
      return panel._pending;
    }

    function mark(el) {
      if (marked && marked !== el) { marked.classList.remove('is-target'); }
      marked = el;
      if (el) { el.classList.add('is-target'); }
    }

    function reveal(el, kind, d) {
      var focusEl = el;
      if (kind === 'country') { focusEl = d ? d.querySelector('summary') : null; }
      else if (kind === 'caption') { focusEl = el.closest ? (el.closest('.table-wrap') || el) : el; }
      else if (el.tagName === 'TR') { el.setAttribute('tabindex', '-1'); }
      mark(kind === 'country' ? null : el);
      if (el.scrollIntoView) { el.scrollIntoView({ block: 'start' }); }
      if (focusEl && focusEl.focus) { try { focusEl.focus({ preventScroll: true }); } catch (e) { focusEl.focus(); } }
    }

    function handleHash() {
      var raw = (win.location.hash || '').replace(/^#/, ''), id, info, el, d, mine = ++token;
      try { id = decodeURIComponent(raw); } catch (e) { id = raw; }
      if (!id) { mark(null); return; }
      info = classify(id, slugs) || classify(id.toLowerCase(), slugs);
      if (!info) { mark(null); return; }
      id = id.toLowerCase();
      if (info.slug === 'eu27') {
        el = doc.getElementById(id);
        if (el) { reveal(el, info.kind, null); } else { say('That EU-27 row is not in this table.'); }
        return;
      }
      d = details[info.slug];
      d.open = true;
      if (panelOf(d).getAttribute('data-state') === 'ready') { say(''); }
      load(info.slug).then(function (ok) {
        if (mine !== token || !d.open) { return; }
        if (!ok) {
          reveal(panelOf(d).querySelector('.country-retry'), 'retry', d);
          return;
        }
        el = doc.getElementById(id);
        if (el) { reveal(el, info.kind, d); }
        else if (panelOf(d).getAttribute('data-state') === 'ready') {
          reveal(d.querySelector('summary') || d, 'country', d);
          say('There is no row "' + id + '" in the ' + (d.getAttribute('data-name') || '') + ' table.');
        }
      });
    }

    // True when the address bar already points at this country (its heading, caption or a row).
    function hashTargets(key) {
      var info, raw = (win.location.hash || '').replace(/^#/, '');
      try { raw = decodeURIComponent(raw); } catch (e) { /* use as is */ }
      info = classify(raw.toLowerCase(), slugs);
      return !!info && info.slug === key;
    }

    // A user opening a country puts its id in the address bar, so the view can be shared.
    wrap.addEventListener('toggle', function (ev) {
      var d = ev.target, key;
      if (!d || !d.getAttribute || !d.hasAttribute('data-country') || !d.open) { return; }
      key = slug(d.getAttribute('data-country'));
      if (hashTargets(key)) {
        if (!panelOf(d).hasAttribute('data-state')) { load(key); }
        return;
      }
      token++;
      mark(null);
      load(key);
      if (win.history && win.history.replaceState) {
        try { win.history.replaceState(win.history.state, '', win.location.pathname + win.location.search + '#country-' + key); } catch (e) { /* keep the page usable */ }
      }
    }, true);

    wrap.addEventListener('click', function (ev) {
      var t = ev.target;
      var key = t && t.getAttribute && t.getAttribute('data-retry');
      if (!key) { return; }
      var d = details[key], panel = panelOf(d);
      d.querySelector('summary').focus({ preventScroll: true });
      if (hashTargets(key)) { handleHash(); return; }
      var mine = ++token;
      load(key).then(function (ok) {
        if (mine !== token || !d.open) { return; }
        reveal(panel.querySelector(ok ? '.table-wrap' : '.country-retry'), 'retry', d);
      });
    });

    // A link to the hash that is already current fires no hashchange; re-run it.
    doc.addEventListener('click', function (ev) {
      var a = ev.target && ev.target.closest ? ev.target.closest('a[href^="#"]') : null;
      if (a && a.getAttribute('href') === win.location.hash) { handleHash(); }
    });

    // Links written as #country-xx for the no-script case but meaning a particular row.
    var rowLinks = doc.querySelectorAll('a[data-row]'), j;
    for (j = 0; j < rowLinks.length; j++) { rowLinks[j].setAttribute('href', '#' + rowLinks[j].getAttribute('data-row')); }

    win.addEventListener('hashchange', handleHash);
    handleHash();
  }

  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  } else if (root && root.document) {
    api.init = init;
    root.DREnterpriseTables = api;
    if (root.document.readyState === 'loading') {
      root.document.addEventListener('DOMContentLoaded', function () { init(root.document, root); });
    } else {
      init(root.document, root);
    }
  }
})(typeof window !== 'undefined' ? window : this);
