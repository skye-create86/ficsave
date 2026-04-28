// ============================================================
// Utilities
// ============================================================

function esc(str) {
  if (str == null) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function addLog(container, text, cls) {
  const div = document.createElement('div');
  div.className = `log-entry ${cls}`;
  div.textContent = text;
  container.appendChild(div);
  container.scrollTop = container.scrollHeight;
}

// ============================================================
// TikTok bookmarklet setup
// ============================================================

(function () {
  const link = document.getElementById('bookmarkletLink');
  if (!link) return;

  const code = `javascript:(async function(){
if(!location.hostname.includes('tiktok.com')){alert('Open a TikTok collection page first, then click this bookmark.');return;}
var el=document.createElement('div');
el.style.cssText='position:fixed;top:20px;right:20px;background:#7c3aed;color:#fff;padding:14px 18px;border-radius:10px;z-index:2147483647;font:14px/1.5 system-ui,sans-serif;box-shadow:0 4px 16px rgba(0,0,0,.4);min-width:240px;max-width:320px';
el.textContent='\u{1F4DA} FicSave: Starting...';
document.body.appendChild(el);
var urls=new Set(),noNew=0,scrolls=0;
while(noNew<5&&scrolls<400){
  var prev=urls.size;
  document.querySelectorAll('a[href*="/video/"]').forEach(function(a){
    var m=a.href.match(/https?:\/\/(?:www\.)?tiktok\.com\/@[^/?#]+\/video\/\d+/);
    if(m)urls.add(m[0].replace('http://','https://').replace('://tiktok.com','://www.tiktok.com'));
  });
  window.scrollTo(0,document.body.scrollHeight);
  scrolls++;
  el.textContent='\u{1F4DA} FicSave: Found '+urls.size+' videos (scroll '+scrolls+')...';
  await new Promise(function(r){setTimeout(r,1500)});
  if(urls.size===prev)noNew++;else noNew=0;
}
if(!urls.size){el.style.background='#b45309';el.textContent='\u{1F4DA} FicSave: No TikTok videos found. Make sure you are on a collection page.';setTimeout(function(){el.remove()},7000);return;}
el.textContent='\u{1F4DA} FicSave: Sending '+urls.size+' URLs...';
try{
  var r=await fetch('http://localhost:5000/api/import/urls',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({urls:[...urls],source:'tiktok_collection'})});
  var d=await r.json();
  el.style.background='#059669';
  el.textContent='\u2705 FicSave: '+d.count+' URLs imported! Go to FicSave and click Load into Queue.';
}catch(e){
  el.style.background='#dc2626';
  el.textContent='\u274C FicSave not reachable \u2014 is it running? ('+e.message+')';
}
setTimeout(function(){el.remove()},9000);
})();`.replace(/\n/g, '');

  link.href = code;
})();

// ============================================================
// TikTok pending imports
// ============================================================

async function tiktokCheckPending() {
  if (!document.getElementById('tiktokCard')) return;
  try {
    const r = await fetch('/api/import/pending');
    const d = await r.json();
    const bar = document.getElementById('tiktokPendingBar');
    const none = document.getElementById('tiktokNoPending');
    const count = document.getElementById('tiktokPendingCount');
    if (d.count > 0) {
      bar.style.display = 'flex';
      none.style.display = 'none';
      count.textContent = `${d.count} URL${d.count !== 1 ? 's' : ''} ready to process`;
    } else {
      bar.style.display = 'none';
      none.style.display = '';
    }
  } catch (e) { /* ignore */ }
}

async function tiktokLoadQueue() {
  try {
    const r = await fetch('/api/import/pending');
    const d = await r.json();
    if (!d.count) { alert('No pending imports.'); return; }
    const textarea = document.getElementById('urls');
    const existing = textarea.value.trim();
    const newUrls = d.imports.map(i => i.url).join('\n');
    textarea.value = existing ? existing + '\n' + newUrls : newUrls;
    updateUrlCount();
    await fetch('/api/import/clear', { method: 'POST' });
    tiktokCheckPending();
    textarea.scrollIntoView({ behavior: 'smooth' });
  } catch (e) { alert('Error loading imports: ' + e.message); }
}

async function tiktokClearImports() {
  await fetch('/api/import/clear', { method: 'POST' });
  tiktokCheckPending();
}

// Check on page load and every 10 seconds (bookmarklet may have run in another tab)
tiktokCheckPending();
setInterval(tiktokCheckPending, 10000);

// ============================================================
// Process page
// ============================================================

const urlsInput = document.getElementById('urls');
if (urlsInput) {
  urlsInput.addEventListener('input', updateUrlCount);
  updateUrlCount();
}

const commentUrlsInput = document.getElementById('commentUrls');
if (commentUrlsInput) {
  commentUrlsInput.addEventListener('input', updateCommentUrlCount);
  updateCommentUrlCount();
}

function updateUrlCount() {
  const urls = getUrls();
  const el = document.getElementById('urlCount');
  if (el) el.textContent = urls.length > 0 ? `${urls.length} URL${urls.length !== 1 ? 's' : ''}` : '';
}

function updateCommentUrlCount() {
  const urls = getCommentUrls();
  const el = document.getElementById('commentUrlCount');
  if (el) el.textContent = urls.length > 0 ? `${urls.length} URL${urls.length !== 1 ? 's' : ''}` : '';
}

function getUrls() {
  const val = document.getElementById('urls')?.value || '';
  return val.split('\n').map(u => u.trim()).filter(Boolean);
}

function getCommentUrls() {
  const val = document.getElementById('commentUrls')?.value || '';
  return val.split('\n').map(u => u.trim()).filter(Boolean);
}

// ---- Batch state ----
let _batchPaused = false;

function pauseBatch() {
  _batchPaused = true;
  const pauseBtn = document.getElementById('pauseBtn');
  if (pauseBtn) pauseBtn.textContent = 'Stopping after this batch…';
}

async function startProcessing() {
  const allUrls = getUrls();
  const commentUrlsSet = new Set(getCommentUrls());
  // Merge: urls first, then any comment-only URLs
  const allUrlsList = [...new Set([...allUrls, ...Array.from(commentUrlsSet)])];

  if (!allUrlsList.length) { alert('Please paste at least one TikTok URL.'); return; }

  _batchPaused = false;

  const btn = document.getElementById('processBtn');
  const commentBtn = document.getElementById('commentBtn');
  const pauseBtn = document.getElementById('pauseBtn');
  btn.disabled = true;
  btn.textContent = 'Processing…';
  if (commentBtn) { commentBtn.disabled = true; commentBtn.textContent = 'Processing…'; }
  if (pauseBtn) { pauseBtn.style.display = 'inline-block'; pauseBtn.textContent = 'Pause after this batch'; }

  const progressCard = document.getElementById('progressCard');
  progressCard.style.display = 'block';
  document.getElementById('doneActions').style.display = 'none';
  const log = document.getElementById('log');
  log.innerHTML = '';

  const batchSize = Math.max(1, parseInt(document.getElementById('batchSize')?.value) || 5);
  const waitSeconds = Math.max(0, (parseInt(document.getElementById('waitMinutes')?.value) || 5) * 60);

  // Split into batches
  const batches = [];
  for (let i = 0; i < allUrlsList.length; i += batchSize) {
    batches.push(allUrlsList.slice(i, i + batchSize));
  }

  const totalUrls = allUrlsList.length;
  let processed = 0;
  document.getElementById('progressBadge').textContent = `0 / ${totalUrls}`;

  if (batches.length > 1) {
    addLog(log, `Queue: ${totalUrls} URLs → ${batches.length} batches of up to ${batchSize}`, 'progress');
  }

  for (let batchIdx = 0; batchIdx < batches.length; batchIdx++) {
    if (_batchPaused) {
      addLog(log, '⏸ Paused. Re-paste your URL list and click Process to resume — already-processed URLs will be skipped.', 'review');
      break;
    }

    const batch = batches[batchIdx];
    const batchCommentUrls = batch.filter(u => commentUrlsSet.has(u));

    if (batches.length > 1) {
      const batchBadge = document.getElementById('batchBadge');
      if (batchBadge) batchBadge.textContent = `· Batch ${batchIdx + 1} of ${batches.length}`;
      addLog(log, `── Batch ${batchIdx + 1} of ${batches.length} ──`, 'progress');
    }

    await processBatch(batch, batchCommentUrls, log, processed, totalUrls);
    processed += batch.length;
    document.getElementById('progressBadge').textContent = `${processed} / ${totalUrls}`;

    // Countdown between batches
    if (batchIdx < batches.length - 1 && !_batchPaused && waitSeconds > 0) {
      await countdown(waitSeconds, log, batchIdx + 1, batches.length);
    }
  }

  // Finished (or paused)
  btn.disabled = false;
  btn.textContent = 'Process Videos';
  if (commentBtn) { commentBtn.disabled = false; commentBtn.textContent = 'Process + Pull Comments'; }
  if (pauseBtn) pauseBtn.style.display = 'none';
  if (!_batchPaused) {
    addLog(log, '✓ All done!', 'done');
    document.getElementById('doneActions').style.display = 'flex';
  } else {
    document.getElementById('doneActions').style.display = 'flex';
  }
}

// Run one batch of URLs through /start + /stream. Returns a Promise that resolves when done.
function processBatch(urls, commentUrls, log, offset, total) {
  return new Promise(async (resolve) => {
    let resp;
    try {
      resp = await fetch('/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ urls, comment_urls: Array.from(commentUrls) }),
      });
    } catch (e) {
      addLog(log, `✗ Could not reach server: ${e}`, 'error');
      resolve();
      return;
    }
    const { job_id, error } = await resp.json();
    if (error) {
      addLog(log, `✗ ${error}`, 'error');
      resolve();
      return;
    }

    let done = 0;
    const source = new EventSource(`/stream/${job_id}`);

    source.onmessage = (e) => {
      const data = JSON.parse(e.data);

      if (data.type === 'complete') {
        source.close();
        resolve();
        return;
      }

      const clsMap  = { progress: 'progress', done: 'done', error: 'error', review: 'review', warning: 'error', skip: 'progress' };
      const iconMap  = { done: '✓', error: '✗', review: '⚠', progress: '›', warning: '⚠', skip: '↷' };
      addLog(log, `${iconMap[data.type] || '›'} ${data.message}`, clsMap[data.type] || 'progress');

      if (data.type !== 'progress') {
        done++;
        document.getElementById('progressBadge').textContent = `${offset + done} / ${total}`;
      }
    };

    source.onerror = () => {
      source.close();
      addLog(log, '✗ Connection lost. Check the terminal for errors.', 'error');
      resolve();
    };
  });
}

