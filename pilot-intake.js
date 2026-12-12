/* Demand Range: European Water Watch pilot enquiry helper for /request-a-quote.
 *
 * Progressive enhancement only. The form works without this helper. If JavaScript is off,
 * the page offers email instead. This file:
 *   - reads the two attribution references already validated into the form's
 *     hidden fields (it re-validates them itself and never repairs a value);
 *   - when campaign_ref is exactly "water-watch-pilot", or the visitor presses
 *     "Switch to pilot enquiry", shows the pilot introduction and tags the enquiry;
 *   - adds one button that, only when pressed, ticks United Kingdom and EU and
 *     fills "Specific countries" if it is empty;
 *   - adds the page reference to the email-fallback body, where the visitor can
 *     read and delete it before sending.
 * It sets no cookies, writes no browser storage, makes no network request, loads
 * nothing third-party, adds no form fields and never submits or validates the form.
 */
(function () {
  'use strict';

  var CAMPAIGN = 'water-watch-pilot';
  var REF = /^[A-Za-z0-9._-]{1,64}$/;
  var PILOT_COUNTRIES = 'England and Wales, Netherlands';
  var PILOT_LABEL = 'Pilot enquiry';
  var PILOT_H1 = 'Request the European Water Watch pilot';
  var REFERENCE_MARK = 'Page reference:';

  /** A reference is valid only if it is exactly 1-64 of A-Za-z0-9._- ; otherwise ''. */
  function cleanRef(value) {
    return typeof value === 'string' && REF.test(value) ? value : '';
  }

  /** Read one reference from a query string. Invalid values give '', never a repaired value. */
  function readRef(search, name) {
    var raw = '';
    try { raw = new URLSearchParams(search).get(name) || ''; } catch (e) { raw = ''; }
    return cleanRef(raw);
  }

  function isPilotCampaign(value) { return value === CAMPAIGN; }

  /**
   * Pure plan for the "select pilot regions" button.
   * state: { ukChecked, euChecked, countries }  ->  what to change and what to tell the visitor.
   * It never unticks anything and never overwrites text the visitor typed.
   */
  function planRegionSelection(state) {
    var plan = { tickUK: false, tickEU: false, setCountries: false, notes: [] };
    var typed = String(state.countries || '').trim();
    if (!state.ukChecked) { plan.tickUK = true; plan.notes.push('ticked United Kingdom'); }
    if (!state.euChecked) { plan.tickEU = true; plan.notes.push('ticked EU member states'); }
    if (!typed) {
      plan.setCountries = true;
      plan.notes.push('entered "' + PILOT_COUNTRIES + '" under Specific countries');
    } else if (typed !== PILOT_COUNTRIES) {
      plan.notes.push('left your Specific countries text unchanged');
    }
    return plan;
  }

  /** Describe the plan as one sentence for the live region. */
  function describePlan(plan) {
    if (!plan.notes.length) {
      return 'Nothing changed: United Kingdom, EU member states and the pilot countries were already set. You can still change them.';
    }
    return 'Done: ' + plan.notes.join('; ') + '. Check these choices and change them if they do not match your brief.';
  }

  /** Add a visible "Page reference" line to a mailto: body. Idempotent. Leaves non-mailto values alone. */
  function withReference(href, refs) {
    if (typeof href !== 'string' || href.slice(0, 7).toLowerCase() !== 'mailto:') { return href; }
    var parts = [];
    if (refs.campaign_ref) { parts.push('campaign_ref=' + refs.campaign_ref); }
    if (refs.asset_ref) { parts.push('asset_ref=' + refs.asset_ref); }
    if (!parts.length) { return href; }
    if (href.indexOf(encodeURIComponent(REFERENCE_MARK)) !== -1) { return href; }
    var line = '\r\n\r\n' + REFERENCE_MARK + ' ' + parts.join('; ');
    var q = href.indexOf('?');
    if (q === -1) { return href + '?body=' + encodeURIComponent(line.replace(/^\r\n\r\n/, '')); }
    if (/[?&]body=/.test(href)) { return href + encodeURIComponent(line); }
    return href + '&body=' + encodeURIComponent(line.replace(/^\r\n\r\n/, ''));
  }

  var api = {
    cleanRef: cleanRef, readRef: readRef, isPilotCampaign: isPilotCampaign,
    planRegionSelection: planRegionSelection, describePlan: describePlan, withReference: withReference,
    CAMPAIGN: CAMPAIGN, PILOT_COUNTRIES: PILOT_COUNTRIES
  };
  if (typeof module === 'object' && module && module.exports) { module.exports = api; }
  if (typeof document === 'undefined') { return; }

  var form = document.getElementById('quote-request-form');
  var panel = document.getElementById('pilot-enquiry');
  var main = document.getElementById('main');
  if (!form || !panel || !main) { return; }

  var tools = document.getElementById('pilot-tools');
  var status = document.getElementById('pilot-status');
  var hero = main.querySelector('.quote-hero');
  var h1 = hero ? hero.querySelector('h1') : null;
  var label = hero ? hero.querySelector('.label') : null;
  var original = { h1: h1 ? h1.textContent : '', label: label ? label.textContent : '' };

  var refs = { campaign_ref: readRef(location.search, 'campaign_ref'), asset_ref: readRef(location.search, 'asset_ref') };

  function say(message) {
    if (!status) { return; }
    status.textContent = '';
    window.setTimeout(function () { status.textContent = message; }, 30);
  }

  function box(name, value) {
    return form.querySelector('input[type="checkbox"][name="' + name + '"][value="' + value + '"]');
  }

  function tick(input) {
    if (!input || input.checked) { return; }
    input.checked = true;
    input.dispatchEvent(new Event('change', { bubbles: true }));
  }

  function applyPilotRegions() {
    var uk = box('regions', 'UK');
    var eu = box('regions', 'EU');
    var countries = form.elements.specific_countries;
    if (!uk || !eu || !countries) {
      say('The region options could not be found. Please choose them by hand in the form.');
      return;
    }
    if (!main.classList.contains('pilot-mode')) { setCompact(true, false); }
    var plan = planRegionSelection({ ukChecked: uk.checked, euChecked: eu.checked, countries: countries.value });
    if (plan.tickUK) { tick(uk); }
    if (plan.tickEU) { tick(eu); }
    if (plan.setCountries) {
      countries.value = PILOT_COUNTRIES;
      countries.dispatchEvent(new Event('input', { bubbles: true }));
    }
    say(describePlan(plan));
  }

  function openChoices() {
    form.querySelectorAll('details[data-multi]').forEach(function (d) { d.open = true; });
  }

  var toggle = null;
  function setCompact(on, announce) {
    main.classList.toggle('pilot-mode', on);
    if (h1) { h1.textContent = on ? PILOT_H1 : original.h1; }
    if (label) { label.textContent = on ? PILOT_LABEL : original.label; }
    if (toggle) { toggle.textContent = on ? 'Switch to general enquiry' : 'Switch to pilot enquiry'; }
    // A deliberate switch changes the enquiry type, never the visitor's selections.
    form.elements.campaign_ref.value = on ? CAMPAIGN : (isPilotCampaign(refs.campaign_ref) ? '' : refs.campaign_ref);
    if (on) { openChoices(); }
    if (announce) {
      say(on ? 'Pilot enquiry selected. Your existing answers are unchanged.'
             : 'General enquiry selected. Check your regions and other answers before sending.');
    }
  }

  if (tools) {
    var help = document.createElement('p');
    help.className = 'pilot-help';
    help.id = 'pilot-apply-help';
    help.textContent = 'Selecting the pilot regions switches to a pilot enquiry. Switching back to a general enquiry keeps your answers.';

    var apply = document.createElement('button');
    apply.type = 'button';
    apply.className = 'btn btn-secondary pilot-btn';
    apply.textContent = 'Select the pilot regions';
    apply.setAttribute('aria-describedby', 'pilot-apply-help');
    apply.addEventListener('click', applyPilotRegions);

    toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.className = 'btn btn-secondary pilot-btn';
    toggle.textContent = 'Switch to pilot enquiry';
    toggle.setAttribute('aria-describedby', 'pilot-apply-help');
    toggle.addEventListener('click', function () {
      setCompact(!main.classList.contains('pilot-mode'), true);
    });

    tools.appendChild(apply);
    tools.appendChild(toggle);
    tools.appendChild(help);
  }

  panel.querySelectorAll('a[data-pilot-mailto]').forEach(function (a) {
    a.setAttribute('href', withReference(a.getAttribute('href'), { campaign_ref: CAMPAIGN, asset_ref: refs.asset_ref }));
  });

  if (isPilotCampaign(refs.campaign_ref)) { setCompact(true, false); }
})();
