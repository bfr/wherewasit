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
      label.classList.toggle('on', label.querySelector('input').checked);
    });
  }
  function updateSummary() {
    const audio = (preferences.audio || []).map(languageName).join(', ') || 'Any';
    const subtitles = (preferences.subtitles || []).map(languageName).join(', ') || 'Any';
    const services = (preferences.services || []).join(', ') || 'None selected';
    document.getElementById('preferences-summary').textContent = `Prefer audio: ${audio} · Subtitles: ${subtitles} · My services: ${services}`;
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
  function openPreferences() {
    document.getElementById('preferences-error').textContent = '';
    country.value = preferences.country || 'FI';
    if (!saved.saved) {
      const region = (navigator.language.split('-')[1] || '').toUpperCase();
      if ([...country.options].some(o => o.value === region)) {
        country.value = region;
        document.getElementById('country-hint').textContent = 'Country suggested from your browser language. Check it is correct; you can change it.';
      }
    }
    catalogCountry.value = country.value;
    chosenServices = new Set(preferences.services || []);
    ['audio', 'subtitles'].forEach(group => {
      const values = preferences[group] || [];
      form.querySelectorAll(`input[name="${group}"]`).forEach(el => {el.checked = values.includes(el.value);});
      form.querySelector(`[data-any="${group}"]`).checked = values.length === 0;
    });
    document.getElementById('service-search').value = '';
    document.getElementById('import-hint').hidden = true;
    syncPills(form); drawServices(); dialog.showModal(); loadCatalog();
  }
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
    await savePreferences({country:country.value, audio:[], subtitles:[], services:[]});
  });
  async function savePreferences(values) {
    const button = form.querySelector('[type="submit"]'); button.disabled = true;
    const errorBox = document.getElementById('preferences-error'); errorBox.textContent = '';
    try {
      const response = await fetch('/preferences', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(values)});
      if (!response.ok) throw new Error('Could not save preferences. Please try again.');
      const data = await response.json(); preferences = data.preferences; saved.saved = true;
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
    savePreferences({country:country.value, audio:selection('audio'), subtitles:selection('subtitles'), services:[...chosenServices]});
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
      const openServices = detail.querySelector('.service-filter')?.open;
      const openFilters = detail.querySelector('.filter-panel')?.open;
      detail.replaceWith(next); syncPills(next);
      loadRatings(next);
      if (openFilters) next.querySelector('.filter-panel').open = true;
      if (openServices) next.querySelector('.service-filter').open = true;
      if (activeName) {
        const replacement = [...next.querySelectorAll('input')].find(el => el.name === activeName && el.value === activeValue);
        replacement?.focus({preventScroll:true});
      }
      history.replaceState(null, '', url);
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
  document.addEventListener('click', event => {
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
  updateSummary(); syncPills();
  loadRatings();
  if (!saved.saved) openPreferences();
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/sw.js', {scope:'/', updateViaCache:'none'}).catch(console.warn);
  }
})();