// Show a live countdown in the log. Resolves when done or paused.
function countdown(seconds, log, currentBatch, totalBatches) {
  return new Promise((resolve) => {
    const div = document.createElement('div');
    div.className = 'log-entry progress';
    log.appendChild(div);
    log.scrollTop = log.scrollHeight;

    let remaining = seconds;

    const tick = () => {
      if (_batchPaused) {
        div.textContent = '⏸ Paused during wait.';
        resolve();
        return;
      }
      if (remaining <= 0) {
        div.textContent = `▶ Starting batch ${currentBatch + 1} of ${totalBatches}…`;
        resolve();
        return;
      }
      const m = Math.floor(remaining / 60);
      const s = remaining % 60;
      const timeStr = m > 0 ? `${m}m ${String(s).padStart(2,'0')}s` : `${s}s`;
      div.textContent = `⏱ Next batch in ${timeStr}…`;
      remaining--;
      setTimeout(tick, 1000);
    };

    tick();
  });
}

// ============================================================
// Results page
// ============================================================

let allFics = [];
let sortCol = -1;
let sortDir = 1;

async function loadResults() {
  const resp = await fetch('/api/fics?needs_review=0');
  const fics = await resp.json();
  // Results page = confirmed fics only (must have an AO3 link)
  allFics = fics.filter(f => f.ao3_url && f.ao3_url.trim());
  renderResults(allFics);
}

