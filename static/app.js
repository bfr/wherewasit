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
  let portraitPeek;
  function hidePortraitPeek() { portraitPeek?.remove(); portraitPeek = null; }
  window.addEventListener('scroll', hidePortraitPeek, true);
  window.addEventListener('resize', hidePortraitPeek);
  function attachPortraitPreview(face, image, actor, name) {
    const button = document.createElement('button');
    button.type = 'button'; button.className = 'actor-photo-button';
    button.setAttribute('aria-label', `Enlarge photo of ${name}`);
    button.setAttribute('aria-haspopup', 'dialog');
    face.replaceWith(button); button.append(face);
    function peek() {
      if (!image.complete || !image.naturalWidth) return;
      hidePortraitPeek();
      portraitPeek = document.createElement('div'); portraitPeek.className = 'portrait-peek';
      portraitPeek.setAttribute('aria-hidden','true');
      const enlarged = image.cloneNode(); enlarged.removeAttribute('loading');
      portraitPeek.append(enlarged); document.body.append(portraitPeek);
      const rect = button.getBoundingClientRect();
      const width = portraitPeek.offsetWidth, height = portraitPeek.offsetHeight;
      portraitPeek.style.left = `${Math.max(8,Math.min(rect.left,innerWidth-width-8))}px`;
      portraitPeek.style.top = `${Math.max(8,rect.top-height-8 >= 8 ? rect.top-height-8 : Math.min(rect.bottom+8,innerHeight-height-8))}px`;
    }
    button.addEventListener('pointerenter', () => { if (matchMedia('(hover: hover) and (pointer: fine)').matches) peek(); });
    button.addEventListener('pointerleave', hidePortraitPeek);
    button.addEventListener('focus', peek);
    button.addEventListener('blur', hidePortraitPeek);
    button.addEventListener('keydown', event => { if (event.key === 'Escape') hidePortraitPeek(); });
    button.addEventListener('click', () => {
      hidePortraitPeek();
      const modal = document.createElement('dialog'); modal.className = 'portrait-dialog';
      modal.setAttribute('aria-label', `Portrait of ${name}`);
      const close = document.createElement('button'); close.type = 'button'; close.className = 'portrait-close';
      close.textContent = 'Close'; close.addEventListener('click', () => modal.close());
      const enlarged = image.cloneNode(); enlarged.alt = name; enlarged.removeAttribute('loading');
      enlarged.removeAttribute('width'); enlarged.removeAttribute('height');
      const caption = document.createElement('p'); caption.textContent = name;
      const credit = document.createElement('a'); credit.href = actor.photo_source;
      credit.textContent = `${actor.photo_author} · ${actor.photo_license}`;
      credit.target = '_blank'; credit.rel = 'noopener noreferrer';
      modal.append(close,enlarged,caption,credit); document.body.append(modal);
      modal.addEventListener('click', event => { if (event.target === modal) modal.close(); });
      modal.addEventListener('close', () => { modal.remove(); hidePortraitPeek(); }, {once:true});
      modal.showModal();
    });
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
          link.textContent = actor.known_for; link.title = `Known for ${actor.known_for}. Check availability`;
          const params = new URLSearchParams({title:actor.known_for,type:'ANY',back:location.pathname+location.search+'#detail'});
          link.href = `/resolve/${encodeURIComponent(actor.known_for_imdb)}?${params}`;
          known.replaceChildren(link);
          known.hidden = false;
          attribution.hidden = false;
        }
        if (actor.photo && actor.photo_source) {
          const image = document.createElement('img');
          image.src = actor.photo; image.alt = ''; image.width = 72; image.height = 72;
          image.loading = 'lazy'; image.referrerPolicy = 'no-referrer';
          image.addEventListener('error', () => image.remove(), {once:true});
          const face = card.querySelector('.actor-face'); face.append(image);
          attachPortraitPreview(face,image,actor,name);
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
      if (!response.ok) return;
      const content = new DOMParser().parseFromString(await response.text(), 'text/html').querySelector('.similar-content');
      if (content && target.isConnected) target.replaceChildren(content);
    } catch (_) { /* Optional: the page works without it. */ }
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
      loadCredits(next); loadSimilar(next); loadEpisodes(next);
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
  loadCredits(); loadSimilar(); loadEpisodes();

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
    function show(titles) {
      suggestionList.replaceChildren(...titles.map((t, i) => {
        const li = document.createElement('li'); li.id = `suggestion-${i}`; li.setAttribute('role', 'option'); li.setAttribute('aria-selected', 'false');
        const poster = document.createElement('span'); poster.className = 'suggestion-poster';
        if (t.poster) poster.style.backgroundImage = `url("${t.poster.replace('{profile}', 's166').replace('{format}', 'webp').replace('/s718/', '/s166/')}")`;
        const text = document.createElement('span'); text.className = 'suggestion-text';
        const name = document.createElement('span'); name.className = 'suggestion-title'; name.textContent = t.title;
        const meta = document.createElement('span'); meta.className = 'suggestion-meta'; meta.textContent = `${t.year} · ${t.type === 'MOVIE' ? 'Film' : 'Series'}`;
        text.append(name, meta); li.append(poster, text);
        li.addEventListener('mousedown', event => event.preventDefault());  // Keep focus in the box.
        li.addEventListener('click', () => open(t));
        return li;
      }));
      suggestionList.hidden = !titles.length; searchInput.setAttribute('aria-expanded', String(!!titles.length)); active = -1;
      suggestionList._titles = titles;
    }
    searchInput.addEventListener('input', () => {
      clearTimeout(suggestTimer); suggestController?.abort();
      const q = searchInput.value.trim();
      if (q.length < 2) { close(); return; }
      suggestTimer = setTimeout(async () => {
        suggestController = new AbortController();
        try {
          const response = await fetch(`/api/suggest?${new URLSearchParams({q})}`, {signal: suggestController.signal});
          if (!response.ok) return;
          const data = await response.json();
          if (searchInput.value.trim() === q) show(data.titles || []);
        } catch (_) { /* Typing on: suggestions are optional. */ }
      }, 200);
    });
    searchInput.addEventListener('keydown', event => {
      if (suggestionList.hidden) return;
      if (event.key === 'ArrowDown') { event.preventDefault(); highlight(active + 1); }
      else if (event.key === 'ArrowUp') { event.preventDefault(); highlight(active - 1); }
      else if (event.key === 'Escape') close();
      else if (event.key === 'Enter' && active >= 0) { event.preventDefault(); open(suggestionList._titles[active]); }
    });
    searchInput.addEventListener('blur', () => { clearTimeout(suggestTimer); suggestController?.abort(); setTimeout(close, 100); });
    searchInput.form.addEventListener('submit', close);
  }
  if (!saved.saved) openPreferences();
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/sw.js', {scope:'/', updateViaCache:'none'}).catch(console.warn);
  }
})();
