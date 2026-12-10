/* Filee Web 前端：拖放、环形菜单、批量队列。 */
'use strict';

const $ = (s) => document.querySelector(s);
const $$ = (s) => Array.from(document.querySelectorAll(s));

const state = {
  files: [],          // File[]
  targets: [],        // 可选目标格式
  groups: [],
  target: null,
  options: [],
  optValues: {},
  job: null,
  poll: null,
  info: null,
  expanded: new Set(), // 已展开的格式分组
};

/* ================= 工具 ================= */

function fmtSize(n) {
  if (!n) return '0 B';
  const u = ['B', 'KB', 'MB', 'GB'];
  let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return `${n.toFixed(i === 0 ? 0 : 1)} ${u[i]}`;
}

function ext(name) {
  const i = name.lastIndexOf('.');
  return i > 0 ? name.slice(i + 1).toLowerCase() : '';
}

let toastTimer = null;
function toast(msg, isErr = false) {
  const t = $('#toast');
  t.textContent = msg;
  t.classList.toggle('err', isErr);
  t.classList.remove('hidden');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.add('hidden'), 3600);
}

async function api(url, opts) {
  const r = await fetch(url, opts);
  if (!r.ok) {
    let msg = `请求失败 (${r.status})`;
    try { const j = await r.json(); if (j.detail) msg = j.detail; } catch (e) {}
    throw new Error(msg);
  }
  return r.json();
}

/* ================= 主题 ================= */

function initTheme() {
  const saved = localStorage.getItem('filee-theme');
  const pref = window.matchMedia('(prefers-color-scheme: dark)').matches
    ? 'dark' : 'light';
  document.documentElement.dataset.theme = saved || pref;
  $('#themeBtn').addEventListener('click', () => {
    const cur = document.documentElement.dataset.theme;
    const next = cur === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = next;
    localStorage.setItem('filee-theme', next);
  });
}

/* ================= 视图切换 ================= */

function showView(name) {
  $$('.tab').forEach(t => t.classList.toggle('active', t.dataset.view === name));
  $$('.view').forEach(v => v.classList.toggle('active', v.id === `view-${name}`));
  if (name === 'recent') loadRecent();
  if (name === 'formats') renderFormats();
  if (name === 'engines') renderEngines();
}

/* ================= 元信息 ================= */

async function loadInfo() {
  try {
    state.info = await api('/api/info');
    renderFormats();
  } catch (e) {
    toast(e.message, true);
  }
}

function renderFormats() {
  if (!state.info) return;
  const box = $('#formatMatrix');
  $('#formatStats').textContent =
    `${state.info.formats} 种格式 · ${state.info.edges.toLocaleString()} 条转换路线`;
  box.innerHTML = state.info.categories.map(c => `
    <div class="fcat">
      <h4>${c.label}<span class="cnt">${c.formats.length}</span></h4>
      <div class="fmt-tags">${c.formats.map(f => `<span>${f}</span>`).join('')}</div>
    </div>`).join('');
}

function renderEngines() {
  if (!state.info) return;
  const hints = {
    ffmpeg: 'winget install Gyan.FFmpeg',
    libreoffice: 'winget install TheDocumentFoundation.LibreOffice',
    ghostscript: 'winget install ArtifexSoftware.Ghostscript',
    pandoc: 'winget install JohnMacFarlane.Pandoc',
    '7zip': 'winget install 7zip.7zip',
  };
  $('#engineList').innerHTML = state.info.engines.map(e => `
    <div class="engine ${e.available ? 'ok' : 'missing'}">
      <span class="dot"></span>
      <div class="info">
        <div class="en">${e.name}</div>
        <div class="ep">${e.available ? (e.version || e.path) : '未安装'}</div>
      </div>
      ${e.available ? '' : `<code class="cmd">${hints[e.key] || ''}</code>`}
      <span class="tag">${e.available ? '已就绪' : '可选'}</span>
    </div>`).join('');
}

/* ================= 拖放与文件收集 ================= */