function renderResults(fics) {
  const tbody = document.getElementById('resultsBody');
  if (!tbody) return;

  if (!fics.length) {
    tbody.innerHTML = `<tr><td colspan="10"><div class="empty-state">
      <strong>No results yet.</strong><br>
      <a href="/process">Process some videos</a> to get started.
    </div></td></tr>`;
    const sb = document.getElementById('statusBar');
    if (sb) sb.textContent = '0 fics';
    return;
  }

  tbody.innerHTML = fics.map(f => {
    const ao3Cell = f.ao3_url
      ? `<a href="${esc(f.ao3_url)}" target="_blank" title="${esc(f.ao3_url)}">${esc(f.ao3_url.replace('https://archiveofourown.org', 'AO3'))}</a>`
      : '<span style="color:var(--text-muted)">—</span>';

    const conf = f.confidence || 'low';
    const badge = `<span class="badge badge-${conf}">${conf}</span>`;

    const podficBadge = f.has_podfic ? `<span class="badge badge-medium" title="A podfic of this fic exists on AO3">Podfic</span>` : '—';

    return `<tr data-id="${f.id}">
      <td style="text-align:center;"><input type="checkbox" class="row-select" data-id="${f.id}"></td>
      <td>${ao3Cell}</td>
      <td><span class="editable" onclick="editCell(this,${f.id},'fic_title')">${esc(f.fic_title) || '—'}</span></td>
      <td><span class="editable" onclick="editCell(this,${f.id},'author')">${esc(f.author) || '—'}</span></td>
      <td><span class="editable" onclick="editCell(this,${f.id},'fandom')">${esc(f.fandom) || '—'}</span></td>
      <td><span class="editable" onclick="editCell(this,${f.id},'relationship')">${esc(f.relationship) || '—'}</span></td>
      <td style="text-align:center;">${podficBadge}</td>
      <td>${badge}</td>
      <td style="white-space:nowrap;">${f.date_processed || '—'}</td>
      <td style="white-space:nowrap;">
        <button class="btn btn-secondary btn-sm" onclick="deleteFic(${f.id},this)">Delete</button>
      </td>
    </tr>`;
  }).join('');

  const sb = document.getElementById('statusBar');
  if (sb) sb.textContent = `${fics.length} fic${fics.length !== 1 ? 's' : ''}`;
}

