(() => {
  'use strict';
  // Preserve canonical substitution records used by clocks, audit and exports.
  // Only a first-period, incoming-only entry at zero is the confirmed lineup.
  function label(row, mode) {
    const kind = String(row?.[3] ?? '');
    const initial = kind === '换人' && !String(row?.[1] ?? '').trim()
      && String(row?.[5] ?? '').trim()
      && /^1\s*-\s*0\s*:\s*0+(?:\.0+)?$/.test(String(row?.[2] ?? '').trim());
    if (!initial) return kind;
    return mode === 'pickup' ? '初始在场' : mode === 'friendly' ? '首发登场' : kind;
  }
  window.JETTEventLabels = { label };
  function ready() {
    const model = window.JETTRecordModel, table = document.getElementById('eventTable');
    if (!model || !table) return;
    const mode = new URLSearchParams(location.search).get('screen');
    function render() {
      const events = model.events();
      for (const row of table.querySelectorAll('tr[data-event-index]')) {
        const event = events[Number(row.dataset.eventIndex)], cell = row.cells[3];
        if (!event || !cell) continue;
        const name = label(event, mode);
        const text = window.JETTI18n?.translate(name) || name;
        if (cell.textContent !== text) cell.textContent = text;
      }
    }
    new MutationObserver(render).observe(table, {childList:true,subtree:true,characterData:true});
    document.addEventListener('jett:events', render);
    document.addEventListener('jett:settings', render);
    render();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ready); else ready();
})();