function addFiles(list) {
  const incoming = Array.from(list);
  if (!incoming.length) return;
  // 去重（同名同大小视为同一个）
  const seen = new Set(state.files.map(f => `${f.name}:${f.size}`));
  let added = 0;
  for (const f of incoming) {
    const k = `${f.name}:${f.size}`;
    if (seen.has(k)) continue;
    seen.add(k);
    state.files.push(f);
    added++;
  }
  if (!added) { toast('这些文件已经在列表里了'); return; }
  $('#dropzone').classList.add('hidden');
  $('#staging').classList.remove('hidden');
  $('#progress').classList.add('hidden');
  renderStaging();
  refreshTargets();
}

function renderStaging() {
  $('#stagingCount').textContent = state.files.length;
  $('#stagingList').innerHTML = state.files.map((f, i) => `
    <li class="file-item">
      <span class="ext">${ext(f.name) || '?'}</span>
      <span class="name" title="${f.name}">${f.name}</span>
      <span class="meta">${fmtSize(f.size)}</span>
      <button class="rm" data-i="${i}" title="移除" aria-label="移除">×</button>
    </li>`).join('');
  $('#convertBtn').disabled = !state.files.length || !state.target;
}

async function refreshTargets() {
  if (!state.files.length) return;
  // 取所有文件扩展名的交集目标
  const exts = [...new Set(state.files.map(f => ext(f.name)).filter(Boolean))];
  if (!exts.length) { toast('有文件没有扩展名，无法识别格式', true); return; }
  try {
    const results = await Promise.all(exts.map(e =>
      api(`/api/targets?fmt=${encodeURIComponent(e)}`)));
    let inter = null;
    const groupsByKey = {};
    for (const r of results) {
      const set = new Set(r.targets);
      inter = inter === null ? set : new Set([...inter].filter(x => set.has(x)));
      for (const g of r.groups) groupsByKey[g.key] = g.label;
    }
    const targets = [...(inter || [])].sort();
    state.targets = targets;
    state.groups = Object.keys(groupsByKey).map(k => ({
      key: k,
      label: groupsByKey[k],
      formats: targets.filter(t => categoryOf(t) === k),
    })).filter(g => g.formats.length);

    if (state.target && !targets.includes(state.target)) state.target = null;
    renderTargets();
    // 默认选最常用的目标，而不是字母序第一个（否则 PNG 会默认转成 3gp）
    if (!state.target && targets.length) selectTarget(sortFormats(targets)[0]);
  } catch (e) {
    toast(e.message, true);
  }
}

let catMap = null;
function categoryOf(fmt) {
  if (!catMap && state.info) {
    catMap = {};
    for (const c of state.info.categories) for (const f of c.formats) catMap[f] = c.key;
  }
  return (catMap && catMap[fmt]) || 'data';
}

/* 常用格式排在前面：字母序会把 PNG/JPG/WEBP 埋在一堆生僻格式中间 */
const POPULAR = [
  'pdf', 'png', 'jpg', 'jpeg', 'webp', 'gif', 'svg', 'heic', 'avif', 'ico', 'tif', 'tiff', 'bmp',
  'docx', 'doc', 'odt', 'rtf', 'txt', 'md', 'markdown', 'html', 'htm', 'epub',
  'xlsx', 'xls', 'csv', 'tsv', 'ods', 'json', 'yaml', 'yml', 'xml', 'toml',
  'mp4', 'mkv', 'webm', 'mov', 'avi', 'mp3', 'wav', 'flac', 'aac', 'm4a', 'ogg',
  'zip', '7z', 'tar', 'gz', 'iso',
  'ttf', 'otf', 'woff', 'woff2',
  'srt', 'vtt', 'ass',
  'stl', 'obj', 'glb', 'gltf', 'ply',
  'geojson', 'kml', 'gpx', 'dxf',
];
const POPULAR_RANK = new Map(POPULAR.map((f, i) => [f, i]));

function sortFormats(list) {
  return [...list].sort((a, b) => {
    const ra = POPULAR_RANK.has(a) ? POPULAR_RANK.get(a) : 9999;
    const rb = POPULAR_RANK.has(b) ? POPULAR_RANK.get(b) : 9999;
    if (ra !== rb) return ra - rb;
    return a.localeCompare(b);
  });
}

