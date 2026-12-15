'use strict';
(() => {
  const dashboard = document.getElementById('subscription-dashboard');
  if (!dashboard) return;

  const links = dashboard.querySelectorAll('a[data-sub-view]');
  const sections = dashboard.querySelectorAll('[data-sub-section]');
  function showView() {
    const target = document.getElementById(location.hash.slice(1));
    const section = dashboard.contains(target) && target.closest('[data-sub-section]');
    const view = section ? section.dataset.subSection : 'all';
    for (const panel of sections) panel.hidden = view !== 'all' && panel !== section;
    for (const link of links) {
      if (link.dataset.subView === view) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    }
    // Existing card URLs open the right category and expose billing status immediately.
    const grant = section && target.matches('.sub-grant') && target.querySelector('details');
    if (grant) grant.open = true;
    if (section || target === dashboard) {
      requestAnimationFrame(() => {
        window.scrollTo(0, 0);
        if (target.matches('article') && target.getBoundingClientRect().top > innerHeight * .65) {
          target.scrollIntoView({block: 'start'});
        }
      });
    }
  }
  window.addEventListener('hashchange', showView);
  showView();

  const toggle = dashboard.querySelector('[data-sub-attention]');
  const count = dashboard.querySelectorAll('[data-account-state="attention"]').length;
  if (toggle && count) {
    const label = '只看异常 · ' + count;
    toggle.hidden = false;
    toggle.textContent = label;
    toggle.addEventListener('click', () => {
      const filter = toggle.getAttribute('aria-pressed') !== 'true';
      toggle.setAttribute('aria-pressed', String(filter));
      toggle.textContent = filter ? '显示全部账号' : label;
      for (const row of dashboard.querySelectorAll('[data-account-state="ok"]')) row.hidden = filter;
    });
  }

  const search = dashboard.querySelector('[data-sub-model]');
  if (!search) return;
  const card = dashboard.querySelector('#gemini-api-free');
  const table = card.querySelector('table');
  if (!table) {
    search.closest('label').hidden = true;
    return;
  }
  const more = card.querySelector('details');
  const otherRows = more ? [...more.querySelectorAll('tbody tr')] : [];
  const rows = [...card.querySelectorAll('tbody tr')];
  const empty = card.querySelector('[data-sub-empty]');
  function filterModels() {
    const query = search.value.trim().toLowerCase();
    // Use one header for all hits. Restoring rows keeps the previous disclosure state.
    if (more && more.hidden !== Boolean(query)) {
      const destination = query ? table.tBodies[0] : more.querySelector('tbody');
      destination.append(...otherRows);
      more.hidden = Boolean(query);
    }
    for (const row of rows) row.hidden = !row.cells[0].textContent.toLowerCase().includes(query);
    table.hidden = rows.every(row => row.hidden);
    empty.hidden = !table.hidden;
  }
  search.addEventListener('input', filterModels);
  filterModels();
})();
