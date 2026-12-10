/* 格式转盘 · 桌面版前端
 *
 * 同一个界面有两种运行方式：
 *   - 桌面模式（pywebview 外壳）：文件按本地路径直接转换，结果落在源文件旁边；
 *   - 网页模式（浏览器打开 /dial/）：文件走上传，结果落在默认输出目录。
 */
'use strict';

const $ = (s) => document.querySelector(s);
const $$ = (s) => Array.from(document.querySelectorAll(s));

/* ================= 常量 ================= */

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

// 外圈分类用短名，扇区窄也能放下
const CAT_SHORT = {
  image: '图片', vector: '矢量', pdf: 'PDF', document: '文档', spreadsheet: '表格',
  presentation: '演示', hwp: 'HWP', text: '文本', ebook: '电子书', video: '视频',
  audio: '音频', subtitle: '字幕', archive: '压缩', font: '字体', data: '数据',
  model3d: '3D', geo: '地理', cad: 'CAD', palette: '色板',
};
const CAT_HUE = {
  image: 262, vector: 292, pdf: 350, document: 212, spreadsheet: 152,
  presentation: 28, hwp: 190, text: 232, ebook: 320, video: 8,
  audio: 44, subtitle: 96, archive: 176, font: 250, data: 200,
  model3d: 280, geo: 128, cad: 18, palette: 310, rec: 252,
};

const SLOT = 30;                 // 内圈每格角度
const VISIBLE = 150;             // 内圈可见半角（度）
const R = { in0: 98, in1: 176, out0: 194, out1: 252 };
const VIEW_HALF = 290;           // viewBox 半宽

/* ================= 状态 ================= */

const state = {
  bridge: null,
  desktop: false,
  token: '',
  cfg: {},
  settings: {},

  items: [],                     // {name, size, path?, file?}
  targets: [],
  groups: [],
  catMap: {},
  srcCat: '',
  catKey: 'rec',
  rec: [],

  target: null,
  options: [],
  optValues: {},

  job: null,
  poll: null,
  info: null,

  about: null,                   // /api/about 的内容
  update: null,                  // 最近一次检查更新的结果
  checking: false,
  themeMode: 'dark',             // dark | light | auto
};

/* ================= 小工具 ================= */

function fmtSize(n) {
  if (!n) return '0 B';
  const u = ['B', 'KB', 'MB', 'GB'];
  let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return `${n.toFixed(i === 0 ? 0 : 1)} ${u[i]}`;
}

function extOf(name) {
  const i = String(name).lastIndexOf('.');
  return i > 0 ? String(name).slice(i + 1).toLowerCase() : '';
}

function baseName(p) {
  const s = String(p).replace(/[\\/]+$/, '');
  const i = Math.max(s.lastIndexOf('/'), s.lastIndexOf('\\'));
  return i >= 0 ? s.slice(i + 1) : s;
}

let toastTimer = null;
function toast(msg, isErr = false) {
  const t = $('#toast');
  t.textContent = msg;
  t.classList.toggle('err', !!isErr);
  t.classList.remove('hidden');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.add('hidden'), 3600);
}

async function api(url, opts = {}) {
  const headers = Object.assign({}, opts.headers || {});
  if (state.token) headers['X-Dial-Token'] = state.token;
  const r = await fetch(url, Object.assign({}, opts, { headers }));
  if (!r.ok) {
    let msg = `请求失败 (${r.status})`;
    try {
      const j = await r.json();
      if (j.detail) msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail);
    } catch (e) { /* 忽略 */ }
    throw new Error(msg);
  }
  return r.json();
}

function sortFormats(list) {
  return [...list].sort((a, b) => {
    const ra = POPULAR_RANK.has(a) ? POPULAR_RANK.get(a) : 9999;
    const rb = POPULAR_RANK.has(b) ? POPULAR_RANK.get(b) : 9999;
    return ra !== rb ? ra - rb : a.localeCompare(b);
  });
}

function categoryOf(fmt) {
  return state.catMap[fmt] || 'data';
}

function isDark() {
  return document.documentElement.dataset.theme === 'dark';
}

function catFill(key, on) {
  const h = CAT_HUE[key] ?? 250;
  if (on) return `hsl(${h} 72% 60%)`;
  return isDark() ? `hsl(${h} 42% 24%)` : `hsl(${h} 70% 93%)`;
}

/* ================= 桌面桥接 ================= */

function bridgeReady() {
  // 桌面外壳用 /dial/?desktop=1 打开页面，界面据此决定要不要等桥接对象；
  // 浏览器里直接打开时立刻返回，避免白等。
  const want = new URLSearchParams(location.search).has('desktop');
  return new Promise((resolve) => {
    const t0 = Date.now();
    const limit = want ? 8000 : 0;
    const tick = () => {
      const pw = window.pywebview;
      if (pw && pw.api && typeof pw.api.get_config === 'function') return resolve(pw.api);
      if (Date.now() - t0 >= limit) return resolve(null);
      setTimeout(tick, 120);
    };
    window.addEventListener('pywebviewready', tick, { once: true });
    tick();
  });
}

function call(name, ...args) {
  if (!state.bridge || typeof state.bridge[name] !== 'function') return null;
  return state.bridge[name](...args);
}

/* ================= 主题 ================= */

function resolveTheme(mode) {
  if (mode === 'light' || mode === 'dark') return mode;
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme === 'light' ? 'light' : 'dark';
  if (state.items.length) dial.renderAll();
  renderSettings();
  renderAbout();
}

/** 切换主题：dark / light / auto（跟随系统）。 */
function setThemeMode(mode, silent) {
  state.themeMode = (mode === 'light' || mode === 'dark') ? mode : 'auto';
  localStorage.setItem('dialfile-theme', state.themeMode);
  applyTheme(resolveTheme(state.themeMode));
  if (!silent && state.desktop) saveSettings({ theme: state.themeMode });
}

/* ================= 文件 ================= */

function addItems(list) {
  const incoming = (list || []).filter((x) => x && x.name);
  if (!incoming.length) return;
  const seen = new Set(state.items.map((f) => f.path || `${f.name}:${f.size}`));
  let added = 0;
  for (const it of incoming) {
    const k = it.path || `${it.name}:${it.size}`;
    if (seen.has(k)) continue;
    seen.add(k);
    state.items.push(it);
    added++;
  }
  if (!added) { toast('这些文件已经在列表里了'); return; }
  document.body.classList.add('has-files');
  renderFiles();
  refreshTargets();
}

