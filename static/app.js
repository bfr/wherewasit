// Device preferences are stored in the signed, persistent app session.
(() => {
  const saved = JSON.parse(document.getElementById('saved-preferences').textContent);
  let preferences = saved.values;
  const dialog = document.getElementById('preferences-dialog');
  const form = document.getElementById('preferences-form');
  const country = document.getElementById('preference-country');
  const catalogCountry = document.getElementById('catalog-country');
  const serviceBox = document.getElementById('preference-services');
  const catalogStatus = document.getElementById('catalog-status');
  const names = new Intl.DisplayNames(['en'], {type: 'language'});
  const languageName = code => { try { return names.of(code.toLowerCase()) || code; } catch { return code; } };
  let chosenServices = new Set();
  // Content-warning topics (DoesTheDogDie IDs). The list loads when preferences first open.
  const warningBox = document.getElementById('preference-warnings');
  let chosenWarnings = new Set();
  let warningTopics = null;
  let catalogs = new Map();
  let catalogRevision = 0;
  let filterRevision = 0;
  let filterController;
  let filterTimer;

  function selection(group) {
    return [...form.querySelectorAll(`input[name="${group}"]:checked`)].map(el => el.value);
  }
  function syncPills(root = document) {
    root.querySelectorAll('.checkbox-pill').forEach(label => {
      const input = label.querySelector('input');
      if (input) label.classList.toggle('on', input.checked);
    });
  }
  function updateSummary() {
    const audio = (preferences.audio || []).map(languageName).join(', ') || 'Any';
    const subtitles = (preferences.subtitles || []).map(languageName).join(', ') || 'Any';
    const services = (preferences.services || []).join(', ') || 'no services selected';
    document.getElementById('preferences-summary').textContent = `Now: ${audio} audio · ${subtitles} subtitles · ${services}`;
  }
  function drawServices() {
    const local = catalogs.get(country.value) || [];
    const browsing = catalogs.get(catalogCountry.value) || [];
    const all = new Set([...local, ...browsing, ...chosenServices]);
    const query = document.getElementById('service-search').value.toLowerCase();
    const groups = [['Available in your country', [...all].filter(s => local.includes(s))],
      ['Other countries / saved services', [...all].filter(s => !local.includes(s))]];
    serviceBox.replaceChildren();
    groups.forEach(([heading, services]) => {
      const matches = services.filter(s => s.toLowerCase().includes(query)).sort((a,b) => a.localeCompare(b));
      if (!matches.length) return;
      const h = document.createElement('h3'); h.textContent = heading; serviceBox.append(h);
      matches.forEach(service => {
        const label = document.createElement('label'); label.className = 'pill checkbox-pill';
        const input = document.createElement('input'); input.type = 'checkbox'; input.value = service;
        input.checked = chosenServices.has(service);
        input.addEventListener('change', () => {
          if (input.checked) chosenServices.add(service); else chosenServices.delete(service);
          syncPills(serviceBox);
        });
        label.append(input, document.createTextNode(service)); serviceBox.append(label);
      });
    });
    syncPills(serviceBox);
  }
  function drawWarnings() {
    if (!warningBox) return;
    const status = document.getElementById('warning-status');
    if (!warningTopics) return;
    const words = document.getElementById('warning-search').value.toLowerCase().split(/\s+/).filter(Boolean);
    const hit = t => words.every(w => `${t.name} ${t.question} ${t.category} ${t.keywords}`.toLowerCase().includes(w));
    const chosen = warningTopics.filter(t => chosenWarnings.has(t.id));
    // Without a search: your picks, then every topic by category. With one: only matches.
    const groups = new Map();
    if (!words.length && chosen.length) groups.set('Your picks', chosen);
    warningTopics.filter(hit).forEach(t => { if (!groups.has(t.category)) groups.set(t.category, []); groups.get(t.category).push(t); });
    warningBox.replaceChildren();
    groups.forEach((topics, heading) => {
      const h = document.createElement('h3'); h.textContent = heading; warningBox.append(h);
      topics.forEach(topic => {
        const label = document.createElement('label'); label.className = 'pill checkbox-pill'; label.title = topic.question;
        const input = document.createElement('input'); input.type = 'checkbox'; input.value = topic.id;
        input.checked = chosenWarnings.has(topic.id);
        input.addEventListener('change', () => {
          if (input.checked) chosenWarnings.add(topic.id); else chosenWarnings.delete(topic.id);
          warningBox.querySelectorAll(`input[value="${topic.id}"]`).forEach(el => { el.checked = input.checked; });
          syncPills(warningBox); status.textContent = `${chosenWarnings.size} picked.`;
        });
        label.append(input, document.createTextNode(topic.name)); warningBox.append(label);
      });
    });
    if (!groups.size) status.textContent = 'No topics match.';
    else status.textContent = chosenWarnings.size ? `${chosenWarnings.size} picked.` : 'Nothing picked yet.';
    syncPills(warningBox);
  }
  async function loadWarningTopics() {
    if (!warningBox || warningTopics) return drawWarnings();
    const status = document.getElementById('warning-status');
    status.textContent = 'Loading topics…';
    try {
      const response = await fetch('/api/warning-topics');
      if (!response.ok) throw new Error();
      warningTopics = (await response.json()).topics;
      drawWarnings();
    } catch (_) { status.textContent = 'Could not load topics. Your picks are kept.'; }
  }
  async function loadCatalog() {
    const revision = ++catalogRevision;
    const code = catalogCountry.value;
    catalogStatus.textContent = 'Loading services…';
    try {
      if (!catalogs.has(code)) {
        const response = await fetch(`/api/services?country=${encodeURIComponent(code)}`);
        if (!response.ok) throw new Error('Could not load services. Try another country or try again. Your saved services are kept.');
        const data = await response.json(); catalogs.set(code, data.services);
      }
      if (revision !== catalogRevision) return;
      catalogStatus.textContent = 'Tick the services you have. Browse another country to add more.';
      drawServices();
    } catch (error) {
      if (revision !== catalogRevision) return;
      catalogStatus.textContent = error.message; drawServices();
    }
  }
  // First setup only: suggest a country from the time zone and device language.
  function suggestCountry() {
    const hint = document.getElementById('country-hint');
    const supported = [...country.options].map(o => o.value);
    const nameOf = code => country.querySelector(`option[value="${code}"]`)?.textContent || code;
    let zone = '';
    try { zone = Intl.DateTimeFormat().resolvedOptions().timeZone; } catch (_) {}
    const guess = window.msnoGuessCountry?.(zone, navigator.languages?.length ? navigator.languages : [navigator.language], supported);
    if (!guess?.country) return;
    country.value = guess.country;
    const why = {location: 'your location (time zone)', language: 'your device language'};
    hint.replaceChildren();
    if (!guess.other) {
      hint.textContent = `Suggested from ${why[guess.source]}. You can change it.`;
      return;
    }
    // Language and location disagree: let the person choose.
    hint.append(document.createTextNode('Which country should results be for?'));
    const choices = document.createElement('span'); choices.className = 'country-choices';
    [[guess.country, guess.source], [guess.other.country, guess.other.source]].forEach(([code, source]) => {
      const button = document.createElement('button'); button.type = 'button';
      button.className = 'pill country-choice' + (code === country.value ? ' on' : '');
      button.setAttribute('aria-pressed', String(code === country.value));
      button.textContent = `${nameOf(code)} (${source === 'language' ? 'device language' : 'location'})`;
      button.addEventListener('click', () => {
        country.value = code; country.dispatchEvent(new Event('change'));
        choices.querySelectorAll('button').forEach(b => { const on = b === button; b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on)); });
      });
      choices.append(button);
    });
    hint.append(choices);
  }
  function openPreferences() {
    document.getElementById('preferences-error').textContent = '';
    country.value = preferences.country || 'FI';
    if (!saved.saved) suggestCountry();
    catalogCountry.value = country.value;
    chosenServices = new Set(preferences.services || []);
    chosenWarnings = new Set(preferences.warnings || []);
    const warningSearch = document.getElementById('warning-search'); if (warningSearch) warningSearch.value = '';
    ['audio', 'subtitles'].forEach(group => {
      const values = preferences[group] || [];
      form.querySelectorAll(`input[name="${group}"]`).forEach(el => {el.checked = values.includes(el.value);});
      form.querySelector(`[data-any="${group}"]`).checked = values.length === 0;
    });
    document.getElementById('service-search').value = '';
    document.getElementById('import-hint').hidden = true;
    syncPills(form); drawServices(); dialog.showModal(); loadCatalog(); loadWarningTopics();
  }
  document.getElementById('warning-search')?.addEventListener('input', drawWarnings);
  country.addEventListener('change', () => { catalogCountry.value = country.value; loadCatalog(); });
  catalogCountry.addEventListener('change', loadCatalog);
  document.getElementById('service-search').addEventListener('input', drawServices);
  form.addEventListener('change', event => {
    const group = event.target.closest('[data-language-group]');
    if (!group) return;
    const key = group.dataset.languageGroup;
    const any = group.querySelector('[data-any]');
    if (event.target === any) {
      // Any is exclusive. It cannot be unchecked without choosing a language.
      group.querySelectorAll(`input[name="${key}"]`).forEach(el => {el.checked = false;});
      any.checked = true;
    } else any.checked = selection(key).length === 0;
    syncPills(group);
  });
  let previousServices = [];
  try {
    const value = JSON.parse(localStorage.getItem('msno_selected_services_v1') || '[]');
    if (Array.isArray(value)) previousServices = value.filter(v => typeof v === 'string' && v.length <= 120).slice(0, 60);
  } catch (_) {}
  document.getElementById('import-services').hidden = !previousServices.length;
  document.getElementById('import-services').addEventListener('click', () => {
    previousServices.forEach(service => chosenServices.add(service));
    document.getElementById('import-hint').hidden = false;
    document.getElementById('service-search').value = '';
    drawServices();
  });
  document.getElementById('edit-preferences').addEventListener('click', openPreferences);
  document.getElementById('cancel-preferences').addEventListener('click', async () => {
    if (saved.saved) { dialog.close(); return; }
    // Skipping setup is explicit: any languages, no owned services.
    await savePreferences({country:country.value, audio:[], subtitles:[], services:[], warnings:[]});
  });
  async function savePreferences(values) {
    const button = form.querySelector('[type="submit"]'); button.disabled = true;
    const errorBox = document.getElementById('preferences-error'); errorBox.textContent = '';
    try {
      const response = await fetch('/preferences', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(values)});
      if (!response.ok) throw new Error('Could not save preferences. Please try again.');
      const data = await response.json(); preferences = data.preferences; saved.saved = true;
      saved.install_token = data.install_token || ''; updateInstall();
      updateSummary(); dialog.close();
      if (document.getElementById('filters-form')) resetFilters(false);
    } catch (error) {
      errorBox.textContent = error.message;
      const status = document.getElementById('filter-status');
      if (!dialog.open && status) status.textContent = error.message;
    }
    finally {button.disabled = false;}
  }
  form.addEventListener('submit', event => {
    event.preventDefault();
    savePreferences({country:country.value, audio:selection('audio'), subtitles:selection('subtitles'), services:[...chosenServices], warnings:[...chosenWarnings]});
  });

  const FILTER_KEYS = ['monetizations', 'audio_languages', 'subtitle_languages', 'services', 'only_owned', 'audio_only', 'subtitles_only', 'services_only', 'filters_applied'];
  async function loadRatings(root = document) {
    const target = root.querySelector('[data-ratings-pending]');
    if (!target) return;
    const nodeId = target.dataset.ratingsPending;
    delete target.dataset.ratingsPending;
    try {
      const response = await fetch(`/api/ratings/${encodeURIComponent(nodeId)}`, {cache:'no-store'});
      if (!response.ok) throw new Error('Ratings unavailable');
      const html = new DOMParser().parseFromString(await response.text(), 'text/html');
      const content = html.querySelector('.rating-content');
      if (!content) throw new Error('Ratings unavailable');
      if (target.isConnected) target.replaceChildren(content);
    } catch (_) {
      if (target.isConnected) target.textContent = 'IMDb: Not available · Rotten Tomatoes: Not available';
    }
  }
  async function loadActorDetails(target, nodeId) {
    try {
      const response = await fetch(`/api/cast-details/${encodeURIComponent(nodeId)}`, {cache:'no-store'});
      if (!response.ok || !target.isConnected) return;
      const data = await response.json();
      if (!target.isConnected) return;
      const attribution = target.querySelector('.photo-credits');
      for (const actor of data.actors || []) {
        const card = Array.from(target.querySelectorAll('[data-actor-id]')).find(el => el.dataset.actorId === actor.id);
        if (!card) continue;
        const name = card.querySelector('.person-link').textContent.trim();
        if (actor.known_for && /^tt\d{7,12}$/.test(actor.known_for_imdb || '')) {
          const known = card.querySelector('.actor-known');
          const link = document.createElement('a'); link.className = 'known-title-link';
          // "from Speed" / "as Jack Traven": "from" says this is another title, not this one.
          const label = document.createElement('span'); label.className = 'known-label'; label.textContent = 'from ';
          link.append(label, actor.known_for); link.title = `Known from ${actor.known_for}. Check availability`;
          const params = new URLSearchParams({title:actor.known_for,type:'ANY',back:location.pathname+location.search+'#detail'});
          link.href = `/resolve/${encodeURIComponent(actor.known_for_imdb)}?${params}`;
          known.replaceChildren(link);
          if (actor.known_role) {
            const role = document.createElement('span'); role.className = 'known-role';
            role.textContent = `as ${actor.known_role}`; role.title = `as ${actor.known_role} in ${actor.known_for}`;
            known.append(role);
          }
          known.hidden = false;
          attribution.hidden = false;
        }
        if (actor.photo && actor.photo_source) {
          const image = document.createElement('img');
          image.src = actor.photo; image.alt = ''; image.width = 72; image.height = 72;
          image.loading = 'lazy'; image.referrerPolicy = 'no-referrer';
          image.addEventListener('error', () => image.remove(), {once:true});
          card.querySelector('.actor-face').append(image);
          const item = document.createElement('li');
          const source = document.createElement('a');
          source.href = actor.photo_source; source.textContent = `${name}: ${actor.photo_author}`;
          source.target = '_blank'; source.rel = 'noopener noreferrer';
          item.append(source, document.createTextNode(' · '));
          if (actor.photo_license_url) {
            const license = document.createElement('a');
            license.href = actor.photo_license_url; license.textContent = actor.photo_license;
            license.target = '_blank'; license.rel = 'noopener noreferrer'; item.append(license);
          } else item.append(document.createTextNode(actor.photo_license));
          attribution.querySelector('ul').append(item); attribution.hidden = false;
        }
      }
    } catch (_) { /* Optional portraits never interrupt the cast links. */ }
  }
  async function loadEpisodes(root = document) {
    const target = root.querySelector('[data-episodes-pending]');
    if (!target) return;
    const nodeId = target.dataset.episodesPending;
    delete target.dataset.episodesPending;
    try {
      const response = await fetch(`/api/episodes/${encodeURIComponent(nodeId)}`, {cache:'no-store'});
      if (!response.ok) return;
      const content = new DOMParser().parseFromString(await response.text(), 'text/html').querySelector('.episodes-content');
      if (content && target.isConnected) target.replaceChildren(content);
    } catch (_) { /* Optional: availability works without it. */ }
  }
  async function loadSimilar(root = document) {
    const target = root.querySelector('[data-similar-pending]');
    if (!target) return;
    const nodeId = target.dataset.similarPending;
    delete target.dataset.similarPending;
    try {
      const params = new URLSearchParams({back: location.pathname + location.search + '#detail'});
      const response = await fetch(`/api/similar/${encodeURIComponent(nodeId)}?${params}`, {cache:'no-store'});
      if (!response.ok) throw new Error('Similar titles unavailable');
      const content = new DOMParser().parseFromString(await response.text(), 'text/html').querySelector('.similar-content');
      if (content && target.isConnected) target.replaceChildren(content);
    } catch (_) {
      if (target.isConnected) { target.textContent = 'Similar titles temporarily unavailable.'; target.dataset.similarPending = nodeId; }  // Retry on next open.
    }
  }
  async function loadFacts(root = document) {
    const target = root.querySelector('[data-facts-pending]');
    if (!target) return;
    const nodeId = target.dataset.factsPending;
    delete target.dataset.factsPending;
    try {
      const response = await fetch(`/api/facts/${encodeURIComponent(nodeId)}`, {cache:'no-store'});
      if (!response.ok) throw new Error('Facts unavailable');
      const content = new DOMParser().parseFromString(await response.text(), 'text/html').querySelector('.facts-content');
      if (content && content.children.length && target.isConnected) { target.replaceChildren(content); target.hidden = false; }
    } catch (_) {
      if (target.isConnected) target.dataset.factsPending = nodeId;  // Optional: stays hidden, retried on next open.
    }
  }
  async function loadWarnings(root = document) {
    const target = root.querySelector('[data-warnings-pending]');
    if (!target) return;
    const nodeId = target.dataset.warningsPending;
    delete target.dataset.warningsPending;
    try {
      const response = await fetch(`/api/warnings/${encodeURIComponent(nodeId)}`, {cache:'no-store'});
      if (!response.ok) throw new Error('Content warnings unavailable');
      const content = new DOMParser().parseFromString(await response.text(), 'text/html').querySelector('.warnings-content');
      if (content && target.isConnected) target.replaceChildren(content);
    } catch (_) {
      if (target.isConnected) { target.textContent = 'Content warnings temporarily unavailable.'; target.dataset.warningsPending = nodeId; }  // Retry on next open.
    }
  }
  // Your picked warnings on the first search results: one request for all of them.
  async function loadWarningBadges() {
    const slots = [...document.querySelectorAll('[data-warning-badge]')];
    if (!slots.length) return;
    try {
      const ids = slots.map(s => s.dataset.warningBadge).join(',');
      const response = await fetch(`/api/warning-badges?ids=${encodeURIComponent(ids)}`, {cache:'no-store'});
      if (!response.ok) return;
      const {badges} = await response.json();
      slots.forEach(slot => {
        const answers = badges[slot.dataset.warningBadge];
        if (!answers || !answers.length) return;
        const hits = answers.filter(a => a.answer !== 'No');
        const chip = (text, kind) => { const c = document.createElement('span'); c.className = `warning-answer warning-${kind}`; c.textContent = text; return c; };
        // Only what hits your picks; all clear says so once.
        if (!hits.length) slot.append(chip('None of your warnings', 'no'));
        hits.forEach(a => slot.append(chip(`${a.name}: ${a.answer}`, a.answer.toLowerCase())));
        slot.title = answers.map(a => `${a.name}: ${a.answer}`).join('\n');
      });
      // Their terms: the credit is visible wherever their data appears.
      const list = slots[0].closest('.results');
      if (list && document.querySelector('.result-warnings:not(:empty)') && !list.parentElement.querySelector('.badge-credit')) {
        const credit = document.createElement('p'); credit.className = 'credits-note badge-credit';
        const link = document.createElement('a'); link.href = 'https://www.doesthedogdie.com'; link.target = '_blank'; link.rel = 'noopener noreferrer';
        link.textContent = 'Powered by DoesTheDogDie.com';
        credit.append('Your warnings, from community votes that may be incomplete. ', link);
        list.after(credit);
      }
    } catch (_) { /* Optional. */ }
  }
  // Title search with warnings chosen: check the results, hide those that fail, mark unknowns.
  async function loadWarningFilter() {
    const list = document.querySelector('.results[data-warning-filter]');
    if (!list) return;
    const {topics, answer} = JSON.parse(list.dataset.warningFilter);
    const slots = [...list.querySelectorAll('[data-warning-check]')].slice(0, 8);
    const note = document.createElement('p'); note.className = 'credits-note warning-filter-note';
    note.textContent = 'Checking content warnings…'; list.before(note);
    try {
      const params = new URLSearchParams({ids: slots.map(s => s.dataset.warningCheck).join(','), answer});
      topics.forEach(t => params.append('topic', t));
      const response = await fetch(`/api/warning-check?${params}`, {cache:'no-store'});
      if (!response.ok) throw new Error();
      const {results} = await response.json();
      let hidden = 0;
      const chip = (text, kind) => { const c = document.createElement('span'); c.className = `warning-answer warning-${kind}`; c.textContent = text; return c; };
      slots.forEach(slot => {
        const result = results[slot.dataset.warningCheck];
        const row = slot.closest('.result-form');
        if (!result) { slot.append(chip('Not checked', 'unknown')); return; }
        if (result.status === 'fail') { row.classList.add('warning-hidden'); row.hidden = true; hidden++; slot.append(chip(`${result.hits.join(', ')}: ${answer === 'No' ? 'in it' : 'not in it'}`, 'yes')); }
        else if (result.status === 'pass') slot.append(chip(answer === 'No' ? 'Clear of your search' : 'Has them all', 'no'));
        else slot.append(chip(`Unsure: ${result.note}`, 'unknown'));
      });
      list.querySelectorAll('[data-warning-check]').forEach((slot, i) => { if (i >= 8) slot.append(chip('Not checked', 'unknown')); });
      note.replaceChildren(hidden ? `Hid ${hidden} title${hidden === 1 ? '' : 's'} that ${hidden === 1 ? "doesn't" : "don't"} match. ` : 'Checked the first 8 results. ');
      if (hidden) {
        const show = document.createElement('button'); show.type = 'button'; show.className = 'link-button'; show.textContent = 'Show them';
        show.addEventListener('click', () => { list.querySelectorAll('.warning-hidden').forEach(r => { r.hidden = false; }); show.remove(); });
        note.append(show, '. ');
      }
      const link = document.createElement('a'); link.href = 'https://www.doesthedogdie.com'; link.target = '_blank'; link.rel = 'noopener noreferrer';
      link.textContent = 'Powered by DoesTheDogDie.com'; note.append('Community votes, may be incomplete. ', link);
    } catch (_) { note.textContent = 'Content warnings could not be checked right now; nothing is hidden.'; }
  }
  async function loadCredits(root = document) {
    const target = root.querySelector('[data-credits-pending]');
    if (!target) return;
    const nodeId = target.dataset.creditsPending;
    delete target.dataset.creditsPending;
    try {
      const params = new URLSearchParams({return_to:location.pathname + location.search + '#detail'});
      const response = await fetch(`/api/credits/${encodeURIComponent(nodeId)}?${params}`, {cache:'no-store'});
      if (!response.ok) throw new Error('Credits unavailable');
      const html = new DOMParser().parseFromString(await response.text(), 'text/html');
      const content = html.querySelector('.credits-content');
      if (!content) throw new Error('Credits unavailable');
      if (target.isConnected) {
        target.replaceChildren(content);
        loadActorDetails(target, nodeId);
      }
    } catch (_) {
      if (target.isConnected) target.textContent = 'Cast and crew temporarily unavailable.';
    }
  }
  async function applyFilters(url) {
    const revision = ++filterRevision;
    if (filterController) filterController.abort();
    filterController = new AbortController();
    const detail = document.getElementById('detail');
    const status = document.getElementById('filter-status');
    detail.setAttribute('aria-busy','true'); detail.classList.add('updating');
    if (status) status.textContent = 'Updating results…';
    try {
      const response = await fetch(url, {signal:filterController.signal});
      if (!response.ok) throw new Error('Could not update results. Check your connection and try again.');
      const html = new DOMParser().parseFromString(await response.text(), 'text/html');
      const next = html.getElementById('detail');
      if (!next) throw new Error('Could not update results. Reload the page to sign in or try again.');
      if (revision !== filterRevision) return;
      // API errors are rendered by Flask outside the detail section.
      const error = html.querySelector('.error');
      if (error) throw new Error(error.textContent);
      const focused = document.activeElement;
      const activeName = focused?.name, activeValue = focused?.value;
      const openSections = new Set([...detail.querySelectorAll('details[data-keep][open]')].map(el => el.dataset.keep));
      detail.replaceWith(next); syncPills(next);
      loadRatings(next);
      next.querySelectorAll('details[data-keep]').forEach(el => { if (openSections.has(el.dataset.keep)) el.open = true; });
      if (activeName) {
        const replacement = [...next.querySelectorAll('input')].find(el => el.name === activeName && el.value === activeValue);
        replacement?.focus({preventScroll:true});
      }
      history.replaceState(null, '', url);
      loadCredits(next); loadEpisodes(next);
      document.getElementById('filter-status').textContent = '';
    } catch (error) {
      if (error.name === 'AbortError' || revision !== filterRevision) return;
      if (status) status.textContent = `${error.message} Results below have not been updated. Use “Retry filters” to try again.`;
      detail.classList.add('filter-failed');
    } finally {
      if (revision === filterRevision) {detail.removeAttribute('aria-busy'); detail.classList.remove('updating');}
    }
  }
  function filterURL() {
    const current = document.getElementById('filters-form');
    return `${location.pathname}?${new URLSearchParams(new FormData(current))}`;
  }
  function resetFilters(unrestricted) {
    clearTimeout(filterTimer);
    const url = new URL(filterURL(), location.origin);
    FILTER_KEYS.forEach(key => url.searchParams.delete(key));
    if (unrestricted) {
      url.searchParams.set('filters_applied','1');
      document.querySelectorAll('input[name="monetizations"]').forEach(el => url.searchParams.append('monetizations',el.value));
    }
    applyFilters(url.pathname + url.search);
  }
  document.addEventListener('change', event => {
    if (!event.target.closest('#filters-form')) return;
    syncPills(event.target.closest('#filters-form'));
    // Invalidate any older request immediately, including while debouncing.
    ++filterRevision; filterController?.abort(); clearTimeout(filterTimer);
    document.getElementById('filter-status').textContent = 'Selections changed. Updating results…';
    filterTimer = setTimeout(() => applyFilters(filterURL()), 180);
  });
  document.addEventListener('submit', event => {
    if (event.target.id === 'filters-form') {event.preventDefault(); clearTimeout(filterTimer); applyFilters(filterURL());}
    if (event.target.matches('.result-form')) {
      const overlay = document.getElementById('loading-overlay'); if (overlay) overlay.hidden = false;
    }
  });
  // Long descriptions show three lines until tapped.
  function toggleSynopsis(el) { el.setAttribute('aria-expanded', String(el.classList.toggle('open'))); }
  document.addEventListener('keydown', event => {
    const synopsis = event.target.closest?.('.hero-synopsis');
    if (synopsis && (event.key === 'Enter' || event.key === ' ')) { event.preventDefault(); toggleSynopsis(synopsis); }
  });
  document.addEventListener('click', event => {
    const synopsis = event.target.closest?.('.hero-synopsis');
    if (synopsis) toggleSynopsis(synopsis);
    if (event.target.id === 'filters-reset') resetFilters(false);
    if (event.target.id === 'filters-all') resetFilters(true);
    if (event.target.id === 'filters-save-defaults') {
      const filters = document.getElementById('filters-form');
      const values = name => [...filters.querySelectorAll(`input[name="${name}"]:checked`)].map(el => el.value);
      // Save only language defaults; service ownership stays in My preferences.
      savePreferences({...preferences, country:preferences.country || 'FI',
        audio:values('audio_languages'), subtitles:values('subtitle_languages')});
    }
    if (event.target.id === 'filters-retry') {clearTimeout(filterTimer); applyFilters(filterURL());}
  });
  window.addEventListener('pageshow', () => {
    const overlay = document.getElementById('loading-overlay'); if (overlay) overlay.hidden = true;
    syncPills();
  });
  window.addEventListener('popstate', () => location.reload());
  // ── Install as an app ──
  // The installed app starts from a link that carries the saved preferences, because on
  // iPhone a Home Screen app does not share Safari's cookies. The server applies them once.
  let installPrompt = null;
  const installCard = document.getElementById('install-card');
  const standalone = matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  const ua = navigator.userAgent;
  const isIOS = /iPhone|iPad|iPod/.test(ua) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const isMacSafari = !isIOS && /Macintosh/.test(ua) && /Safari\//.test(ua) && !/Chrome|Chromium|Edg|Firefox/.test(ua);
  function installDismissed() { try { return localStorage.getItem('msno_install_dismissed') === '1'; } catch (_) { return false; } }
  function updateInstall() {
    const token = saved.install_token || '';
    document.getElementById('manifest-link')?.setAttribute('href', '/manifest.webmanifest' + (token ? `?p=${encodeURIComponent(token)}` : ''));
    if (!installCard) return;
    const how = installPrompt ? 'button' : isIOS ? 'ios' : isMacSafari ? 'mac' : '';
    const show = saved.saved && !standalone && !installDismissed() && how;
    installCard.hidden = !show;
    if (!show) return;
    document.getElementById('install-app').hidden = how !== 'button';
    document.getElementById('install-text').textContent = {
      button: 'Save it as a PWA app. Your preferences come along.',
      ios: 'Tap Share, then “Add to Home Screen”. Your preferences come along.',
      mac: 'In Safari, choose File › Add to Dock. Your preferences come along.',
    }[how];
    // Safari installs the page that is open, so put the start link in the address.
    if ((how === 'ios' || how === 'mac') && token && location.pathname === '/') {
      history.replaceState(null, '', `/?install=${encodeURIComponent(token)}`);
    }
  }
  window.addEventListener('beforeinstallprompt', event => { event.preventDefault(); installPrompt = event; updateInstall(); });
  window.addEventListener('appinstalled', () => { installPrompt = null; if (installCard) installCard.hidden = true; });
  document.getElementById('install-app')?.addEventListener('click', async () => {
    if (!installPrompt) return;
    installPrompt.prompt();
    await installPrompt.userChoice.catch(() => null);
    installPrompt = null; updateInstall();
  });
  document.getElementById('install-dismiss')?.addEventListener('click', () => {
    try { localStorage.setItem('msno_install_dismissed', '1'); } catch (_) {}
    installCard.hidden = true;
    if (location.search.includes('install=')) history.replaceState(null, '', '/');
  });
  updateInstall();
  updateSummary(); syncPills();
  loadRatings();
  loadCredits(); loadEpisodes(); loadWarningBadges(); loadWarningFilter();
  // "Similar titles, full cast and other fun" loads when first opened. (toggle does not bubble.)
  document.addEventListener('toggle', event => {
    if (event.target.matches?.('details.extras') && event.target.open) { loadSimilar(event.target); loadFacts(event.target); }
    if (event.target.matches?.('details.content-warnings') && event.target.open) loadWarnings(event.target);
  }, true);

  // ── Search suggestions while typing ──
  const searchInput = document.querySelector('.search input[name="title"]');
  const suggestionList = document.getElementById('suggestions');
  if (searchInput && suggestionList) {
    let suggestTimer = 0, suggestController = null, active = -1;
    const items = () => [...suggestionList.querySelectorAll('[role="option"]')];
    const close = () => { suggestionList.hidden = true; searchInput.setAttribute('aria-expanded', 'false'); searchInput.removeAttribute('aria-activedescendant'); active = -1; };
    const highlight = index => {
      const list = items(); active = list.length ? (index + list.length) % list.length : -1;
      list.forEach((el, i) => el.setAttribute('aria-selected', String(i === active)));
      if (active >= 0) { searchInput.setAttribute('aria-activedescendant', list[active].id); list[active].scrollIntoView({block: 'nearest'}); }
    };
    const titleURL = t => '/?' + new URLSearchParams({action: 'availability', title: searchInput.value.trim(), selected_title: t.title,
      selected_object_type: t.type, selected_description: t.description || '', selected_poster_url: t.poster || '', selected_node_id: t.node_id});
    const open = t => { const overlay = document.getElementById('loading-overlay'); if (overlay) overlay.hidden = false; location.href = titleURL(t); };
    // Titles first, then a "People" section (loaded separately, so titles never wait for it).
    let shownTitles = [], shownPeople = [];
    function option(id, onOpen) {
      const li = document.createElement('li'); li.id = id; li.setAttribute('role', 'option'); li.setAttribute('aria-selected', 'false');
      li.addEventListener('mousedown', event => event.preventDefault());  // Keep focus in the box.
      li.addEventListener('click', onOpen);
      return li;
    }
    function draw() {
      // With people found, 4 titles and 3 people, so both fit on a phone without scrolling.
      const titles = shownPeople.length ? shownTitles.slice(0, 4) : shownTitles;
      const rows = titles.map((t, i) => {
        const li = option(`suggestion-${i}`, () => open(t));
        const poster = document.createElement('span'); poster.className = 'suggestion-poster';
        if (t.poster) poster.style.backgroundImage = `url("${t.poster.replace('{profile}', 's166').replace('{format}', 'webp').replace('/s718/', '/s166/')}")`;
        const text = document.createElement('span'); text.className = 'suggestion-text';
        const name = document.createElement('span'); name.className = 'suggestion-title'; name.textContent = t.title;
        const meta = document.createElement('span'); meta.className = 'suggestion-meta'; meta.textContent = `${t.year} · ${t.type === 'MOVIE' ? 'Film' : 'Series'}`;
        text.append(name, meta); li.append(poster, text);
        return li;
      });
      if (shownPeople.length) {
        const head = document.createElement('li'); head.className = 'suggestion-heading'; head.setAttribute('role', 'presentation'); head.textContent = 'People';
        head.addEventListener('mousedown', event => event.preventDefault());
        rows.push(head);
        shownPeople.slice(0, 3).forEach((p, i) => {
          const li = option(`suggestion-person-${i}`, () => { const overlay = document.getElementById('loading-overlay'); if (overlay) overlay.hidden = false; location.href = p.url; });
          const face = document.createElement('span'); face.className = 'suggestion-poster suggestion-face'; face.textContent = p.name.slice(0, 1);
          const text = document.createElement('span'); text.className = 'suggestion-text';
          const name = document.createElement('span'); name.className = 'suggestion-title'; name.textContent = p.name;
          const meta = document.createElement('span'); meta.className = 'suggestion-meta';
          meta.textContent = [p.role === 'DIRECTOR' ? 'Director' : 'Actor', p.description].filter(Boolean).join(' · ');
          text.append(name, meta); li.append(face, text);
          rows.push(li);
        });
      }
      suggestionList.replaceChildren(...rows);
      const any = rows.length > 0;
      suggestionList.hidden = !any; searchInput.setAttribute('aria-expanded', String(any)); active = -1;
    }
    let peopleController = null;
    searchInput.addEventListener('input', () => {
      clearTimeout(suggestTimer); suggestController?.abort(); peopleController?.abort();
      const q = searchInput.value.trim();
      if (q.length < 2) { shownTitles = []; shownPeople = []; close(); return; }
      suggestTimer = setTimeout(async () => {
        suggestController = new AbortController(); peopleController = new AbortController();
        const titles = fetch(`/api/suggest?${new URLSearchParams({q})}`, {signal: suggestController.signal})
          .then(r => r.ok ? r.json() : {titles: []}).then(data => { if (searchInput.value.trim() === q) { shownTitles = data.titles || []; draw(); } });
        const people = fetch(`/api/suggest-people?${new URLSearchParams({q})}`, {signal: peopleController.signal})
          .then(r => r.ok ? r.json() : {people: []}).then(data => { if (searchInput.value.trim() === q) { shownPeople = data.people || []; draw(); } });
        await Promise.allSettled([titles, people]);  // Typing on: suggestions are optional.
      }, 200);
    });
    searchInput.addEventListener('keydown', event => {
      if (suggestionList.hidden) return;
      if (event.key === 'ArrowDown') { event.preventDefault(); highlight(active + 1); }
      else if (event.key === 'ArrowUp') { event.preventDefault(); highlight(active - 1); }
      else if (event.key === 'Escape') close();
      else if (event.key === 'Enter' && active >= 0) { event.preventDefault(); items()[active].click(); }
    });
    searchInput.addEventListener('blur', () => { clearTimeout(suggestTimer); suggestController?.abort(); peopleController?.abort(); setTimeout(close, 100); });
    searchInput.form.addEventListener('submit', close);
  }
  if (!saved.saved) openPreferences();
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/sw.js', {scope:'/', updateViaCache:'none'}).catch(console.warn);
  }
})();
