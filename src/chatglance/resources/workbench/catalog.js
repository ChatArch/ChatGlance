'use strict';
(() => {
  const board = document.querySelector('#work-content .projects-board');
  const tools = board?.querySelector('[data-catalog]');
  if (!tools) return;
  const query = tools.querySelector('input');
  const [category, tag] = tools.querySelectorAll('select');
  const shortcut = tools.querySelector('.catalog-shortcut');
  const clear = tools.querySelector('.catalog-clear');
  const count = tools.querySelector('output');
  const empty = document.createElement('p');
  empty.className = 'catalog-empty';
  board.querySelector('.projects-views').after(empty);

  // Every projection of a repository targets the same detail popover.
  const id = node => node.querySelector('.projects-detail-button').getAttribute('popovertarget');
  const rows = new Map();
  for (const card of board.querySelectorAll('.projects-section-0 .projects-repo')) {
    const group = card.querySelector('.catalog-category').textContent;
    const tags = Array.from(card.querySelectorAll('[data-tag]'), el => el.textContent);
    const summary = card.querySelector('.catalog-summary')?.textContent || '';
    const text = [card.firstChild.textContent, group, ...tags, summary].join(' ').toLowerCase();
    rows.set(id(card), {org:card.dataset.org, group, tags, text, nodes:[card], prs:0, issues:0});
  }
  for (const node of board.querySelectorAll('.projects-section-1 .projects-repo, .projects-section-2 .projects-repo, .projects-table tbody tr[data-org]')) {
    const row = rows.get(id(node));
    row.nodes.push(node);
    if (node.cells) {
      const [prs, issues] = node.querySelectorAll('.num');
      row.prs = Number(prs.textContent);
      row.issues = Number(issues.textContent);
    }
  }
  const grouped = board.querySelector('.projects-section-2');
  const sections = Array.from(grouped.querySelectorAll('[data-group]'));
  for (const fallback of board.querySelectorAll('.projects-section-1 > p')) fallback.hidden = true;

  function frequencies(items) {
    const counts = new Map();
    for (const value of items) counts.set(value, (counts.get(value) || 0) + 1);
    return counts;
  }
  function choices(select, title, items) {
    const previous = select.value;
    const counts = frequencies(items);
    const options = Array.from(counts).sort(([a,n],[b,m]) => m - n || a.localeCompare(b, 'zh'));
    select.replaceChildren(new Option(title, ''), ...options.map(([label,n]) => new Option(label+' · '+n, label)));
    if (counts.has(previous)) select.value = previous;
    return counts;
  }

  // Leading whitespace is excluded from catalog tags.
  const exclude = ' -占位';
  let org, scope, metrics;
  function changeOwner() {
    org = board.querySelector('[name=projects-owner]:checked').id.split('-').pop();
    scope = Array.from(rows.values()).filter(row => org === '0' || row.org === org);
    metrics = board.querySelectorAll('.projects-stats[data-summary="'+org+'"] strong');
    const counts = choices(category, '全部用途', scope.map(row => row.group));
    const rank = node => node.dataset.group === '待归类' ? -1 : counts.get(node.dataset.group) || 0;
    // DOM order also defines the keyboard order as the organization changes.
    grouped.append(...sections.slice().sort((a,b) => rank(b) - rank(a)));
    const excludeSelected = tag.value === exclude;
    const tags = choices(tag, '全部标签', scope.flatMap(row => row.tags));
    shortcut.hidden = !tags.has('占位');
    if (!shortcut.hidden) {
      tag.add(new Option('排除占位', exclude), 1);
      if (excludeSelected) tag.value = exclude;
    }
    shortcut.textContent = '占位 · ' + (tags.get('占位') || 0);
    apply();
  }
  function apply() {
    const words = query.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
    const matches = scope.filter(row =>
      (!category.value || category.value === row.group) &&
      (!tag.value || (tag.value === exclude ? !row.tags.includes('占位') : row.tags.includes(tag.value))) &&
      words.every(word => row.text.includes(word)));
    const visible = new Set(matches);
    for (const row of scope) {
      for (const node of row.nodes) node.hidden = !visible.has(row);
    }
    const groups = frequencies(matches.map(row => row.group));
    for (const section of sections) {
      const group = section.dataset.group;
      section.hidden = !groups.has(group);
      if (!section.hidden) {
        const heading = section.querySelector('h3[data-summary="'+org+'"]');
        heading.textContent = group + ' · ' + groups.get(group);
      }
    }
    const prs = matches.reduce((n,row) => n + row.prs, 0);
    const issues = matches.reduce((n,row) => n + row.issues, 0);
    metrics[0].textContent = prs;
    metrics[1].textContent = issues;
    shortcut.setAttribute('aria-pressed', String(tag.value === '占位'));
    clear.hidden = !words.length && !category.value && !tag.value;
    const triage = board.querySelector('#projects-view-1').checked;
    const size = list => triage ? list.filter(row => row.prs || row.issues).length : list.length;
    const shown = size(matches);
    count.textContent = (clear.hidden ? '共 ' : shown + ' / ') + size(scope) + ' 个仓库';
    empty.hidden = shown > 0;
    empty.textContent = matches.length ? '暂无待处理的 PR 或 Issue' : '没有符合条件的仓库，请调整筛选条件。';
  }

  query.addEventListener('input', apply);
  for (const el of [category, tag, ...board.querySelectorAll('[name=projects-view]')]) el.addEventListener('change', apply);
  for (const el of board.querySelectorAll('[name=projects-owner]')) el.addEventListener('change', changeOwner);
  shortcut.addEventListener('click', () => {
    tag.value = tag.value === '占位' ? '' : '占位';
    apply();
  });
  clear.addEventListener('click', () => {
    query.value = category.value = tag.value = '';
    apply();
    query.focus();
  });

  // Optional deep links only select existing visible options. Searches stay local.
  const params = new URLSearchParams(location.search);
  for (const label of board.querySelectorAll('.projects-owner label')) {
    if (label.firstChild.textContent === params.get('org')) label.control.checked = true;
  }
  if (params.get('view') === 'category') board.querySelector('#projects-view-2').checked = true;
  changeOwner();
  for (const [select, name] of [[category, 'category'], [tag, 'tag']]) {
    if (Array.from(select.options).some(opt => opt.value === params.get(name))) select.value = params.get(name);
  }
  apply();
  tools.hidden = false;
})();