function renderTargets() {
  const q = $('#targetFilter').value.trim().toLowerCase();
  const box = $('#targetGroups');
  const html = state.groups.map(g => {
    const fs = sortFormats(q ? g.formats.filter(f => f.includes(q)) : g.formats);
    if (!fs.length) return '';
    // 搜索时全部展开；否则超过 18 个就折叠，剩下点"展开全部"
    const collapsed = !q && !state.expanded.has(g.key) && fs.length > 18;
    const shown = collapsed ? fs.slice(0, 18) : fs;
    return `<div class="tg">
      <div class="tg-label">${g.label}<span class="tg-count">${fs.length}</span></div>
      <div class="tg-chips">${shown.map(f =>
        `<button class="chip${f === state.target ? ' on' : ''}" data-fmt="${f}">${f}</button>`
      ).join('')}${collapsed
        ? `<button class="chip more" data-more="${g.key}">+${fs.length - 18} 更多</button>`
        : ''}</div>
    </div>`;
  }).join('');
  box.innerHTML = html || '<p class="empty">没有匹配的目标格式</p>';
}

async function selectTarget(fmt) {
  state.target = fmt;
  renderTargets();
  renderStaging();
  await loadOptions();
  await loadRoute();
}

async function loadRoute() {
  const box = $('#routeInfo');
  if (!state.files.length || !state.target) { box.innerHTML = ''; return; }
  const e = ext(state.files[0].name);
  try {
    const r = await api(`/api/route?src=${e}&dst=${state.target}`);
    if (!r.ok) { box.textContent = '这条路线不可用'; return; }
    if (!r.route.length) { box.innerHTML = `<code>${state.target}</code> 处理`; return; }
    box.innerHTML = '路线：' + r.route.map(s =>
      `<code>${s.src}</code> → <code>${s.dst}</code>`).join(' · ')
      + ` <span style="opacity:.7">(${r.route.map(s => s.engine).join(', ')})</span>`;
  } catch (e) { box.textContent = ''; }
}

async function loadOptions() {
  const e = ext(state.files[0].name);
  const body = $('#optionsBody');
  if (!state.target || !e) { body.innerHTML = ''; state.options = []; return; }
  try {
    const r = await api(`/api/options?src=${e}&dst=${state.target}`);
    state.options = r.options || [];
    renderOptions();
  } catch (err) { state.options = []; body.innerHTML = ''; }
}

function renderOptions() {
  const body = $('#optionsBody');
  if (!state.options.length) {
    body.innerHTML = '<p class="empty" style="padding:8px 0">这条路线没有可调参数</p>';
    return;
  }
  body.innerHTML = state.options.map(o => {
    const v = state.optValues[o.key] ?? o.default;
    const id = `opt-${o.key}`;
    if (o.kind === 'bool') {
      return `<div class="opt check">
        <input type="checkbox" id="${id}" data-key="${o.key}" ${v ? 'checked' : ''}>
        <label for="${id}">${o.label}</label>
        ${o.help ? `<span class="help" style="grid-column:2">${o.help}</span>` : ''}
      </div>`;
    }
    if (o.kind === 'select') {
      return `<div class="opt">
        <label for="${id}">${o.label}</label>
        <select id="${id}" data-key="${o.key}">${(o.choices || []).map(c =>
          `<option value="${c.value}"${String(c.value) === String(v) ? ' selected' : ''}>${c.label}</option>`
        ).join('')}</select>
        ${o.help ? `<span class="help">${o.help}</span>` : ''}
      </div>`;
    }
    return `<div class="opt">
      <label for="${id}">${o.label}</label>
      <input type="${o.kind === 'number' ? 'number' : 'text'}" id="${id}"
             data-key="${o.key}" value="${v ?? ''}"
             ${o.min != null ? `min="${o.min}"` : ''}
             ${o.max != null ? `max="${o.max}"` : ''}
             ${o.step != null ? `step="${o.step}"` : ''}>
      ${o.help ? `<span class="help">${o.help}</span>` : ''}
    </div>`;
  }).join('');
}

function collectOptions() {
  const out = {};
  $$('#optionsBody [data-key]').forEach(el => {
    const k = el.dataset.key;
    if (el.type === 'checkbox') out[k] = el.checked;
    else if (el.type === 'number') out[k] = el.value === '' ? '' : Number(el.value);
    else out[k] = el.value;
  });
  return out;
}

