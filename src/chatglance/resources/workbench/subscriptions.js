'use strict';
(() => {
  const dashboard = document.getElementById('subscription-dashboard');
  if (!dashboard) return;

  function showView(navigate = true) {
    const links = dashboard.querySelectorAll('a[data-sub-view]');
    const sections = dashboard.querySelectorAll('[data-sub-section]');
    const target = document.getElementById(location.hash.slice(1));
    const section = dashboard.contains(target) && target.closest('[data-sub-section]');
    const view = section ? section.dataset.subSection : 'all';
    for (const panel of sections) panel.hidden = view !== 'all' && panel !== section;
    for (const link of links) {
      if (link.dataset.subView === view) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    }
    if (!navigate) return;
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
  window.addEventListener('hashchange', () => showView());
  showView();

  function bindFilters() {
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
  }
  bindFilters();

  // Only refresh snapshots. Never submit any form or invoke a collector from this timer.
  const status = dashboard.querySelector('#sub-live-status');
  function report(message) {
    status.textContent = message;
    status.hidden = !message;
  }
  function detailKey(item) {
    const account = item.querySelector('.reset-policy-popover[id]');
    if (account) return account.id;
    const key = item.closest('[data-account-key]')?.dataset.accountKey;
    if (key) return 'account/' + key;
    const owner = item.closest('article[id]');
    if (owner) return owner.id + '/' + [...owner.querySelectorAll('details')].indexOf(item);
    return null;
  }
  function render(next) {
    const opened = new Set([...dashboard.querySelectorAll('details[open]')].map(detailKey).filter(Boolean));
    const query = dashboard.querySelector('[data-sub-model]')?.value;
    const attention = dashboard.querySelector('[data-sub-attention]')?.getAttribute('aria-pressed') === 'true';
    for (const item of next.querySelectorAll('details')) {
      if (opened.has(detailKey(item))) item.open = true;
    }
    // Keep the live refresh iframe and any manual operation receipt intact.
    const toolbar = dashboard.querySelector('.sub-toolbar');
    toolbar.querySelector('nav').replaceWith(next.querySelector('nav'));
    toolbar.querySelector('.work-refresh > span').replaceWith(next.querySelector('.work-refresh > span'));
    for (const child of [...dashboard.children]) if (child !== toolbar && child !== status) child.remove();
    dashboard.append(...next.querySelectorAll(':scope > :is(.sub-health,[data-sub-section],.sub-empty,#sub-refresh-scope)'));
    const search = dashboard.querySelector('[data-sub-model]');
    if (search && query) search.value = query;
    bindFilters();
    if (attention) dashboard.querySelector('[data-sub-attention]:not([hidden])')?.click();
    showView(false);
  }
  let tag = '', busy = false, pending = null, repeat = false;
  function displayLatest() {
    if (!pending || document.hidden || dashboard.querySelector(':popover-open')) return;
    if (dashboard.querySelector('[data-sub-model]:focus')) return;
    render(pending);
    pending = null;
    report('');
  }
  async function update() {
    if (document.hidden || busy || !/^https?:$/.test(location.protocol)) return;
    busy = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const response = await fetch('/api/pages/account-limits/content/', {
        method: 'GET', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
        headers: tag ? {'If-None-Match': tag} : {}, signal: controller.signal,
      });
      if (response.status === 401 || response.status === 403) {
        pending = null;
        location.reload();
        return;
      }
      if (response.status !== 304) {
        if (response.status !== 200) throw Error('unavailable');
        const template = document.createElement('template');
        template.innerHTML = await response.text();
        const next = template.content.querySelector('#subscription-dashboard');
        if (!next?.querySelector('.sub-toolbar nav') || !next.querySelector('.work-refresh > span')) {
          throw Error('unexpected data');
        }
        pending = next;
        tag = response.headers.get('etag') || '';
      }
      displayLatest();
      report(pending ? '新数据已就绪，离开搜索框或关闭弹窗后自动更新。' : '');
    } catch {
      report('暂时无法连接工作台，显示上次读取的内容。稍后自动重试。');
    } finally {
      clearTimeout(timeout);
      busy = false;
      if (repeat) {
        repeat = false;
        update();
      }
    }
  }
  dashboard.addEventListener('subscription-refresh', () => {
    if (busy) repeat = true;
    else update();
  });
  dashboard.setAttribute('data-live-updates', '');
  dashboard.addEventListener('focusout', () => setTimeout(displayLatest, 0));
  dashboard.addEventListener('toggle', displayLatest, true);
  document.addEventListener('visibilitychange', update);
  window.addEventListener('pageshow', event => { if (event.persisted) update(); });
  setInterval(update, 60000);
})();