function renderFiles() {
  $('#fileCount').textContent = state.items.length;
  $('#fileEmpty').classList.toggle('hidden', state.items.length > 0);
  $('#fileList').innerHTML = state.items.map((f, i) => `
    <li class="file-item">
      <span class="ext">${extOf(f.name) || '?'}</span>
      <span class="name" title="${f.path || f.name}">${f.name}</span>
      <span class="meta">${f.size ? fmtSize(f.size) : ''}</span>
      <button class="rm" data-i="${i}" title="移除" aria-label="移除">×</button>
    </li>`).join('');
  updateHub();
}

function removeItem(i) {
  state.items.splice(i, 1);
  if (!state.items.length) { clearItems(); return; }
  renderFiles();
  refreshTargets();
}

function clearItems() {
  state.items = [];
  state.targets = [];
  state.groups = [];
  state.rec = [];
  state.target = null;
  state.options = [];
  document.body.classList.remove('has-files');
  dial.setCats([]);
  dial.setItems([]);
  renderFiles();
  renderTarget();
  renderOptions();
}

/* ================= 目标格式 ================= */

async function refreshTargets() {
  const exts = [...new Set(state.items.map((f) => extOf(f.name)).filter(Boolean))];
  if (!exts.length) { toast('有文件没有扩展名，无法识别格式', true); return; }
  try {
    const results = await Promise.all(exts.map((e) =>
      api(`/api/targets?fmt=${encodeURIComponent(e)}`)));

    let inter = null;
    const labels = {};
    for (const r of results) {
      const set = new Set(r.targets);
      inter = inter === null ? set : new Set([...inter].filter((x) => set.has(x)));
      for (const g of r.groups) labels[g.key] = g.label;
    }
    const targets = sortFormats([...(inter || [])]);
    state.targets = targets;
    state.srcCat = results[0].category || categoryOf(exts[0]);
    state.groups = Object.keys(labels)
      .map((k) => ({ key: k, label: labels[k], formats: targets.filter((t) => categoryOf(t) === k) }))
      .filter((g) => g.formats.length);

    // 推荐：常用格式，且同类优先（拖 MP4 先给 mp3/mkv/webm）
    const popular = targets.filter((f) => POPULAR_RANK.has(f));
    const pool = popular.length ? popular : targets;
    const same = pool.filter((f) => categoryOf(f) === state.srcCat);
    const rest = pool.filter((f) => categoryOf(f) !== state.srcCat);
    state.rec = [...same, ...rest].slice(0, 24);

    if (!targets.length) {
      toast('这批文件的格式没有共同的目标格式', true);
      dial.setCats([]);
      dial.setItems([]);
      return;
    }

    state.catKey = 'rec';
    dial.setCats([{ key: 'rec', label: '推荐', formats: state.rec }, ...state.groups]);
    dial.setItems(state.rec);
    if (state.target && targets.includes(state.target)) {
      dial.focusFmt(state.target, true);
    } else {
      dial.focusAt(0, true);
    }
  } catch (e) {
    toast(e.message, true);
  }
}

function renderTarget() {
  const srcs = [...new Set(state.items.map((f) => extOf(f.name)).filter(Boolean))];
  $('#srcChip').textContent = srcs.length === 1 ? srcs[0] : (srcs.length ? `${srcs.length} 种` : '—');
  $('#dstChip').textContent = state.target || '—';
  updateHub();
  const box = $('#routeInfo');
  if (!state.target || !srcs.length) { box.textContent = ''; return; }
  api(`/api/route?src=${encodeURIComponent(srcs[0])}&dst=${encodeURIComponent(state.target)}`)
    .then((r) => {
      if (state.target !== $('#dstChip').textContent) return;
      if (!r.ok) { box.textContent = '这条路线不可用'; return; }
      const hops = r.route.map((s) => `${s.src}→${s.dst}`).join(' · ');
      box.textContent = r.route.length > 1 ? `${r.route.length} 跳：${hops}` : hops;
      box.title = r.route.map((s) => `${s.src} → ${s.dst}（${s.engine}）`).join('\n');
    })
    .catch(() => { box.textContent = ''; });
}

function updateHub() {
  const n = state.items.length;
  const srcs = [...new Set(state.items.map((f) => extOf(f.name)).filter(Boolean))];
  $('#hubFrom').textContent = n
    ? (srcs.length === 1 ? `${srcs[0]} →` : `${srcs.length} 种格式 →`)
    : '拖入文件';
  $('#hubFmt').textContent = state.target || (n ? '选择格式' : '—');
  $('#hubSub').textContent = n
    ? `${n} 个文件`
    : (state.info ? `${state.info.formats} 种格式 · ${state.info.edges.toLocaleString()} 条路线` : '本地离线转换');
  $('#hubGo').disabled = !(n && state.target);
}

async function selectTarget(fmt) {
  if (!fmt || fmt === state.target) { updateHub(); return; }
  state.target = fmt;
  renderTarget();
  await loadOptions();
}

async function loadOptions() {
  const src = state.items.length ? extOf(state.items[0].name) : '';
  if (!state.target || !src) { state.options = []; renderOptions(); return; }
  try {
    const r = await api(`/api/options?src=${encodeURIComponent(src)}&dst=${encodeURIComponent(state.target)}`);
    state.options = r.options || [];
  } catch (e) { state.options = []; }
  renderOptions();
}

function renderOptions() {
  const body = $('#optionsBody');
  if (!state.options.length) {
    body.innerHTML = '<p class="empty small">这条路线没有可调参数</p>';
    return;
  }
  body.innerHTML = state.options.map((o) => {
    const v = state.optValues[o.key] ?? o.default;
    const id = `opt-${o.key}`;
    if (o.kind === 'bool') {
      return `<div class="opt check">
        <input type="checkbox" id="${id}" data-key="${o.key}" ${v ? 'checked' : ''}>
        <label for="${id}">${o.label}</label>
        ${o.help ? `<span class="help">${o.help}</span>` : ''}
      </div>`;
    }
    if (o.kind === 'select') {
      return `<div class="opt">
        <label for="${id}">${o.label}</label>
        <select id="${id}" data-key="${o.key}">${(o.choices || []).map((c) =>
          `<option value="${c.value}"${String(c.value) === String(v) ? ' selected' : ''}>${c.label}</option>`
        ).join('')}</select>
        ${o.help ? `<span class="help">${o.help}</span>` : ''}
      </div>`;
    }
    return `<div class="opt">
      <label for="${id}">${o.label}</label>
      <input type="${o.kind === 'number' ? 'number' : 'text'}" id="${id}" data-key="${o.key}"
             value="${v ?? ''}"
             ${o.min != null ? `min="${o.min}"` : ''}
             ${o.max != null ? `max="${o.max}"` : ''}
             ${o.step != null ? `step="${o.step}"` : ''}>
      ${o.help ? `<span class="help">${o.help}</span>` : ''}
    </div>`;
  }).join('');
}