/* ================= 提交转换 ================= */

async function startConvert() {
  if (!state.files.length || !state.target) return;
  const fd = new FormData();
  for (const f of state.files) fd.append('files', f, f.name);
  fd.append('target', state.target);
  fd.append('options', JSON.stringify(collectOptions()));
  $('#convertBtn').disabled = true;
  try {
    const job = await api('/api/convert', { method: 'POST', body: fd });
    state.job = job;
    $('#staging').classList.add('hidden');
    $('#progress').classList.remove('hidden');
    $('#jobDone').classList.add('hidden');
    $('#cancelBtn').classList.remove('hidden');
    $('#progressTitle').textContent = '正在转换…';
    renderJob(job);
    pollJob(job.id);
  } catch (e) {
    toast(e.message, true);
    $('#convertBtn').disabled = false;
  }
}

function pollJob(id) {
  clearInterval(state.poll);
  state.poll = setInterval(async () => {
    try {
      const job = await api(`/api/job/${id}`);
      renderJob(job);
      if (job.status !== 'running' && job.status !== 'pending') {
        clearInterval(state.poll);
        finishJob(job);
      }
    } catch (e) {
      clearInterval(state.poll);
      toast(e.message, true);
    }
  }, 350);
}

function renderJob(job) {
  const pct = Math.round(job.progress * 100);
  const C = 2 * Math.PI * 42;
  $('#ringFg').style.strokeDasharray = C;
  $('#ringFg').style.strokeDashoffset = C * (1 - job.progress);
  $('#ringText').textContent = `${pct}%`;
  const ok = job.files.filter(f => f.status === 'done').length;
  const bad = job.files.filter(f => f.status === 'error').length;
  $('#progressSub').textContent =
    `${job.finished} / ${job.total} 个文件` +
    (ok ? ` · 成功 ${ok}` : '') + (bad ? ` · 失败 ${bad}` : '');

  $('#jobList').innerHTML = job.files.map(f => {
    const st = { pending: '排队中', running: '转换中', done: '完成',
                 error: '失败', cancelled: '已取消' }[f.status] || f.status;
    const pctF = Math.round(f.progress * 100);
    return `<li class="file-item ${f.status}">
      <span class="ext">${f.dst_format}</span>
      <span class="name" title="${f.src_name}">${f.src_name}</span>
      <span class="meta">${f.size_in ? fmtSize(f.size_in) : ''}${
        f.size_out ? ' → ' + fmtSize(f.size_out) : ''}</span>
      <span class="bar"><i style="width:${pctF}%"></i></span>
      <span class="status ${f.status}">${st}</span>
      ${f.status === 'done' ? `<a class="dl" href="${f.download}" download>下载</a>` : ''}
      ${f.message ? `<span class="msg">${f.message}</span>` : ''}
    </li>`;
  }).join('');
}

function finishJob(job) {
  const ok = job.files.filter(f => f.status === 'done').length;
  const bad = job.files.filter(f => f.status === 'error').length;
  $('#progressTitle').textContent = bad ? `完成，${bad} 个失败` : '全部转换完成';
  if (ok) $('#jobDone').classList.remove('hidden');
  $('#downloadZipBtn').classList.toggle('hidden', ok < 2);
  // 任务结束了，"取消"按钮就没意义了
  $('#cancelBtn').classList.add('hidden');
  state.job = job;
}

async function cancelJob() {
  if (!state.job) return;
  try { await api(`/api/job/${state.job.id}/cancel`, { method: 'POST' }); }
  catch (e) { toast(e.message, true); }
}

function resetAll() {
  clearInterval(state.poll);
  state.files = [];
  state.target = null;
  state.job = null;
  $('#staging').classList.add('hidden');
  $('#progress').classList.add('hidden');
  $('#dropzone').classList.remove('hidden');
  $('#targetFilter').value = '';
  renderStaging();
}

/* ================= 最近 ================= */

