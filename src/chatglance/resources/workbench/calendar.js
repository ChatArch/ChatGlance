(() => {
  for (const calendar of document.querySelectorAll('.work-calendar')) {
    const markers = JSON.parse(calendar.querySelector('.codex-reset-markers').dataset.days);
    const grid = calendar.querySelector('.work-calendar-days');
    const output = calendar.querySelector('output');
    // The account collector labels calendar dates in Beijing time (UTC+8).
    const todayInBeijing = () => new Date(Date.now() + 8 * 3600000);
    const dateKey = date => date.toISOString().slice(0, 10);
    const month = todayInBeijing();
    month.setUTCDate(1);

    function render() {
      calendar.querySelector('[data-month]').textContent =
        `${month.getUTCFullYear()} 年 ${month.getUTCMonth() + 1} 月`;
      grid.replaceChildren();
      output.textContent = '';
      const today = dateKey(todayInBeijing());
      const offset = (month.getUTCDay() + 6) % 7;
      for (let index = 0; index < 42; index++) {
        const cursor = new Date(month);
        cursor.setUTCDate(index - offset + 1);
        const key = dateKey(cursor);
        const outside = cursor.getUTCMonth() !== month.getUTCMonth();
        const entry = outside ? null : markers[key];
        const cell = document.createElement(entry ? 'button' : 'span');
        cell.className = 'calendar-date';
        cell.textContent = cursor.getUTCDate();
        if (outside) cell.classList.add('calendar-spillover-date');
        if (key === today) cell.setAttribute('aria-current', 'date');
        if (entry) {
          cell.type = 'button';
          cell.classList.add(entry.official.length ? 'codex-reset-confirmed' : 'codex-reset-forecast');
          cell.title = [
            ...entry.official.map(label => `官方记录：${label}`),
            ...entry.forecast.map(label => `预计自然重置（非官方确认）：${label}`),
          ].join('；');
          cell.setAttribute('aria-label', `${key} · ${cell.title}`);
          cell.addEventListener('click', () => {
            output.textContent = `${key} · ${cell.title}`;
          });
        }
        grid.append(cell);
      }
    }

    for (const button of calendar.querySelectorAll('[data-step]')) {
      button.addEventListener('click', () => {
        const change = Number(button.dataset.step);
        if (change) month.setUTCMonth(month.getUTCMonth() + change);
        else {
          month.setTime(todayInBeijing().getTime());
          month.setUTCDate(1);
        }
        render();
      });
    }
    render();
  }
})();