function collectOptions() {
  const out = {};
  $$('#optionsBody [data-key]').forEach((el) => {
    const k = el.dataset.key;
    if (el.type === 'checkbox') out[k] = el.checked;
    else if (el.type === 'number') out[k] = el.value === '' ? '' : Number(el.value);
    else out[k] = el.value;
  });
  return out;
}

/* ================= 转盘 ================= */

function polar(r, deg) {
  const a = (deg * Math.PI) / 180;
  return [r * Math.sin(a), -r * Math.cos(a)];
}

function sector(r0, r1, a0, a1) {
  const p = (r, a) => polar(r, a).map((v) => v.toFixed(2)).join(',');
  const large = Math.abs(a1 - a0) > 180 ? 1 : 0;
  return `M${p(r1, a0)} A${r1},${r1} 0 ${large} 1 ${p(r1, a1)} ` +
         `L${p(r0, a1)} A${r0},${r0} 0 ${large} 0 ${p(r0, a0)} Z`;
}

function normDeg(d) {
  let x = ((d + 180) % 360 + 360) % 360 - 180;
  return x;
}

const dial = {
  items: [],
  cats: [],
  offset: 0,
  goal: null,
  raf: null,
  drag: null,

  setItems(list) {
    this.items = list || [];
    this.offset = 0;
    this.goal = null;
    cancelAnimationFrame(this.raf);
    this.raf = null;
    this.renderInner();
  },

  setCats(cats) {
    this.cats = cats || [];
    this.renderOuter();
  },

  renderAll() { this.renderOuter(); this.renderInner(); },

  get n() { return this.items.length; },

  /** 当前指针（正上方）那一格的下标。 */
  focusIndex() {
    const n = this.n;
    if (!n) return -1;
    return ((Math.round(this.goal ?? this.offset) % n) + n) % n;
  },

  focused() { return this.items[this.focusIndex()] || null; },

  /** 把指针转到第 i 格。 */
  focusAt(i, instant) {
    if (!this.n) return;
    const cur = Math.round(this.goal ?? this.offset);
    // 走最近的那一侧
    let delta = i - (((cur % this.n) + this.n) % this.n);
    if (delta > this.n / 2) delta -= this.n;
    if (delta < -this.n / 2) delta += this.n;
    this.animateTo(cur + delta, instant);
  },

  focusFmt(fmt, instant) {
    const i = this.items.indexOf(fmt);
    if (i >= 0) this.focusAt(i, instant);
  },

  rotate(steps) {
    if (!this.n) return;
    this.animateTo(Math.round(this.goal ?? this.offset) + steps);
  },

  animateTo(v, instant) {
    if (instant) {
      this.offset = v;
      this.goal = null;
      this.renderInner();
      this.onFocus();
      return;
    }
    this.goal = v;
    if (!this.raf) this.raf = requestAnimationFrame(() => this.tick());
  },

  tick() {
    this.raf = null;
    const g = this.goal;
    if (g === null) return;
    const d = g - this.offset;
    if (Math.abs(d) < 0.01) {
      this.offset = g;
      this.goal = null;
      this.renderInner();
      this.onFocus();
      return;
    }
    this.offset += d * 0.28;
    this.renderInner();
    this.raf = requestAnimationFrame(() => this.tick());
  },

  onFocus() {
    const f = this.focused();
    if (f) selectTarget(f);
  },

  /** 内圈的几何参数：格式少时平铺成一整圈，多时只显示指针附近的窗口。 */
  metrics() {
    const n = this.n;
    if (n <= 12) return { slot: 360 / n, visible: 180 };
    return { slot: SLOT, visible: VISIBLE };
  },

  /** 第 i 格相对指针的角度（度），走最短的那一侧。 */
  angleOf(i) {
    const n = this.n;
    let d = i - this.offset;
    d = ((d % n) + n) % n;
    if (d > n / 2) d -= n;
    return d * this.metrics().slot;
  },

  renderInner() {
    const g = $('#ringInner');
    const n = this.n;
    if (!n) { g.innerHTML = ''; return; }
    const { slot, visible } = this.metrics();
    const focus = this.focusIndex();
    const parts = [];
    for (let i = 0; i < n; i++) {
      // 用"最短环绕距离"算角度：既不会让绕了一圈的扇区叠在正上方，
      // 也能让最后一格紧挨着第一格。
      const c = this.angleOf(i);
      if (Math.abs(c) > visible) continue;
      const k = 1 - Math.abs(c) / (visible + 1);
      const on = i === focus;
      const [tx, ty] = polar((R.in0 + R.in1) / 2, c);
      const label = this.items[i];
      const fs = label.length > 6 ? 10 : (label.length > 4 ? 11 : 12.5);
      parts.push(
        `<g class="slice inner${on ? ' on' : ''}" data-i="${i}" style="opacity:${(0.3 + 0.7 * k).toFixed(2)}">` +
        `<path d="${sector(R.in0, R.in1, c - slot / 2 + 1.2, c + slot / 2 - 1.2)}" ` +
        `style="fill:${on ? 'var(--accent)' : 'var(--ring)'};stroke:var(--ring-stroke);stroke-width:1"></path>` +
        `<text x="${tx.toFixed(1)}" y="${ty.toFixed(1)}" style="font-size:${fs}px">${label}</text></g>`);
    }
    g.innerHTML = parts.join('');
  },

  renderOuter() {
    const g = $('#ringOuter');
    const m = this.cats.length;
    if (!m) { g.innerHTML = ''; return; }
    const step = 360 / m;
    const parts = [];
    for (let i = 0; i < m; i++) {
      const c = this.cats[i];
      const a0 = i * step - step / 2 + 0.8;
      const a1 = i * step + step / 2 - 0.8;
      const [tx, ty] = polar((R.out0 + R.out1) / 2, i * step);
      const on = c.key === state.catKey;
      parts.push(
        `<g class="slice outer${on ? ' on' : ''}" data-key="${c.key}">` +
        `<path d="${sector(R.out0, R.out1, a0, a1)}" style="fill:${catFill(c.key, on)};stroke:var(--ring-stroke);stroke-width:1"></path>` +
        `<text x="${tx.toFixed(1)}" y="${ty.toFixed(1)}">${CAT_SHORT[c.key] || c.label}</text></g>`);
    }
    g.innerHTML = parts.join('');
  },

  setCategory(key) {
    if (!this.cats.some((c) => c.key === key)) return;
    state.catKey = key;
    const cat = this.cats.find((c) => c.key === key);
    this.renderOuter();
    this.setItems(cat.formats);
    this.focusAt(0, true);
  },

  stepCategory(d) {
    if (!this.cats.length) return;
    const i = this.cats.findIndex((c) => c.key === state.catKey);
    const j = (i + d + this.cats.length) % this.cats.length;
    this.setCategory(this.cats[j].key);
  },

  /* 命中测试：把鼠标位置换算成 viewBox 坐标 */
  locate(ev) {
    const svg = $('#dial');
    const rect = svg.getBoundingClientRect();
    const scale = rect.width / (VIEW_HALF * 2);
    const px = (ev.clientX - (rect.left + rect.width / 2)) / scale;
    const py = (ev.clientY - (rect.top + rect.height / 2)) / scale;
    return { r: Math.hypot(px, py), deg: (Math.atan2(px, -py) * 180) / Math.PI };
  },

  hitInner(loc) {
    const n = this.n;
    if (!n || loc.r < R.in0 || loc.r > R.in1) return -1;
    const { slot, visible } = this.metrics();
    if (Math.abs(loc.deg) > visible + slot / 2) return -1;
    const idx = Math.round(this.offset + loc.deg / slot);
    return ((idx % n) + n) % n;
  },

  hitOuter(loc) {
    const m = this.cats.length;
    if (!m || loc.r < R.out0 || loc.r > R.out1) return -1;
    const step = 360 / m;
    return Math.floor((((loc.deg + step / 2) % 360) + 360) % 360 / step) % m;
  },

  bind() {
    const svg = $('#dial');

    svg.addEventListener('wheel', (e) => {
      if (!this.n) return;
      e.preventDefault();
      this.rotate(e.deltaY > 0 ? 1 : -1);
    }, { passive: false });

    svg.addEventListener('mousedown', (e) => {
      if (e.button !== 0) return;
      const loc = this.locate(e);
      if (loc.r >= R.in0 && loc.r <= R.in1 && this.n) {
        this.drag = { start: loc.deg, offset: this.offset, moved: 0, x: e.clientX, y: e.clientY };
        this.goal = null;
        cancelAnimationFrame(this.raf);
        this.raf = null;
        e.preventDefault();
      } else if (loc.r >= R.out0 && loc.r <= R.out1) {
        const i = this.hitOuter(loc);
        if (i >= 0) this.setCategory(this.cats[i].key);
      } else if (loc.r < R.in0) {
        $('#hubGo').click();
      }
    });

    window.addEventListener('mousemove', (e) => {
      const d = this.drag;
      if (!d) return;
      const loc = this.locate(e);
      const delta = normDeg(loc.deg - d.start);
      d.moved = Math.max(d.moved, Math.hypot(e.clientX - d.x, e.clientY - d.y));
      this.offset = d.offset - delta / SLOT;
      this.renderInner();
    });

    window.addEventListener('mouseup', (e) => {
      const d = this.drag;
      if (!d) return;
      this.drag = null;
      if (d.moved < 5) {
        // 没拖动：当成点击，直接转到这一格
        const i = this.hitInner(this.locate(e));
        this.offset = Math.round(this.offset);
        if (i >= 0) this.focusAt(i);
        else { this.renderInner(); this.onFocus(); }
        return;
      }
      this.animateTo(Math.round(this.offset));
    });
  },
};