async function loadRecent() {
  try {
    const r = await api('/api/recent');
    const grid = $('#recentGrid');
    $('#recentEmpty').classList.toggle('hidden', r.files.length > 0);
    grid.innerHTML = r.files.map(f => `
      <div class="rcard">
        <div class="thumb">${f.preview
          ? `<img src="${f.preview}" alt="">`
          : `<span class="ph">${f.dst_format}</span>`}</div>
        <div class="rn" title="${f.output_name}">${f.output_name}</div>
        <div class="rm">
          <span>${f.src_format} → ${f.dst_format}</span>
          <span>${fmtSize(f.size_out)}</span>
        </div>
        <a href="${f.download}" download>下载</a>
      </div>`).join('');
  } catch (e) { toast(e.message, true); }
}

/* ================= 环形菜单 ================= */

const donut = {
  el: null, svg: null, items: [], hover: null,

  init() {
    this.el = $('#donut');
    this.svg = $('#donutSvg');
    // 鼠标移动到某个扇区
    this.svg.addEventListener('mousemove', (e) => {
      const t = e.target;
      if (t && t.tagName === 'path' && t.dataset.fmt) {
        $('#donutLabel').textContent = t.dataset.fmt;
      }
    });
    // 点空白处关闭
    document.addEventListener('mousedown', (e) => {
      if (this.el.classList.contains('hidden')) return;
      if (!this.el.contains(e.target)) this.close();
    });
  },

  open(x, y, formats, label) {
    if (!formats.length) return;
    this.items = formats.slice(0, 14);
    const n = this.items.length;
    const R1 = 190, R0 = 62;
    const parts = [];
    for (let i = 0; i < n; i++) {
      const a0 = (i / n) * Math.PI * 2 - Math.PI / 2;
      const a1 = ((i + 1) / n) * Math.PI * 2 - Math.PI / 2;
      const d = this.arc(R0, R1, a0, a1);
      const am = (a0 + a1) / 2;
      const tx = Math.cos(am) * (R0 + R1) / 2;
      const ty = Math.sin(am) * (R0 + R1) / 2;
      parts.push(
        `<path class="slice" data-fmt="${this.items[i]}" d="${d}"></path>` +
        `<text x="${tx.toFixed(1)}" y="${ty.toFixed(1)}">${this.items[i]}</text>`);
    }
    this.svg.innerHTML = parts.join('');
    $('#donutLabel').textContent = label || '格式';
    // 夹在视口内，别被边缘裁掉
    const half = 200;
    const cx = Math.min(Math.max(x, half + 8), window.innerWidth - half - 8);
    const cy = Math.min(Math.max(y, half + 8), window.innerHeight - half - 8);
    this.el.style.left = `${cx}px`;
    this.el.style.top = `${cy}px`;
    this.el.classList.remove('hidden');
    this.svg.querySelectorAll('path.slice').forEach(p => {
      p.addEventListener('click', () => {
        const fmt = p.dataset.fmt;
        this.close();
        addFiles(state.pendingDrop || []);
        setTimeout(() => selectTarget(fmt), 80);
      });
    });
  },

  arc(r0, r1, a0, a1) {
    const p = (r, a) => `${(Math.cos(a) * r).toFixed(2)},${(Math.sin(a) * r).toFixed(2)}`;
    const large = a1 - a0 > Math.PI ? 1 : 0;
    return `M${p(r1, a0)} A${r1},${r1} 0 ${large} 1 ${p(r1, a1)} ` +
           `L${p(r0, a1)} A${r0},${r0} 0 ${large} 0 ${p(r0, a0)} Z`;
  },

  close() { this.el.classList.add('hidden'); },
};

/** 拖放后弹环形菜单：取第一个文件的常用目标格式。 */
async function openDonutFor(x, y) {
  const files = state.pendingDrop || [];
  if (!files.length) return;
  const e = ext(files[0].name);
  if (!e) { addFiles(files); return; }
  try {
    const r = await api(`/api/targets?fmt=${encodeURIComponent(e)}`);
    // 环形菜单只放得下十来个：先挑常用格式，且"同类"优先
    // （拖 MP4 时先给 mp3/mkv/webm，而不是一堆图片格式）
    const srcCat = r.category || categoryOf(e);
    const popular = sortFormats(r.targets).filter(f => POPULAR_RANK.has(f));
    const pool = popular.length ? popular : sortFormats(r.targets);
    const sameCat = pool.filter(f => categoryOf(f) === srcCat);
    const rest = pool.filter(f => categoryOf(f) !== srcCat);
    const picks = [...sameCat, ...rest].slice(0, 12);
    donut.open(x, y, picks, e);
  } catch (err) {
    addFiles(files);
  }
}

