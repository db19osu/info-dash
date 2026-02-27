const state = {
  source: 'all',
  query: '',
  bookmarkedOnly: false,
  timeline: [],
  bookmarks: [],
  keywordAlerts: [],
  priceWatches: [],
  triggeredAlerts: [],
  status: [],
};

let loading = false;

const el = {
  timeline: document.getElementById('timeline'),
  streamCount: document.getElementById('stream-count'),
  bookmarks: document.getElementById('bookmarks'),
  keywordAlerts: document.getElementById('keyword-alerts'),
  priceWatches: document.getElementById('price-watches'),
  triggeredAlerts: document.getElementById('triggered-alerts'),
  textFilter: document.getElementById('text-filter'),
  bookmarkedOnly: document.getElementById('bookmarked-only'),
  refreshBtn: document.getElementById('refresh-btn'),
  statusSubstack: document.getElementById('status-substack'),
  statusTwitter: document.getElementById('status-twitter'),
  statusTelegram: document.getElementById('status-telegram'),
  statusMarkets: document.getElementById('status-markets'),
  keywordForm: document.getElementById('keyword-form'),
  keywordInput: document.getElementById('keyword-input'),
  keywordSource: document.getElementById('keyword-source'),
  watchForm: document.getElementById('watch-form'),
  watchMarket: document.getElementById('watch-market'),
  watchReference: document.getElementById('watch-reference'),
  watchDirection: document.getElementById('watch-direction'),
  watchThreshold: document.getElementById('watch-threshold'),
  watchLabel: document.getElementById('watch-label'),
  chartForm: document.getElementById('chart-form'),
  chartReference: document.getElementById('chart-reference'),
};

function escapeHtml(value) {
  return String(value || '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function fmtTime(iso) {
  if (!iso) return '--';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString();
}

function sourceTag(source) {
  const label = source === 'twitter' ? 'X' : source.charAt(0).toUpperCase() + source.slice(1);
  return `<span class="source-tag">${escapeHtml(label)}</span>`;
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });

  if (!response.ok) {
    const text = await response.text();
    throw new Error(`${response.status} ${text}`);
  }

  const hasBody = response.headers.get('content-length') !== '0';
  if (!hasBody) return {};
  return response.json();
}

function filterTimeline(items) {
  const query = state.query.trim().toLowerCase();
  return items.filter((item) => {
    if (state.source !== 'all' && item.source !== state.source) return false;
    if (state.bookmarkedOnly && !item.bookmarked) return false;
    if (!query) return true;

    const haystack = `${item.author || ''} ${item.title || ''} ${item.text || ''}`.toLowerCase();
    return haystack.includes(query);
  });
}

function renderTimeline() {
  const filtered = filterTimeline(state.timeline);
  el.streamCount.textContent = `${filtered.length} items`;

  if (!filtered.length) {
    el.timeline.innerHTML = '<div class="empty">No items match this filter.</div>';
    return;
  }

  el.timeline.innerHTML = filtered
    .map((item) => {
      const title = item.title ? `<div class="title">${escapeHtml(item.title)}</div>` : '';
      const openLink = item.url
        ? `<a href="${escapeHtml(item.url)}" target="_blank" rel="noreferrer noopener">Open</a>`
        : '';
      const bookmarkText = item.bookmarked ? 'Unbookmark' : 'Bookmark';
      return `
        <article class="timeline-item">
          <div class="meta">
            <div>${sourceTag(item.source)} <strong>${escapeHtml(item.author)}</strong></div>
            <div>${escapeHtml(fmtTime(item.created_at))}</div>
          </div>
          ${title}
          <div class="text">${escapeHtml(item.text || '')}</div>
          <div class="actions">
            ${openLink}
            <button data-action="toggle-bookmark" data-item-id="${item.id}" data-bookmarked="${item.bookmarked ? '1' : '0'}">${bookmarkText}</button>
          </div>
        </article>
      `;
    })
    .join('');
}