/* ================= 转换 ================= */

function outDirForSubmit(usePaths) {
  const s = state.settings || {};
  if (s.out_mode === 'custom' && s.out_dir) return s.out_dir;
  if (usePaths) return '';                       // 写在源文件旁边
  return (state.cfg && state.cfg.default_out_dir) || '';
}

function renderOutPath() {
  const s = state.settings || {};
  const el = $('#outPath');
  let text;
  if (s.out_mode === 'custom' && s.out_dir) text = s.out_dir;
  else if (state.desktop && state.items.every((i) => i.path)) text = '源文件旁边';
  else text = (state.cfg && state.cfg.default_out_dir) || '默认输出目录';
  el.textContent = text;
  el.title = text;
}

async function startConvert() {
  if (!state.items.length || !state.target) return;
  const opts = collectOptions();
  const usePaths = state.desktop && state.items.every((i) => i.path);
  $('#hubGo').disabled = true;
  try {
    let job;
    if (usePaths) {
      job = await api('/api/desktop/convert', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          paths: state.items.map((i) => i.path),
          target: state.target,
          options: opts,
          out_dir: outDirForSubmit(true),
        }),
      });
    } else {
      const fd = new FormData();
      for (const it of state.items) {
        if (!it.file) throw new Error(`「${it.name}」是按路径加入的，网页模式下无法重新读取`);
        fd.append('files', it.file, it.name);
      }
      fd.append('target', state.target);
      fd.append('options', JSON.stringify(opts));
      fd.append('out_dir', outDirForSubmit(false));
      job = await api('/api/convert', { method: 'POST', body: fd });
    }
    state.job = job;
    $('#jobEmpty').classList.add('hidden');
    $('#jobActions').classList.add('hidden');
    $('#cancelBtn').classList.remove('hidden');
    $('#jobTitle').textContent = '正在转换…';
    renderJob(job);
    pollJob(job.id);
  } catch (e) {
    toast(e.message, true);
    updateHub();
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
  }, 320);
}

const STATUS_TEXT = { pending: '排队中', running: '转换中', done: '完成', error: '失败', cancelled: '已取消' };

function renderJob(job) {
  $('#jobBar').style.width = `${Math.round(job.progress * 100)}%`;
  $('#jobList').innerHTML = job.files.map((f) => {
    const pct = Math.round(f.progress * 100);
    const acts = f.status === 'done'
      ? (state.desktop
          ? `<button class="btn ghost small" data-act="open" data-path="${f.path}">打开</button>
             <button class="btn ghost small" data-act="save" data-id="${f.id}">另存为</button>
             <button class="btn ghost small" data-act="reveal" data-path="${f.path}">所在文件夹</button>`
          : `<a class="btn ghost small" href="${f.download}" download>下载</a>`)
      : '';
    return `<li class="file-item ${f.status}">
      <span class="ext">${f.dst_format}</span>
      <span class="name" title="${f.src_name}">${f.src_name}</span>
      <span class="st">${STATUS_TEXT[f.status] || f.status}${
        f.size_out ? ` · ${fmtSize(f.size_out)}` : ''}</span>
      <span class="bar"><i style="width:${pct}%"></i></span>
      ${f.message ? `<span class="msg">${f.message}</span>` : ''}
      ${acts ? `<span class="acts">${acts}</span>` : ''}
    </li>`;
  }).join('');
  renderQueue();
}

