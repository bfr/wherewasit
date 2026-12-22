// "Search by content warning": a searchable multi-select over DoesTheDogDie topics, part of the
// main search form. Chosen topics become chips and hidden inputs there; with warnings chosen the
// title is optional (no title = search titles checked here). Topics load when first opened.
(() => {
  let topics = null;
  async function loadTopics() {
    if (topics) return topics;
    const response = await fetch('/api/warning-topics');
    if (!response.ok) throw new Error('Could not load warnings');
    topics = (await response.json()).topics;
    return topics;
  }
  function setup(details) {
    const form = details.querySelector('.warning-filter-form');
    const mainForm = document.getElementById('search-form');
    const titleInput = mainForm.querySelector('input[name="title"]');
    const summary = details.querySelector('summary');
    const search = form.querySelector('.wf-search');
    const list = form.querySelector('.wf-options');
    const chips = form.querySelector('.wf-chosen');
    const picks = JSON.parse(form.dataset.picks || '[]');
    const chosen = new Set(JSON.parse(form.dataset.selected || '[]'));
    let active = -1, shown = [];
    const byId = id => topics.find(t => t.id === id);

    function drawChips() {
      chips.replaceChildren();
      mainForm.querySelectorAll('input[name="topic"]').forEach(el => el.remove());
      chosen.forEach(id => {
        const topic = byId(id); if (!topic) return;
        const chip = document.createElement('button'); chip.type = 'button'; chip.className = 'pill wf-chip';
        chip.textContent = topic.name; chip.setAttribute('aria-label', `Remove ${topic.name}`);
        chip.addEventListener('click', () => { chosen.delete(id); drawChips(); drawList(); search.focus(); });
        const hidden = document.createElement('input'); hidden.type = 'hidden'; hidden.name = 'topic'; hidden.value = id;
        chips.append(chip); mainForm.append(hidden);
      });
      titleInput.required = chosen.size === 0;  // Warnings alone are a search too.
      titleInput.placeholder = chosen.size ? 'Title (optional)' : 'Search a film or series';
      summary.textContent = 'Search by content warning' + (chosen.size ? ` · ${chosen.size} chosen` : '');
    }
    function drawList() {
      if (!topics) return;  // Still loading.
      const words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
      const hit = t => words.every(w => `${t.name} ${t.question} ${t.category} ${t.keywords}`.toLowerCase().includes(w));
      // Empty box: your Preferences picks first, then everything. Typing: matches only.
      const ordered = words.length ? topics.filter(hit) : [...topics.filter(t => picks.includes(t.id)), ...topics.filter(t => !picks.includes(t.id))];
      shown = ordered.slice(0, 40);
      list.replaceChildren(...shown.map((t, i) => {
        const li = document.createElement('li'); li.setAttribute('role', 'option'); li.id = `wf-opt-${t.id}`;
        li.setAttribute('aria-selected', String(chosen.has(t.id)));
        li.className = (chosen.has(t.id) ? 'on' : '') + (i === active ? ' active' : '');
        li.textContent = t.name;
        const small = document.createElement('small'); small.textContent = picks.includes(t.id) && !words.length ? 'your pick' : t.category; li.append(small);
        li.addEventListener('mousedown', e => { e.preventDefault(); toggle(t.id); });
        return li;
      }));
      if (!shown.length) { const li = document.createElement('li'); li.className = 'empty'; li.textContent = 'No warnings match.'; list.append(li); }
      open(true);
    }
    function toggle(id) {
      if (chosen.has(id)) chosen.delete(id); else if (chosen.size < 10) chosen.add(id);
      drawChips(); drawList();
    }
    function open(on) { list.hidden = !on; search.setAttribute('aria-expanded', String(on)); }

    search.addEventListener('focus', () => topics && drawList());
    search.addEventListener('input', () => { active = -1; drawList(); });
    search.addEventListener('blur', () => setTimeout(() => open(false), 120));
    search.addEventListener('keydown', e => {
      if (!topics) return;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault(); if (list.hidden) drawList();
        active = Math.max(0, Math.min(shown.length - 1, active + (e.key === 'ArrowDown' ? 1 : -1)));
        drawList(); search.setAttribute('aria-activedescendant', shown[active] ? `wf-opt-${shown[active].id}` : '');
      } else if (e.key === 'Enter') {
        // Enter picks the highlighted (or only) warning; with nothing to pick, it searches.
        const target = shown[active] || (shown.length === 1 ? shown[0] : null);
        if (target && !list.hidden) { e.preventDefault(); toggle(target.id); search.value = ''; active = -1; drawList(); }
        else { e.preventDefault(); if (chosen.size) mainForm.requestSubmit(); }
      } else if (e.key === 'Escape') open(false);
    });
    form.addEventListener('change', e => {
      if (e.target.name === 'answer') form.querySelectorAll('.wf-answer label').forEach(l => l.classList.toggle('on', l.querySelector('input').checked));
    });
    async function start() {
      const placeholder = search.placeholder;
      if (!topics) search.placeholder = 'Loading warnings…';
      try { await loadTopics(); search.placeholder = placeholder; drawChips(); if (document.activeElement === search || search.value) drawList(); }
      catch (_) { search.placeholder = 'Could not load warnings. Try again later.'; }
    }
    details.addEventListener('toggle', () => { if (details.open) start(); });
    if (details.open) start();
  }
  document.querySelectorAll('details.warning-filter').forEach(setup);

  // Lists with warnings chosen (search results, filmographies): check the titles, hide those that fail,
  // mark unclear ones. Rows carry data-warning-row; each has a [data-warning-check] slot with its ID.
  async function filterList(list) {
    const {topics, answer, limit = 8} = JSON.parse(list.dataset.warningFilter);
    const allSlots = [...list.querySelectorAll('[data-warning-check]')];
    const slots = allSlots.slice(0, limit);
    const note = document.createElement('p'); note.className = 'credits-note warning-filter-note';
    note.textContent = 'Checking content warnings…'; list.before(note);
    const chip = (text, kind) => { const c = document.createElement('span'); c.className = `warning-answer warning-${kind}`; c.textContent = text; return c; };
    try {
      const params = new URLSearchParams({ids: slots.map(s => s.dataset.warningCheck).join(','), answer});
      topics.forEach(t => params.append('topic', t));
      const response = await fetch(`/api/warning-check?${params}`, {cache:'no-store'});
      if (!response.ok) throw new Error();
      const {results} = await response.json();
      let hidden = 0;
      slots.forEach(slot => {
        const result = results[slot.dataset.warningCheck];
        const row = slot.closest('[data-warning-row]');
        if (!result) { slot.append(chip('Not checked', 'unknown')); return; }
        if (result.status === 'fail') { row.classList.add('warning-hidden'); row.hidden = true; hidden++; slot.append(chip(`${result.hits.join(', ')}: ${answer === 'No' ? 'in it' : 'not in it'}`, 'yes')); }
        else if (result.status === 'pass') slot.append(chip(answer === 'No' ? 'Clear of your search' : 'Has them all', 'no'));
        else slot.append(chip(`Unsure: ${result.note}`, 'unknown'));
      });
      allSlots.slice(limit).forEach(slot => slot.append(chip('Not checked', 'unknown')));
      note.replaceChildren(hidden ? `Hid ${hidden} title${hidden === 1 ? '' : 's'} that ${hidden === 1 ? "doesn't" : "don't"} match. ` : `Checked the first ${slots.length} titles. `);
      if (hidden) {
        const show = document.createElement('button'); show.type = 'button'; show.className = 'link-button'; show.textContent = 'Show them';
        show.addEventListener('click', () => { list.querySelectorAll('.warning-hidden').forEach(r => { r.hidden = false; }); show.remove(); });
        note.append(show, '. ');
      }
      const link = document.createElement('a'); link.href = 'https://www.doesthedogdie.com'; link.target = '_blank'; link.rel = 'noopener noreferrer';
      link.textContent = 'Powered by DoesTheDogDie.com'; note.append('Community votes, may be incomplete. ', link);
    } catch (_) { note.textContent = 'Content warnings could not be checked right now; nothing is hidden.'; }
  }
  document.querySelectorAll('[data-warning-filter]').forEach(filterList);
})();