function renderBookmarks() {
  if (!state.bookmarks.length) {
    el.bookmarks.innerHTML = '<div class="empty">No bookmarks yet.</div>';
    return;
  }

  el.bookmarks.innerHTML = state.bookmarks
    .map(
      (item) => `
        <div class="stack-item">
          <small>${sourceTag(item.source)} ${escapeHtml(fmtTime(item.created_at))}</small>
          <div>${escapeHtml(item.author)}</div>
          <div>${escapeHtml(item.title || item.text || '')}</div>
          <div class="actions">
            ${item.url ? `<a href="${escapeHtml(item.url)}" target="_blank" rel="noreferrer noopener">Open</a>` : ''}
            <button class="danger" data-action="toggle-bookmark" data-item-id="${item.id}" data-bookmarked="1">Remove</button>
          </div>
        </div>
      `
    )
    .join('');
}

function renderKeywordAlerts() {
  if (!state.keywordAlerts.length) {
    el.keywordAlerts.innerHTML = '<div class="empty">No keyword alerts.</div>';
    return;
  }

  el.keywordAlerts.innerHTML = state.keywordAlerts
    .map(
      (alert) => `
        <div class="stack-item">
          <div><strong>${escapeHtml(alert.keyword)}</strong> ${alert.source_filter ? `(${escapeHtml(alert.source_filter)})` : '(any)'}</div>
          <div class="actions">
            <button class="danger" data-action="delete-keyword" data-id="${alert.id}">Delete</button>
          </div>
        </div>
      `
    )
    .join('');
}

function renderPriceWatches() {
  if (!state.priceWatches.length) {
    el.priceWatches.innerHTML = '<div class="empty">No price alerts.</div>';
    return;
  }

  el.priceWatches.innerHTML = state.priceWatches
    .map(
      (watch) => `
        <div class="stack-item">
          <div><strong>${escapeHtml(watch.label || `${watch.market}:${watch.reference}`)}</strong></div>
          <small>${escapeHtml(watch.direction)} ${escapeHtml(String(watch.threshold))} | last: ${watch.last_price == null ? '--' : escapeHtml(String(watch.last_price))}</small>
          <div class="actions">
            <button class="danger" data-action="delete-watch" data-id="${watch.id}">Delete</button>
          </div>
        </div>
      `
    )
    .join('');
}

function renderTriggeredAlerts() {
  if (!state.triggeredAlerts.length) {
    el.triggeredAlerts.innerHTML = '<div class="empty">No triggered alerts.</div>';
    return;
  }

  el.triggeredAlerts.innerHTML = state.triggeredAlerts
    .map(
      (alert) => `
        <div class="stack-item alert">
          <div><strong>${escapeHtml(alert.title)}</strong></div>
          <small>${escapeHtml(fmtTime(alert.created_at))}</small>
          <div>${escapeHtml(alert.body)}</div>
          <div class="actions">
            ${alert.url ? `<a href="${escapeHtml(alert.url)}" target="_blank" rel="noreferrer noopener">Open</a>` : ''}
            ${!alert.seen ? `<button data-action="mark-seen" data-id="${alert.id}">Dismiss</button>` : ''}
          </div>
        </div>
      `
    )
    .join('');
}

function pickConnector(name) {
  return state.status.find((entry) => entry.source === name) || null;
}

function applyStatus(elm, label, info) {
  if (!info) {
    elm.textContent = `${label}: idle`;
    elm.classList.remove('ok', 'bad');
    return;
  }

  const hasError = Boolean(info.last_error && (!info.last_success_at || (info.last_error_at || '') >= (info.last_success_at || '')));
  elm.classList.remove('ok', 'bad');

  if (hasError) {
    elm.classList.add('bad');
    elm.textContent = `${label}: error`;
    elm.title = info.last_error || '';
  } else {
    elm.classList.add('ok');
    elm.textContent = `${label}: +${info.last_count || 0}`;
    elm.title = info.last_success_at ? `Last success ${fmtTime(info.last_success_at)}` : '';
  }
}

function renderStatus() {
  applyStatus(el.statusSubstack, 'Substack', pickConnector('substack'));
  applyStatus(el.statusTwitter, 'X', pickConnector('twitter'));
  applyStatus(el.statusTelegram, 'Telegram', pickConnector('telegram'));
  applyStatus(el.statusMarkets, 'Markets', pickConnector('market-alerts'));
}

function renderAll() {
  renderStatus();
  renderTimeline();
  renderBookmarks();
  renderKeywordAlerts();
  renderPriceWatches();
  renderTriggeredAlerts();
}