function filterTable() {
  const q = (document.getElementById('filterInput')?.value || '').toLowerCase();
  const filtered = q
    ? allFics.filter(f => Object.values(f).some(v => v && String(v).toLowerCase().includes(q)))
    : allFics;
  renderResults(filtered);
}

const sortFields = ['ao3_url','fic_title','author','fandom','relationship','has_podfic','confidence','date_processed'];

function sortTable(col) {
  if (sortCol === col) sortDir *= -1; else { sortCol = col; sortDir = 1; }
  const field = sortFields[col];
  allFics.sort((a, b) => sortDir * String(a[field] || '').localeCompare(String(b[field] || '')));
  renderResults(allFics);
}

function editCell(span, ficId, field) {
  if (span.querySelector('input')) return;
  const current = span.textContent.trim() === '—' ? '' : span.textContent.trim();
  const input = document.createElement('input');
  input.type = 'text';
  input.value = current;
  input.className = 'edit-input';
  span.textContent = '';
  span.appendChild(input);
  input.focus();

  const save = async () => {
    const val = input.value.trim();
    await fetch(`/api/fics/${ficId}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ [field]: val }),
    });
    span.textContent = val || '—';
    const fic = allFics.find(f => f.id === ficId);
    if (fic) fic[field] = val;
  };

  input.addEventListener('blur', save);
  input.addEventListener('keydown', e => {
    if (e.key === 'Enter') input.blur();
    if (e.key === 'Escape') { span.textContent = current || '—'; }
  });
}

async function deleteFic(id, btn) {
  if (!confirm('Delete this entry?')) return;
  await fetch(`/api/fics/${id}`, { method: 'DELETE' });
  btn.closest('tr').remove();
  allFics = allFics.filter(f => f.id !== id);
  const sb = document.getElementById('statusBar');
  if (sb) sb.textContent = `${allFics.length} fic${allFics.length !== 1 ? 's' : ''}`;
}

async function pushToSheets(btn) {
  const original = btn.textContent;
  const sb = document.getElementById('statusBar');
  btn.disabled = true;

  try {
    const total = allFics.length;
    if (!total) { alert('Nothing to push — no confirmed fics yet.'); return; }

    const chunkSize = 25;
    const totalChunks = Math.ceil(total / chunkSize);

    if (totalChunks > 1) {
      const go = confirm(
        `This will send ${total} fics to Google Sheets in ${totalChunks} batches of up to ${chunkSize} rows each.\n\n` +
        `Each batch is sent separately so large exports don\'t time out.\n\nContinue?`
      );
      if (!go) { btn.disabled = false; return; }
    }

    let sent = 0;
    for (let chunk = 0; chunk < totalChunks; chunk++) {
      btn.textContent = totalChunks > 1
        ? `Sending batch ${chunk + 1} of ${totalChunks}\u2026`
        : 'Sending\u2026';
      if (sb) sb.textContent = `Pushing to Sheets: batch ${chunk + 1} of ${totalChunks}`;

      const resp = await fetch(`/export/sheets?offset=${chunk * chunkSize}&limit=${chunkSize}`, { method: 'POST' });
      const data = await resp.json();
      if (!data.ok) { alert('\u2717 ' + data.error); return; }
      sent += data.count;
    }

    if (sb) sb.textContent = `${allFics.length} fic${allFics.length !== 1 ? 's' : ''}`;
    alert(`\u2713 Pushed ${sent} fic${sent !== 1 ? 's' : ''} to Google Sheets!`);
  } finally {
    btn.disabled = false;
    btn.textContent = original;
  }
}