function finishJob(job) {
  const ok = job.files.filter((f) => f.status === 'done').length;
  const bad = job.files.filter((f) => f.status === 'error').length;
  $('#jobTitle').textContent = bad ? `完成，${bad} 个失败` : `全部完成（${ok}）`;
  $('#cancelBtn').classList.add('hidden');
  $('#jobActions').classList.toggle('hidden', !ok);
  $('#zipBtn').classList.toggle('hidden', ok < 2);
  state.job = job;
  updateHub();
  toast(bad ? `完成 ${ok} 个，失败 ${bad} 个` : `转换完成：${ok} 个文件`);
  loadRecent();
}

async function cancelJob() {
  if (!state.job) return;
  try { await api(`/api/job/${state.job.id}/cancel`, { method: 'POST' }); }
  catch (e) { toast(e.message, true); }
}

function resetAll() {
  clearInterval(state.poll);
  state.job = null;
  $('#jobBar').style.width = '0%';
  $('#jobList').innerHTML = '';
  $('#jobTitle').textContent = '任务';
  $('#jobActions').classList.add('hidden');
  $('#cancelBtn').classList.add('hidden');
  $('#jobEmpty').classList.remove('hidden');
  clearItems();
}

/* ================= 队列 / 最近 ================= */

function renderQueue() {
  const box = $('#queueBox');
  const job = state.job;
  if (!job) {
    box.innerHTML = '<p class="empty">现在没有进行中的任务</p>';
    return;
  }
  const ok = job.files.filter((f) => f.status === 'done').length;
  box.innerHTML = `<div class="qcard">
    <div class="qhead">
      <b>${job.files.length} 个文件 → ${job.files[0] ? job.files[0].dst_format : ''}</b>
      <span class="sp">${job.finished} / ${job.total} · 成功 ${ok}</span>
    </div>
    <div class="job-bar"><i style="width:${Math.round(job.progress * 100)}%"></i></div>
    <p class="empty small">${job.out_dir ? `输出目录：${job.out_dir}` : '输出在源文件旁边'}</p>
  </div>`;
}

async function loadRecent() {
  try {
    const r = await api('/api/recent');
    $('#recentEmpty').classList.toggle('hidden', r.files.length > 0);
    $('#recentGrid').innerHTML = r.files.map((f) => `
      <div class="rcard">
        <div class="thumb">${f.preview ? `<img src="${f.preview}" alt="">`
          : `<span class="ph">${f.dst_format}</span>`}</div>
        <div class="rn" title="${f.output_name}">${f.output_name}</div>
        <div class="rm"><span>${f.src_format} → ${f.dst_format}</span><span>${fmtSize(f.size_out)}</span></div>
        <div class="acts">${state.desktop
          ? `<button class="btn ghost small" data-act="open" data-path="${f.path}">打开</button>
             <button class="btn ghost small" data-act="reveal" data-path="${f.path}">文件夹</button>`
          : `<a class="btn ghost small" href="${f.download}" download>下载</a>`}</div>
      </div>`).join('');
  } catch (e) { /* 忽略 */ }
}

/* ================= 格式 / 引擎 / 设置 ================= */

