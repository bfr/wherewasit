// Remember browsing position when checking a related title and returning here.
(() => {
  const key = 'msno_filmography_scroll:' + location.pathname + location.search;
  document.addEventListener('click', event => {
    if (!event.target.closest('.related-title')) return;
    try { sessionStorage.setItem(key, String(scrollY)); } catch (_) {}
  });
  window.addEventListener('pageshow', () => {
    try {
      const position = Number(sessionStorage.getItem(key));
      if (Number.isFinite(position) && position > 0) requestAnimationFrame(() => scrollTo(0,position));
    } catch (_) {}
  });
})();