function toggleSelectAll(cb) {
  document.querySelectorAll('.row-select').forEach(el => el.checked = cb.checked);
}

async function deleteSelected(btn) {
  const checked = [...document.querySelectorAll('.row-select:checked')];
  if (!checked.length) { alert('No rows selected.'); return; }
  if (!confirm(`Delete ${checked.length} selected entr${checked.length !== 1 ? 'ies' : 'y'}?`)) return;
  btn.disabled = true;
  const ids = checked.map(el => parseInt(el.dataset.id));
  await Promise.all(ids.map(id => fetch(`/api/fics/${id}`, { method: 'DELETE' })));
  ids.forEach(id => {
    document.querySelector(`tr[data-id="${id}"]`)?.remove();
    allFics = allFics.filter(f => f.id !== id);
  });
  const sb = document.getElementById('statusBar');
  if (sb) sb.textContent = `${allFics.length} fic${allFics.length !== 1 ? 's' : ''}`;
  const selectAll = document.getElementById('selectAll');
  if (selectAll) selectAll.checked = false;
  btn.disabled = false;
}

async function clearAll() {
  if (!confirm(`Delete all ${allFics.length} entr${allFics.length !== 1 ? 'ies' : 'y'}? This cannot be undone.`)) return;
  await fetch('/api/fics/all', { method: 'DELETE' });
  allFics = [];
  renderResults([]);
}

// ============================================================
// Review page
// ============================================================