async function loadData() {
  if (loading) return;
  loading = true;

  try {
    const [timeline, bookmarks, keywordAlerts, priceWatches, triggeredAlerts, status] = await Promise.all([
      api('/api/timeline?limit=500'),
      api('/api/bookmarks'),
      api('/api/keyword-alerts'),
      api('/api/price-watches'),
      api('/api/alerts?limit=120'),
      api('/api/status'),
    ]);

    state.timeline = timeline.items || [];
    state.bookmarks = bookmarks.items || [];
    state.keywordAlerts = keywordAlerts.alerts || [];
    state.priceWatches = priceWatches.watches || [];
    state.triggeredAlerts = triggeredAlerts.alerts || [];
    state.status = status.connectors || [];

    renderAll();
  } catch (error) {
    console.error('loadData failed', error);
  } finally {
    loading = false;
  }
}

async function toggleBookmark(itemId, currentlyBookmarked) {
  if (currentlyBookmarked) {
    await api(`/api/bookmarks/${itemId}`, { method: 'DELETE' });
  } else {
    await api('/api/bookmarks', {
      method: 'POST',
      body: JSON.stringify({ item_id: Number(itemId) }),
    });
  }
  await loadData();
}

function bindEvents() {
  document.querySelectorAll('.tab').forEach((button) => {
    button.addEventListener('click', () => {
      state.source = button.dataset.source;
      document.querySelectorAll('.tab').forEach((tab) => tab.classList.remove('active'));
      button.classList.add('active');
      renderTimeline();
    });
  });

  el.textFilter.addEventListener('input', (event) => {
    state.query = event.target.value || '';
    renderTimeline();
  });

  el.bookmarkedOnly.addEventListener('change', (event) => {
    state.bookmarkedOnly = Boolean(event.target.checked);
    renderTimeline();
  });

  el.refreshBtn.addEventListener('click', () => {
    loadData();
  });

  document.body.addEventListener('click', async (event) => {
    const target = event.target;
    if (!(target instanceof HTMLElement)) return;

    const action = target.dataset.action;
    if (!action) return;

    try {
      if (action === 'toggle-bookmark') {
        await toggleBookmark(target.dataset.itemId, target.dataset.bookmarked === '1');
      }

      if (action === 'delete-keyword') {
        await api(`/api/keyword-alerts/${target.dataset.id}`, { method: 'DELETE' });
        await loadData();
      }

      if (action === 'delete-watch') {
        await api(`/api/price-watches/${target.dataset.id}`, { method: 'DELETE' });
        await loadData();
      }

      if (action === 'mark-seen') {
        await api(`/api/alerts/${target.dataset.id}/seen`, { method: 'POST' });
        await loadData();
      }
    } catch (error) {
      console.error('action failed', action, error);
    }
  });

  el.keywordForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const keyword = el.keywordInput.value.trim();
    if (!keyword) return;

    await api('/api/keyword-alerts', {
      method: 'POST',
      body: JSON.stringify({
        keyword,
        source_filter: el.keywordSource.value || null,
      }),
    });

    el.keywordInput.value = '';
    await loadData();
  });

  el.watchForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const market = el.watchMarket.value;
    const reference = el.watchReference.value.trim();
    const direction = el.watchDirection.value;
    const threshold = Number(el.watchThreshold.value);
    const label = el.watchLabel.value.trim();
    if (!reference || Number.isNaN(threshold)) return;

    await api('/api/price-watches', {
      method: 'POST',
      body: JSON.stringify({
        market,
        reference,
        direction,
        threshold,
        label: label || null,
      }),
    });

    el.watchReference.value = '';
    el.watchThreshold.value = '';
    el.watchLabel.value = '';
    await loadData();
  });

  el.chartForm.addEventListener('submit', (event) => {
    event.preventDefault();
    const reference = el.chartReference.value.trim();
    if (!reference) return;

    const dexscreener = `https://dexscreener.com/search?q=${encodeURIComponent(reference)}`;
    const tradingview = `https://www.tradingview.com/chart/?symbol=${encodeURIComponent(reference)}`;

    window.open(dexscreener, '_blank', 'noopener,noreferrer,width=1300,height=900');
    window.open(tradingview, '_blank', 'noopener,noreferrer,width=1300,height=900');
  });
}

bindEvents();
loadData();
setInterval(loadData, 8000);