/* ================= 事件绑定 ================= */

function bind() {
  // 视图切换
  $$('.tab').forEach(t => t.addEventListener('click', () => showView(t.dataset.view)));

  const dz = $('#dropzone');
  const input = $('#fileInput');
  dz.addEventListener('click', () => input.click());
  $('#browseBtn').addEventListener('click', (e) => { e.stopPropagation(); input.click(); });
  $('#addMoreBtn').addEventListener('click', () => input.click());
  input.addEventListener('change', () => { addFiles(input.files); input.value = ''; });

  // 拖放（整个窗口）
  let dragDepth = 0;
  window.addEventListener('dragenter', (e) => {
    if (!e.dataTransfer || !Array.from(e.dataTransfer.types).includes('Files')) return;
    e.preventDefault();
    dragDepth++;
    dz.classList.add('over');
  });
  window.addEventListener('dragover', (e) => {
    if (e.dataTransfer && Array.from(e.dataTransfer.types).includes('Files')) {
      e.preventDefault();
      e.dataTransfer.dropEffect = 'copy';
    }
  });
  window.addEventListener('dragleave', () => {
    dragDepth = Math.max(0, dragDepth - 1);
    if (!dragDepth) dz.classList.remove('over');
  });
  window.addEventListener('drop', (e) => {
    if (!e.dataTransfer || !e.dataTransfer.files.length) return;
    e.preventDefault();
    dragDepth = 0;
    dz.classList.remove('over');
    // 拖进来就在光标处弹环形菜单（Filee 的招牌交互）
    state.pendingDrop = Array.from(e.dataTransfer.files);
    openDonutFor(e.clientX, e.clientY);
  });

  // 文件列表删除
  $('#stagingList').addEventListener('click', (e) => {
    const b = e.target.closest('.rm');
    if (!b) return;
    state.files.splice(Number(b.dataset.i), 1);
    if (!state.files.length) resetAll(); else { renderStaging(); refreshTargets(); }
  });
  $('#clearBtn').addEventListener('click', resetAll);

  // 目标格式
  $('#targetGroups').addEventListener('click', (e) => {
    const more = e.target.closest('.chip.more');
    if (more) {
      state.expanded.add(more.dataset.more);
      renderTargets();
      return;
    }
    const c = e.target.closest('.chip');
    if (c) selectTarget(c.dataset.fmt);
  });
  $('#targetFilter').addEventListener('input', renderTargets);

  // 选项
  $('#optionsToggle').addEventListener('click', () => {
    const t = $('#optionsToggle');
    const open = t.getAttribute('aria-expanded') === 'true';
    t.setAttribute('aria-expanded', String(!open));
    $('#optionsBody').classList.toggle('hidden', open);
  });
  $('#optionsBody').addEventListener('change', (e) => {
    const k = e.target.dataset.key;
    if (!k) return;
    state.optValues[k] = e.target.type === 'checkbox' ? e.target.checked : e.target.value;
  });

  // 转换
  $('#convertBtn').addEventListener('click', startConvert);
  $('#cancelBtn').addEventListener('click', cancelJob);
  $('#newBtn').addEventListener('click', resetAll);
  $('#downloadZipBtn').addEventListener('click', () => {
    if (state.job) window.location.href = `/api/download-zip/${state.job.id}`;
  });

  // 最近 / 引擎
  $('#refreshRecentBtn').addEventListener('click', loadRecent);
  $('#rescanBtn').addEventListener('click', async () => {
    try {
      const r = await api('/api/engines?refresh=true');
      state.info.engines = r.engines;
      renderEngines();
      toast('引擎状态已刷新');
    } catch (e) { toast(e.message, true); }
  });

  // Esc 关闭环形菜单
  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') donut.close();
  });
}

/* ================= 启动 ================= */

initTheme();
donut.init();
bind();
loadInfo();
