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
})();