async function loadReview() {
  const resp = await fetch('/api/fics?needs_review=1');
  const fics = await resp.json();
  const tbody = document.getElementById('reviewBody');
  if (!tbody) return;

  if (!fics.length) {
    tbody.innerHTML = `<tr><td colspan="5"><div class="empty-state">
      <strong>Nothing to review!</strong><br>
      All extractions succeeded.
    </div></td></tr>`;
    return;
  }

  tbody.innerHTML = fics.map(f => {
    const ao3SearchUrl = f.fic_title
      ? `https://archiveofourown.org/works/search?work_search%5Bquery%5D=${encodeURIComponent(f.fic_title)}`
      : 'https://archiveofourown.org/works/search';
    const ao3Val = esc(f.ao3_url || '');

    const titleLine = f.fic_title
      ? `<div style="font-weight:500;">${esc(f.fic_title)}</div>`
      : `<div style="color:var(--text-muted); font-style:italic;">Unknown title</div>`;
    const authorLine = f.author
      ? `<div style="font-size:0.8rem; color:var(--text-muted);">by ${esc(f.author)}</div>`
      : '';
    const fandomLine = f.fandom
      ? `<div style="font-size:0.8rem; color:var(--text-muted);">${esc(f.fandom)}</div>`
      : '';
    const relLine = f.relationship
      ? `<div style="font-size:0.8rem; color:var(--text-muted);">${esc(f.relationship)}</div>`
      : '';
    const reasonLine = f.review_reason
      ? `<div style="font-size:0.75rem; color:var(--text-muted); margin-top:0.2rem; font-style:italic;">${esc(f.review_reason)}</div>`
      : '';

    return `<tr data-id="${f.id}">
      <td style="white-space:nowrap;">
        <a href="${esc(f.tiktok_url)}" target="_blank" class="btn btn-secondary btn-sm">Watch ↗</a>
      </td>
      <td>${titleLine}${authorLine}${fandomLine}${relLine}${reasonLine}</td>
      <td>
        <div style="display:flex; gap:0.4rem; align-items:center;">
          <input type="text" class="edit-input ao3-input" value="${ao3Val}"
                 placeholder="Paste AO3 URL here"
                 data-id="${f.id}"
                 style="flex:1; min-width:180px;"
                 onblur="saveAo3Url(this)"
                 onkeydown="if(event.key==='Enter') this.blur();">
          <a href="${ao3SearchUrl}" target="_blank" class="btn btn-secondary btn-sm" title="Search AO3 for this title">Search ↗</a>
        </div>
      </td>
      <td style="white-space:nowrap; color:var(--text-muted); font-size:0.83rem;">${f.date_processed || '—'}</td>
      <td style="white-space:nowrap;">
        <button class="btn btn-primary btn-sm" onclick="fetchAndResolve(${f.id},this)">Fetch &amp; Resolve</button>
        <button class="btn btn-secondary btn-sm" style="margin-left:0.3rem;" onclick="markOK(${f.id},this)">Mark OK</button>
        <button class="btn btn-danger btn-sm" style="margin-left:0.3rem;" onclick="deleteReview(${f.id},this)">Delete</button>
      </td>
    </tr>`;
  }).join('');
}

async function saveAo3Url(input) {
  const id = input.dataset.id;
  const val = input.value.trim();
  await fetch(`/api/fics/${id}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ao3_url: val }),
  });
}

async function fetchAndResolve(id, btn) {
  const row = btn.closest('tr');
  const input = row.querySelector('.ao3-input');
  const ao3Url = input ? input.value.trim() : '';
  if (!ao3Url) {
    alert('Paste an AO3 URL in the URL field first, then click Fetch & Resolve.');
    return;
  }
  btn.disabled = true;
  btn.textContent = 'Fetching\u2026';
  try {
    const resp = await fetch(`/api/fics/${id}/fetch`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ao3_url: ao3Url }),
    });
    const data = await resp.json();
    if (data.ok) {
      row.remove();
    } else {
      alert('\u2717 ' + data.error);
      btn.disabled = false;
      btn.textContent = 'Fetch \u0026 Resolve';
    }
  } catch (e) {
    alert('\u2717 Network error');
    btn.disabled = false;
    btn.textContent = 'Fetch \u0026 Resolve';
  }
}

async function markOK(id, btn) {
  await fetch(`/api/fics/${id}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ needs_review: 0 }),
  });
  btn.closest('tr').remove();
}

