// Shared utilities: CSRF, Ctrl+L / Ctrl+F shortcuts, Idle Lock, Table sort & pagination
function getCookie(name) {
  const m = document.cookie.match(new RegExp('(^| )' + name + '=([^;]+)'));
  return m ? decodeURIComponent(m[2]) : '';
}

function apiFetch(url, options = {}) {
  const headers = Object.assign({ 'X-CSRFToken': getCookie('csrftoken') }, options.headers || {});
  return fetch(url, Object.assign({}, options, { headers })).then(async (res) => {
    const ct = res.headers.get('content-type') || '';
    const data = ct.includes('application/json') ? await res.json() : await res.text();
    if (res.status === 423 && data && data.locked) {
      window.location.href = '/lock/?next=' + encodeURIComponent(window.location.pathname + window.location.search);
      throw new Error('Session locked');
    }
    if (res.status === 401 && data && data.login_url) {
      window.location.href = data.login_url;
      throw new Error('Authentication required');
    }
    if (!res.ok) {
      const msg = (data && (data.error || (data.errors && data.errors.join('\n')))) || ('Request failed (' + res.status + ')');
      const err = new Error(msg);
      err.data = data;
      err.status = res.status;
      throw err;
    }
    return data;
  });
}

// Modal helpers
function openModal(id) {
  const el = document.getElementById(id);
  if (el) el.classList.add('open');
}
function closeModal(id) {
  const el = document.getElementById(id);
  if (el) el.classList.remove('open');
}
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    document.querySelectorAll('.modal-backdrop.open').forEach((m) => m.classList.remove('open'));
  }
  if (e.ctrlKey && e.key.toLowerCase() === 'l') {
    const form = document.getElementById('lockNowForm');
    if (form) { e.preventDefault(); form.submit(); }
  }
  if (e.ctrlKey && e.key.toLowerCase() === 'f') {
    const q = document.getElementById('topQuickFind');
    if (q) { e.preventDefault(); q.focus(); q.select(); }
  }
});

// Idle lock monitor (runs when lockMinutes > 0)
(function initIdleTimer() {
  const mins = Number(document.body?.dataset?.lockMinutes || '0');
  if (!mins || mins <= 0) return;
  let lastMove = Date.now();
  const touch = () => { lastMove = Date.now(); };
  ['mousemove', 'mousedown', 'keydown', 'scroll', 'touchstart'].forEach((ev) =>
    window.addEventListener(ev, touch, { passive: true })
  );
  setInterval(() => {
    if (Date.now() - lastMove > mins * 60 * 1000) {
      const form = document.getElementById('lockNowForm');
      if (form) form.submit();
      else window.location.href = '/lock/';
    }
  }, 15000);
})();

// Generic client-side table sorting & pagination
function enhanceTable(tableId, pageSize = 50) {
  const table = document.getElementById(tableId);
  if (!table) return;
  const tbody = table.querySelector('tbody');
  if (!tbody) return;
  const allRows = Array.from(tbody.querySelectorAll('tr'));
  const totalRows = allRows.filter((r) => r.classList.contains('total-row'));
  let dataRows = allRows.filter((r) => !r.classList.contains('total-row'));
  let curPage = 1;
  let sortCol = -1;
  let sortAsc = true;

  const pager = document.getElementById(tableId + '-pager');

  function render() {
    const total = dataRows.length;
    const pages = Math.max(1, Math.ceil(total / pageSize));
    if (curPage > pages) curPage = pages;
    const start = (curPage - 1) * pageSize;
    const end = start + pageSize;
    tbody.innerHTML = '';
    dataRows.slice(start, end).forEach((r) => tbody.appendChild(r));
    totalRows.forEach((r) => tbody.appendChild(r));
    if (pager && total > pageSize) {
      pager.innerHTML = '';
      const info = document.createElement('span');
      info.textContent = `Showing ${start + 1}–${Math.min(end, total)} of ${total}`;
      const btns = document.createElement('div');
      btns.style.display = 'flex';
      btns.style.gap = '6px';
      const prev = document.createElement('button');
      prev.type = 'button'; prev.className = 'btn btn-sm'; prev.textContent = '◀ Prev';
      prev.disabled = curPage <= 1;
      prev.onclick = () => { curPage--; render(); };
      const next = document.createElement('button');
      next.type = 'button'; next.className = 'btn btn-sm'; next.textContent = 'Next ▶';
      next.disabled = curPage >= pages;
      next.onclick = () => { curPage++; render(); };
      btns.appendChild(prev); btns.appendChild(next);
      pager.appendChild(info); pager.appendChild(btns);
    } else if (pager) {
      pager.innerHTML = total ? `<span>${total} rows</span>` : '';
    }
  }

  table.querySelectorAll('thead th').forEach((th, idx) => {
    if (th.dataset.nosort === '1') return;
    th.addEventListener('click', () => {
      if (sortCol === idx) sortAsc = !sortAsc;
      else { sortCol = idx; sortAsc = true; }
      dataRows.sort((a, b) => {
        const av = (a.children[idx]?.innerText || '').trim();
        const bv = (b.children[idx]?.innerText || '').trim();
        const an = parseFloat(av.split('/')[0]);
        const bn = parseFloat(bv.split('/')[0]);
        let cmp;
        if (!isNaN(an) && !isNaN(bn) && /^[\d.-]+(\/[\d.-]+)?$/.test(av) && /^[\d.-]+(\/[\d.-]+)?$/.test(bv)) {
          cmp = an - bn;
        } else {
          cmp = av.localeCompare(bv, undefined, { numeric: true, sensitivity: 'base' });
        }
        return sortAsc ? cmp : -cmp;
      });
      curPage = 1;
      render();
    });
  });

  render();
}