function renderFormats() {
  if (!state.info) return;
  $('#formatStats').textContent =
    `${state.info.formats} 种格式 · ${state.info.edges.toLocaleString()} 条转换路线`;
  $('#formatMatrix').innerHTML = state.info.categories.map((c) => `
    <div class="fcat">
      <h4>${c.label}<span class="cnt">${c.formats.length}</span></h4>
      <div class="fmt-tags">${c.formats.map((f) => `<span>${f}</span>`).join('')}</div>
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
  $('#engineList').innerHTML = state.info.engines.map((e) => `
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

function renderSettings() {
  const box = $('#settingsBox');
  if (!box) return;
  const s = state.settings || {};
  const dark = isDark();
  if (!state.desktop) {
    box.innerHTML = `<div class="about">
      当前是<b>网页模式</b>：文件通过本机回环地址上传后转换，结果写到默认输出目录。<br>
      桌面版（<code>dialfile.py</code> / <code>DialFile.exe</code>）可以直接按路径转换，
      结果落在源文件旁边，并带托盘和全局热键。
    </div>`;
    return;
  }
  box.innerHTML = `
    <div class="set-row">
      <div><div class="k">输出位置</div><div class="d">默认写在源文件旁边</div></div>
      <select id="setOutMode">
        <option value="source"${s.out_mode !== 'custom' ? ' selected' : ''}>源文件旁边</option>
        <option value="custom"${s.out_mode === 'custom' ? ' selected' : ''}>指定文件夹</option>
      </select>
      <button class="btn ghost small" id="setOutPick">更改…</button>
    </div>
    <div class="set-row">
      <div><div class="k">输出文件夹</div><div class="d">选“指定文件夹”时生效</div></div>
      <div class="v" id="setOutDir" title="${s.out_dir || ''}">${s.out_dir || '（未选择）'}</div>
      <span></span>
    </div>
    <div class="set-row">
      <div><div class="k">深色主题</div><div class="d">转盘和面板的配色</div></div>
      <span></span>
      <button class="switch${dark ? ' on' : ''}" id="setTheme" role="switch" aria-checked="${dark}"></button>
    </div>
    <div class="set-row">
      <div><div class="k">窗口置顶</div><div class="d">始终显示在最前面</div></div>
      <span></span>
      <button class="switch${s.on_top ? ' on' : ''}" id="setTop" role="switch" aria-checked="${!!s.on_top}"></button>
    </div>
    <div class="set-row">
      <div><div class="k">关闭到托盘</div><div class="d">点关闭按钮时缩到托盘而不是退出</div></div>
      <span></span>
      <button class="switch${s.close_to_tray ? ' on' : ''}" id="setTray" role="switch" aria-checked="${!!s.close_to_tray}"></button>
    </div>
    <div class="set-row">
      <div><div class="k">全局热键</div><div class="d">随时唤出/隐藏窗口</div></div>
      <input type="text" id="setHotkey" value="${s.hotkey || ''}" spellcheck="false">
      <button class="btn ghost small" id="setHotkeyApply">应用</button>
    </div>
    <div class="about">
      格式转盘 ${state.cfg.version || ''} · 本地离线运行，文件不出本机<br>
      支持 ${state.info ? state.info.formats : '—'} 种格式、
      ${state.info ? state.info.edges.toLocaleString() : '—'} 条转换路线
      ${state.cfg.hotkey ? `· 热键 ${state.cfg.hotkey}` : ''}
    </div>`;
}

async function saveSettings(patch) {
  state.settings = Object.assign({}, state.settings, patch);
  const saved = await call('save_settings', state.settings);
  if (saved) state.settings = saved;
  renderOutPath();
  renderSettings();
}

/* ================= 关于 / 更新 / 赞助 ================= */

function esc(v) {
  return String(v == null ? '' : v).replace(/[&<>"']/g, (c) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

/** 打开外部链接：桌面版交给外壳用系统浏览器打开，网页版直接开新标签。 */
function openExternal(url) {
  const u = String(url || '').trim();
  if (!u) { toast('还没有配置这个地址'); return; }
  if (state.desktop) { call('open_url', u); return; }
  window.open(u, '_blank', 'noopener');
}

function autoUpdateOn() {
  if (state.settings && state.settings.auto_update_check === false) return false;
  const u = (state.about && state.about.update) || {};
  return u.auto_check !== false;
}

async function loadAbout() {
  try {
    state.about = await api('/api/about');
  } catch (e) {
    state.about = {};
  }
  $('#aboutVer').textContent = state.about.version ? `v${state.about.version}` : '';
  renderAbout();
}

function markUpdateDot() {
  const tab = document.querySelector('.tab[data-view="about"]');
  if (!tab) return;
  const has = !!(state.update && state.update.has_update);
  let dot = tab.querySelector('.dot');
  if (has && !dot) {
    dot = document.createElement('span');
    dot.className = 'dot';
    tab.appendChild(dot);
  } else if (!has && dot) {
    dot.remove();
  }
}

async function checkUpdate(manual) {
  if (state.checking) return;
  state.checking = true;
  if (manual) renderAbout();
  try {
    const r = await api('/api/update-check');
    state.update = r;
    if (manual) {
      if (r.has_update) toast(`发现新版本 ${r.latest}`);
      else if (r.ok === false || r.configured === false) toast(r.message || '检查失败', r.ok === false);
      else toast('已经是最新版本');
    }
  } catch (e) {
    state.update = { ok: false, message: '检查失败：' + e.message };
    if (manual) toast(state.update.message, true);
  } finally {
    state.checking = false;
    markUpdateDot();
    renderAbout();
  }
}

function updateStatus() {
  const u = state.update;
  if (state.checking) return { cls: '', text: '正在检查…' };
  if (!u) return { cls: '', text: '还没有检查过' };
  if (u.configured === false) return { cls: '', text: u.message || '尚未配置更新源' };
  if (u.ok === false) return { cls: 'err', text: u.message || '检查失败' };
  if (u.has_update) {
    return { cls: 'new', text: `发现新版本 ${u.latest}${u.published_at ? '（发布于 ' + u.published_at + '）' : ''}` };
  }
  return { cls: 'ok', text: `已是最新版本（${u.latest}）` };
}

function renderAbout() {
  const box = $('#aboutBox');
  if (!box) return;
  const a = state.about || {};
  const sp = a.sponsor || {};
  const gh = a.github || {};
  const site = a.website || {};
  const mode = state.themeMode || 'dark';
  const st = updateStatus();
  const autoOn = autoUpdateOn();
  const u = state.update;

  const stats = state.info ? `
      <span>${state.info.formats} 种格式</span>
      <span>${state.info.edges.toLocaleString()} 条转换路线</span>
      <span>${state.info.categories.length} 个大类</span>` : '';

  box.innerHTML = `
    <div class="card">
      <h3>简介</h3>
      <div class="about-hero">
        <div class="logo-big">
          <svg viewBox="0 0 32 32" width="24" height="24" aria-hidden="true">
            <circle cx="16" cy="16" r="12.5" fill="none" stroke="currentColor"
                    stroke-width="4" stroke-dasharray="52 26" stroke-linecap="round"/>
            <circle cx="16" cy="16" r="4" fill="currentColor"/>
          </svg>
        </div>
        <div>
          <div class="t1">${esc(a.name || '格式转盘')}${a.version ? ' ' + esc(a.version) : ''}</div>
          <div class="t2">${esc(a.tagline || '')}</div>
        </div>
      </div>
      ${(a.intro || []).map((t) => `<p>${esc(t)}</p>`).join('')}
      <div class="about-stats">${stats}<span>本机离线运行</span></div>
      ${site.url ? `
      <div class="about-row">
        <div>
          <div class="k">${esc(site.label || '官方网站')}</div>
          <div class="d">${esc(site.url)}</div>
        </div>
        <div class="acts">
          <button class="btn ghost small" id="siteBtn">打开官网</button>
        </div>
      </div>` : ''}
    </div>

    <div class="card">
      <h3>主题</h3>
      <div class="about-row">
        <div>
          <div class="k">界面主题</div>
          <div class="d">点一下就换，立刻生效；选“跟随系统”会跟着系统的深浅色走</div>
        </div>
        <div class="acts">
          <div class="seg" id="themeSeg" role="group" aria-label="界面主题">
            <button data-theme-mode="light" class="${mode === 'light' ? 'on' : ''}">浅色</button>
            <button data-theme-mode="dark" class="${mode === 'dark' ? 'on' : ''}">深色</button>
            <button data-theme-mode="auto" class="${mode === 'auto' ? 'on' : ''}">跟随系统</button>
          </div>
        </div>
      </div>
    </div>

    <div class="card">
      <h3>更新</h3>
      <div class="about-row">
        <div>
          <div class="k">当前版本 ${esc(a.version || '—')}</div>
          <div class="update-line ${st.cls}" id="updateLine">${esc(st.text)}</div>
        </div>
        <div class="acts">
          <button class="btn ghost small" id="checkUpdateBtn"${state.checking ? ' disabled' : ''}>
            ${state.checking ? '检查中…' : '立即检查'}</button>
          ${u && u.has_update && u.url ? '<button class="btn small primary" id="dlUpdateBtn">下载新版本</button>' : ''}
        </div>
      </div>
      ${u && u.has_update && u.notes ? `<div class="update-notes">${esc(u.notes)}</div>` : ''}
      <div class="about-row">
        <div>
          <div class="k">自动检查更新</div>
          <div class="d">每次启动时顺便看一眼有没有新版本</div>
        </div>
        <div class="acts">
          <button class="switch${autoOn ? ' on' : ''}" id="setAutoUpdate" role="switch"
                  aria-checked="${autoOn}"></button>
        </div>
      </div>
    </div>

    <div class="card">
      <h3>声明</h3>
      <ol>${(a.disclaimer || []).map((t) => `<li>${esc(t)}</li>`).join('')}</ol>
    </div>

    <div class="about-foot">
      <button class="btn sponsor" id="sponsorBtn">
        <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path fill="currentColor"
          d="M12 21s-7.5-4.6-9.6-9.2C.9 8.3 2.6 5 6 5c2 0 3.4 1 4 2.2h4C14.6 6 16 5 18 5c3.4 0 5.1 3.3 3.6 6.8C19.5 16.4 12 21 12 21z"/></svg>
        赞助
      </button>
      <button class="btn github" id="githubBtn">
        <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path fill="currentColor"
          d="M12 2a10 10 0 0 0-3.2 19.5c.5.1.7-.2.7-.5v-1.8c-2.8.6-3.4-1.2-3.4-1.2-.5-1.2-1.1-1.5-1.1-1.5-.9-.6.1-.6.1-.6 1 .1 1.5 1 1.5 1 .9 1.5 2.3 1.1 2.9.8.1-.7.4-1.1.6-1.4-2.2-.3-4.6-1.1-4.6-5 0-1.1.4-2 1-2.7-.1-.3-.4-1.3.1-2.7 0 0 .8-.3 2.7 1a9.4 9.4 0 0 1 5 0c1.9-1.3 2.7-1 2.7-1 .5 1.4.2 2.4.1 2.7.6.7 1 1.6 1 2.7 0 3.9-2.4 4.7-4.6 5 .4.3.7.9.7 1.9v2.8c0 .3.2.6.7.5A10 10 0 0 0 12 2z"/></svg>
        ${esc(gh.label || 'GitHub')}
      </button>
    </div>`;
}

function openSponsor() {
  const sp = (state.about && state.about.sponsor) || {};
  if (!sp.image) { toast('还没有配置收款码'); return; }
  $('#sponsorTitle').textContent = sp.title || '赞助';
  $('#sponsorMsg').textContent = sp.message || '';
  $('#sponsorNote').textContent = sp.note || '';
  const img = $('#sponsorImg');
  img.onerror = () => { $('#sponsorNote').textContent = '收款码图片没有找到（' + sp.image + '）'; };
  img.src = `/dial/static/${encodeURIComponent(sp.image)}`;
  $('#sponsorModal').classList.remove('hidden');
}

function closeSponsor() {
  $('#sponsorModal').classList.add('hidden');
}

/* ================= 事件绑定 ================= */

function showView(name) {
  $$('.tab').forEach((t) => t.classList.toggle('active', t.dataset.view === name));
  $$('.view').forEach((v) => v.classList.toggle('active', v.id === `view-${name}`));
  if (name === 'queue') { loadRecent(); renderQueue(); }
  if (name === 'formats') renderFormats();
  if (name === 'engines') renderEngines();
  if (name === 'settings') renderSettings();
  if (name === 'about') renderAbout();
}

function hasFiles(e) {
  return e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files');
}

async function pickFiles() {
  if (state.desktop) {
    const res = await call('pick_files');
    if (res && res.length) addItems(res);
    return;
  }
  $('#fileInput').click();
}

function bind() {
  $$('.tab').forEach((t) => t.addEventListener('click', () => showView(t.dataset.view)));

  $('#themeBtn').addEventListener('click', () => {
    setThemeMode(isDark() ? 'light' : 'dark');
  });

  // 主题选了"跟随系统"时，系统切换深浅色要跟着变
  const mq = window.matchMedia('(prefers-color-scheme: dark)');
  if (mq.addEventListener) {
    mq.addEventListener('change', () => {
      if (state.themeMode === 'auto') applyTheme(resolveTheme('auto'));
    });
  }

  // 窗口控制
  $('#winMin').addEventListener('click', () => call('win_minimize'));
  $('#winMax').addEventListener('click', () => call('win_toggle_max'));
  $('#winClose').addEventListener('click', () => call('win_close'));
  $('#brandDrag').addEventListener('dblclick', () => call('win_toggle_max'));

  // 拖标题栏移动窗口：无边框窗口没有系统标题栏，前端跟鼠标、后端挪窗口。
  let wdrag = null;
  const wdragMove = (ev) => {
    if (!wdrag) return;
    wdrag.pending = [ev.screenX - wdrag.x, ev.screenY - wdrag.y];
    if (wdrag.raf) return;
    wdrag.raf = requestAnimationFrame(() => {
      if (!wdrag) return;
      wdrag.raf = 0;
      if (!wdrag.pending) return;
      call('win_drag_move', wdrag.pending[0], wdrag.pending[1], window.devicePixelRatio || 1);
    });
  };
  const wdragEnd = () => {
    window.removeEventListener('mousemove', wdragMove, true);
    window.removeEventListener('mouseup', wdragEnd, true);
    if (!wdrag) return;
    if (wdrag.pending) {
      call('win_drag_move', wdrag.pending[0], wdrag.pending[1], window.devicePixelRatio || 1);
    }
    call('win_drag_end');
    wdrag = null;
  };
  $('#titlebar').addEventListener('mousedown', (e) => {
    if (e.button !== 0 || !state.desktop) return;
    if (e.target.closest('button, .tabs, .win-controls')) return;
    e.preventDefault();
    const started = call('win_drag_start');
    if (!started) return;              // 最大化状态下不拖
    wdrag = { x: e.screenX, y: e.screenY, pending: null, raf: 0 };
    window.addEventListener('mousemove', wdragMove, true);
    window.addEventListener('mouseup', wdragEnd, true);
  });
  // 双击标题栏空白处也能最大化 / 还原
  $('#titlebar').addEventListener('dblclick', (e) => {
    if (e.target.closest('button, .tabs, .win-controls')) return;
    call('win_toggle_max');
  });

  // 文件
  $('#addBtn').addEventListener('click', pickFiles);
  $('#clearBtn').addEventListener('click', resetAll);
  $('#fileInput').addEventListener('change', (e) => {
    addItems(Array.from(e.target.files).map((f) => ({ name: f.name, size: f.size, file: f })));
    e.target.value = '';
  });
  $('#fileList').addEventListener('click', (e) => {
    const b = e.target.closest('.rm');
    if (b) removeItem(Number(b.dataset.i));
  });
  $('#hubGo').addEventListener('click', startConvert);

  // 拖放
  let depth = 0;
  window.addEventListener('dragenter', (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    depth++;
    $('#dropveil').classList.remove('hidden');
  });
  window.addEventListener('dragover', (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = 'copy';
  });
  window.addEventListener('dragleave', () => {
    depth = Math.max(0, depth - 1);
    if (!depth) $('#dropveil').classList.add('hidden');
  });
  window.addEventListener('drop', (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    depth = 0;
    $('#dropveil').classList.add('hidden');
    const files = Array.from(e.dataTransfer.files || []);
    addItems(files.map((f) => ({ name: f.name, size: f.size, file: f, path: f.path || '' })));
  });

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

  // 输出目录
  $('#outPickBtn').addEventListener('click', async () => {
    if (!state.desktop) { toast('网页模式下输出到默认目录'); return; }
    const dir = await call('pick_folder');
    if (dir) { await saveSettings({ out_mode: 'custom', out_dir: dir }); toast('已设置输出文件夹'); }
  });

  // 任务动作
  $('#cancelBtn').addEventListener('click', cancelJob);
  $('#againBtn').addEventListener('click', resetAll);
  $('#openOutBtn').addEventListener('click', () => {
    const j = state.job;
    if (!j) return;
    const done = j.files.find((f) => f.status === 'done');
    if (done && done.path) call('reveal', done.path);
  });
  $('#zipBtn').addEventListener('click', async () => {
    if (!state.job) return;
    if (state.desktop) {
      const p = await call('save_zip', state.job.id);
      if (p) toast(`已保存到 ${p}`);
    } else {
      window.location.href = `/api/download-zip/${state.job.id}`;
    }
  });

  document.addEventListener('click', async (e) => {
    const b = e.target.closest('[data-act]');
    if (!b) return;
    const act = b.dataset.act;
    if (act === 'open') call('open_path', b.dataset.path);
    else if (act === 'reveal') call('reveal', b.dataset.path);
    else if (act === 'save') {
      const p = await call('save_copy', b.dataset.id);
      if (p) toast(`已保存到 ${p}`);
    }
  });

  $('#refreshRecentBtn').addEventListener('click', loadRecent);
  $('#rescanBtn').addEventListener('click', async () => {
    try {
      const r = await api('/api/engines?refresh=true');
      state.info.engines = r.engines;
      renderEngines();
      toast('引擎状态已刷新');
    } catch (e) { toast(e.message, true); }
  });

  // 设置面板（事件委托，面板是重渲染的）
  $('#settingsBox').addEventListener('click', async (e) => {
    const id = e.target.id;
    if (id === 'setTheme') {
      setThemeMode(isDark() ? 'light' : 'dark');
    } else if (id === 'setTop') {
      await saveSettings({ on_top: !state.settings.on_top });
      call('set_on_top', !!state.settings.on_top);
    } else if (id === 'setTray') {
      await saveSettings({ close_to_tray: !state.settings.close_to_tray });
    } else if (id === 'setOutPick') {
      const dir = await call('pick_folder');
      if (dir) await saveSettings({ out_mode: 'custom', out_dir: dir });
    } else if (id === 'setHotkeyApply') {
      const v = $('#setHotkey').value.trim();
      const ok = await call('set_hotkey', v);
      await saveSettings({ hotkey: v });
      toast(ok ? `热键已设为 ${v}` : '这个热键被系统占用了', !ok);
    }
  });
  $('#settingsBox').addEventListener('change', async (e) => {
    if (e.target.id === 'setOutMode') await saveSettings({ out_mode: e.target.value });
  });

  // 关于页（面板是重渲染的，用事件委托）
  $('#aboutBox').addEventListener('click', async (e) => {
    const btn = e.target.closest('button');
    if (!btn) return;
    const mode = btn.dataset.themeMode;
    if (mode) { setThemeMode(mode); return; }
    if (btn.id === 'checkUpdateBtn') { await checkUpdate(true); return; }
    if (btn.id === 'dlUpdateBtn') { openExternal(state.update && state.update.url); return; }
    if (btn.id === 'setAutoUpdate') {
      await saveSettings({ auto_update_check: !autoUpdateOn() });
      renderAbout();
      return;
    }
    if (btn.id === 'sponsorBtn') { openSponsor(); return; }
    if (btn.id === 'githubBtn') { openExternal((state.about || {}).github && state.about.github.url); return; }
    if (btn.id === 'siteBtn') { openExternal((state.about || {}).website && state.about.website.url); return; }
  });

  // 赞助弹窗
  $('#sponsorClose').addEventListener('click', closeSponsor);
  $('#sponsorModal').addEventListener('click', (e) => {
    if (e.target === e.currentTarget) closeSponsor();
  });

  // 键盘
  window.addEventListener('keydown', (e) => {
    const t = e.target;
    if (e.key === 'Escape' && !$('#sponsorModal').classList.contains('hidden')) {
      closeSponsor();
      e.preventDefault();
      return;
    }
    if (!$('#sponsorModal').classList.contains('hidden')) return;
    if (t && t.matches && t.matches('input, select, textarea')) return;
    if (e.key === 'ArrowRight') { dial.rotate(1); e.preventDefault(); }
    else if (e.key === 'ArrowLeft') { dial.rotate(-1); e.preventDefault(); }
    else if (e.key === 'ArrowDown') { dial.stepCategory(1); e.preventDefault(); }
    else if (e.key === 'ArrowUp') { dial.stepCategory(-1); e.preventDefault(); }
    else if (e.key === 'Enter') { startConvert(); e.preventDefault(); }
    else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'o') { pickFiles(); e.preventDefault(); }
  });

  dial.bind();
}

/* ================= 启动 ================= */

/** 桌面外壳把文件交过来（单实例接力 / "打开方式"）。 */
window.dialOpenFiles = (paths) => {
  addItems((paths || []).map((p) => ({ name: baseName(p), size: 0, path: p })));
};

/** 给自检脚本看的一小份状态快照。 */
window.dialDebug = () => ({
  desktop: state.desktop,
  items: state.items.length,
  target: state.target,
  cats: dial.cats.map((c) => c.key),
  inner: dial.items.length,
  focused: dial.focused(),
  job: state.job ? { status: state.job.status, progress: state.job.progress } : null,
});

async function init() {
  state.themeMode = localStorage.getItem('dialfile-theme') || 'auto';
  document.documentElement.dataset.theme = resolveTheme(state.themeMode);

  const bridge = await bridgeReady();
  state.bridge = bridge;
  state.desktop = !!bridge;
  if (bridge) {
    document.body.classList.add('desktop');
    try {
      state.cfg = (await bridge.get_config()) || {};
      state.token = state.cfg.token || '';
      state.settings = state.cfg.settings || {};
      if (state.settings.theme) {
        state.themeMode = state.settings.theme;
        document.documentElement.dataset.theme = resolveTheme(state.themeMode);
      }
      $('#appVer').textContent = state.cfg.version || '';
    } catch (e) { toast('桌面外壳通信失败：' + e.message, true); }
  }

  bind();
  renderOutPath();
  renderTarget();
  renderQueue();
  renderSettings();
  await loadAbout();

  try {
    state.info = await api('/api/info');
    state.catMap = {};
    for (const c of state.info.categories) for (const f of c.formats) state.catMap[f] = c.key;
    renderFormats();
    renderEngines();
    updateHub();
    renderAbout();
  } catch (e) {
    toast('后端未就绪：' + e.message, true);
  }

  // 启动时顺手看看有没有新版本（可在关于页关掉）
  if (autoUpdateOn()) checkUpdate(false);

  const initial = (state.cfg && state.cfg.initial_files) || [];
  if (initial.length) {
    addItems(initial.map((p) => ({ name: baseName(p), size: 0, path: p })));
  }
}

init();