async function deleteReview(id, btn) {
  if (!confirm('Delete this entry?')) return;
  await fetch(`/api/fics/${id}`, { method: 'DELETE' });
  btn.closest('tr').remove();
}

// ============================================================
// Faves import
// ============================================================

(async function initFaves() {
  const notConfigured = document.getElementById('favesNotConfigured');
  const connectDiv    = document.getElementById('favesConnect');
  if (!notConfigured || !connectDiv) return;

  // Ask the server if Faves is configured
  try {
    const resp = await fetch('/faves/folders');
    if (resp.status === 400) {
      const data = await resp.json();
      if (data.error && data.error.includes('not configured')) {
        notConfigured.style.display = '';
        return;
      }
    }
  } catch (_) {}
  connectDiv.style.display = '';
})();

async function favesConnect() {
  const status     = document.getElementById('favesConnectStatus');
  const connectDiv = document.getElementById('favesConnect');
  const foldersDiv = document.getElementById('favesFolders');
  const listDiv    = document.getElementById('favesFolderList');

  status.textContent = 'Connecting…';
  status.style.color = 'var(--text-muted)';

  try {
    const resp = await fetch('/faves/folders');
    const data = await resp.json();

    if (data.error) {
      status.textContent = '✗ ' + data.error;
      status.style.color = 'var(--danger, #e55)';
      return;
    }

    const folders = data.folders || [];
    if (!folders.length) {
      status.textContent = 'No folders found.';
      return;
    }

    // Build folder checkboxes
    listDiv.innerHTML = '';
    for (const f of folders) {
      const label = document.createElement('label');
      label.style.cssText = 'display:flex; align-items:center; gap:0.5rem; font-size:0.9rem; cursor:pointer;';
      label.innerHTML = `
        <input type="checkbox" data-uuid="${esc(f.uuid)}" style="width:auto;">
        <span>${esc(f.name)}</span>
        <span style="color:var(--text-muted); font-size:0.82rem;">(${f.count} videos)</span>
      `;
      listDiv.appendChild(label);
    }

    connectDiv.style.display = 'none';
    foldersDiv.style.display = '';
    status.textContent = '';
  } catch (e) {
    status.textContent = '✗ Connection failed: ' + e.message;
    status.style.color = 'var(--danger, #e55)';
  }
}

async function favesImport() {
  const listDiv    = document.getElementById('favesFolderList');
  const statusEl   = document.getElementById('favesImportStatus');
  const urlsInput  = document.getElementById('urls');

  const selected = [...listDiv.querySelectorAll('input[type=checkbox]:checked')]
    .map(el => el.dataset.uuid)
    .filter(Boolean);

  if (!selected.length) {
    statusEl.textContent = 'Select at least one folder.';
    statusEl.style.color = 'var(--danger, #e55)';
    return;
  }

  statusEl.textContent = `Fetching URLs from ${selected.length} folder(s)… this may take a minute.`;
  statusEl.style.color = 'var(--text-muted)';

  try {
    const resp = await fetch('/faves/urls', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ folder_uuids: selected }),
    });
    const data = await resp.json();

    if (data.error) {
      statusEl.textContent = '✗ ' + data.error;
      statusEl.style.color = 'var(--danger, #e55)';
      return;
    }

    const urls = data.urls || [];
    // Append to any URLs already in the textarea
    const existing = urlsInput.value.trim();
    urlsInput.value = existing ? existing + '\n' + urls.join('\n') : urls.join('\n');
    updateUrlCount();

    statusEl.textContent = `✓ ${urls.length} URLs loaded into queue`;
    statusEl.style.color = 'var(--success)';
  } catch (e) {
    statusEl.textContent = '✗ ' + e.message;
    statusEl.style.color = 'var(--danger, #e55)';
  }
}

