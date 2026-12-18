(() => {
'use strict';
const $ = s => document.querySelector(s);
const pages = {
  general: ['亮度与背光', '调整 G610 单色白光背光的亮度、对比度、待机底光以及 G 标和媒体键联动。'],
  touch: ['指尖热区', '按下任意键时白光从指尖绽放，连续敲击叠加局部亮度。'],
  mouse: ['鼠标联动', '点击鼠标左/右键时，从键盘侧边扫入柔和白光波纹。'],
  music: ['音乐律动', '跟随系统播放的声音，支持从键盘中心向外扩散或三频分区跳动。']
};
const sliders = {
  brightness: ['整体亮度', '控制整把键盘的白光输出上限'],
  contrast: ['光晕对比度', '调高后亮心更锐利、边缘衰减更有层次'],
  idle_brightness: ['待机底光', '0% 无声无按键时全灭；调高可保留微弱白光底亮'],
  extra_brightness: ['G 标与媒体键亮度', '控制左上角 G 标与右上角 5 颗媒体键的相对亮度'],
  touch_speed: ['晕开速度', '速度越快，热区消退也越快'],
  touch_range: ['热区范围', '100% 约为五个键距，连击会越点越亮向外铺开'],
  touch_brightness: ['指尖亮度', '单独调整打字时的亮度权重'],
  mouse_range: ['鼠标热区范围', '控制鼠标点击时扫过键盘的光晕宽度'],
  mouse_speed: ['消退速度', '控制鼠标光波晕开和消退的快慢'],
  mouse_brightness: ['鼠标亮度', '单独调整鼠标点击产生的亮度'],
  music_speed: ['扩散速度', '控制中心光波或三频响应的速度'],
  music_range: ['最大范围', '0% 可单独关闭音乐灯效'],
  music_sensitivity: ['音乐灵敏度', '调高后，轻声和弱拍也能带动背光'],
  music_brightness: ['音乐亮度', '单独调整音乐层的亮度']
};

const lampMap = JSON.parse($('#lamps').textContent);
const keyLamps = lampMap.filter(l => l.zone === 'key');
const centerX = (Math.min(...keyLamps.map(l => l.x_mm)) + Math.max(...keyLamps.map(l => l.x_mm))) / 2;
const centerY = (Math.min(...keyLamps.map(l => l.y_mm)) + Math.max(...keyLamps.map(l => l.y_mm))) / 2;
const minX = Math.min(...keyLamps.map(l => l.x_mm));
const maxX = Math.max(...keyLamps.map(l => l.x_mm));
const minY = Math.min(...keyLamps.map(l => l.y_mm));
const maxY = Math.max(...keyLamps.map(l => l.y_mm));
const fullSpan = Math.max(...keyLamps.map(l => Math.hypot(l.x_mm - centerX, l.y_mm - centerY)));

let current = 'general', values, defaults, limits, api;
let pending = {}, saving = false, retryTimer, pulses = [], beatTime = -10000, frameId = 0, exampleUsage = 10;
let revision = 0, applyingProfile = false, showSwatch = true;
const nodes = [];

const clamp = v => Math.min(1, Math.max(0, v));
const icon = n => '<i aria-hidden="true">&#x' + n + ';</i>';

function message(text, error = false) {
  $('#saved').textContent = text;
  $('#saved').classList.toggle('error', error);
}

async function writeChanges() {
  if (saving || !Object.keys(pending).length) return;
  saving = true;
  const changes = pending;
  pending = {};
  try {
    await api.save(changes);
    saving = false;
    if (Object.keys(pending).length) return writeChanges();
    message('已自动保存');
  } catch (e) {
    pending = Object.assign({}, changes, pending);
    saving = false;
    message('保存失败 · 正在重试', true);
    clearTimeout(retryTimer);
    retryTimer = setTimeout(writeChanges, 700);
  }
}

function update(changes) {
  revision++;
  showSwatch = true;
  Object.assign(values, changes);
  Object.assign(pending, changes);
  message('正在保存…');
  writeChanges();
  syncControls();
  draw();
}

async function waitForSave() {
  const deadline = Date.now() + 2000;
  while (saving || Object.keys(pending).length) {
    if (Date.now() >= deadline) return false;
    await new Promise(r => setTimeout(r, 25));
  }
  return true;
}

function heading(glyph, color, title, desc) {
  return '<div class="cardhead"><span class="tile ' + color + '">' + icon(glyph) + '</span><div><h2>' + title + '</h2><p>' + desc + '</p></div></div>';
}

function range(key) {
  const [label, desc] = sliders[key], [min, max] = limits[key];
  return '<div class="row" id="row_' + key + '"><div><strong><label for="' + key + '">' + label + '</label></strong><p>' + desc + '</p></div><div class="range"><input type="range" id="' + key + '" data-range="' + key + '" min="' + min + '" max="' + max + '" step="1"><output for="' + key + '"></output></div></div>';
}

function optionRow(key, label, options, desc = '') {
  const buttons = Object.entries(options).map(([v, text]) =>
    '<button type="button" data-option="' + key + '" data-value="' + v + '">' + text + '</button>').join('');
  return '<div class="row"><div><strong>' + label + '</strong>' + (desc ? '<p>' + desc + '</p>' : '') + '</div><div class="seg" role="group" aria-label="' + label + '">' + buttons + '</div></div>';
}

function generalControls() {
  const light = heading('E706', 'silver', '白光背光调节', '针对 G610 单色白光调校亮度曲线与待机底光。') +
    range('brightness') + range('contrast') + range('idle_brightness');
  const extras = heading('E7F4', 'blue', 'G 标与媒体键', '左上角 G 标和右上角 5 颗媒体键可单独设置联动方式。') +
    optionRow('extra_leds', '联动方式', { follow: '跟随灯效', steady: '保持常亮', off: '熄灭' }) +
    range('extra_brightness') +
    '<div class="row"><div><strong>我的方案</strong><p>保存当前参数，随时一键切换</p></div><div class="profilebox"><input id="profileName" maxlength="48" placeholder="新方案名称"><button class="quiet" id="storeProfile">保存</button><select aria-label="已保存的方案" id="profileList"></select><div class="profile-actions"><button class="quiet" id="loadProfile">应用</button><button class="quiet" id="delProfile">删除</button></div></div></div>';
  return [light, extras];
}

function mouseControls() {
  const trigger = heading('E962', 'blue', '点击触发', '设置响应哪颗鼠标键以及光晕扫入的位置与形状。') +
    '<div class="row"><strong id="mouseLabel">鼠标点击联动</strong><button id="mouseClicks" class="quiet" role="switch" aria-labelledby="mouseLabel"></button></div>' +
    optionRow('mouse_buttons', '触发按键', { both: '左右键', left: '仅左键', right: '仅右键' }) +
    optionRow('mouse_shape', '形状', { linear: '矩形渐变', spot: '圆形热区' }) +
    optionRow('mouse_side', '起亮位置', { right: '键盘右侧', left: '键盘左侧' });
  const feel = heading('E706', 'violet', '鼠标手感与亮度', '调好后可切到「效果试播」点击「模拟点击」查看。') +
    range('mouse_range') + range('mouse_speed') + range('mouse_brightness');
  return [trigger, feel];
}

function render() {
  showSwatch = true;
  $('#pageTitle').textContent = pages[current][0];
  $('#intro').textContent = pages[current][1];
  document.querySelectorAll('.nav').forEach(b => {
    const active = b.dataset.page === current;
    b.classList.toggle('active', active);
    if (active) b.setAttribute('aria-current', 'page');
    else b.removeAttribute('aria-current');
  });

  let cards;
  if (current === 'general') cards = generalControls();
  else if (current === 'mouse') cards = mouseControls();
  else if (current === 'touch') {
    cards = [heading('E815', 'violet', '指尖热区', '按哪颗键就从哪颗绽放白光，调出适合自己的余光手感。') +
      range('touch_speed') + range('touch_range') + range('touch_brightness')];
  } else {
    cards = [heading('E8D6', 'green', '音乐律动', '读取 Windows 默认输出声音，可与打字和鼠标效果叠加。') +
      '<div class="choices"><button class="choice" data-mode="radial"><span><b>中心扩散</b><small>轻声聚在中心，鼓点向外推开光环</small></span><span class="check">' + icon('E930') + '</span></button>' +
      '<button class="choice" data-mode="spectrum"><span><b>三频分区</b><small>左低音 · 中人声 · 右高频柱状跳动</small></span><span class="check">' + icon('E930') + '</span></button></div>' +
      range('music_speed') + range('music_range') + range('music_sensitivity') + range('music_brightness')];
  }

  $('#controls').innerHTML = cards.map(c => '<section class="card">' + c + '</section>').join('');
  $('#sample').textContent = current === 'mouse' ? '模拟点击' : '模拟节拍';
  document.querySelectorAll('[data-range]').forEach(el => el.oninput = () => update({ [el.id]: Number(el.value) }));
  document.querySelectorAll('[data-mode]').forEach(b => b.onclick = () => update({ music_mode: b.dataset.mode }));
  document.querySelectorAll('[data-option]').forEach(b => b.onclick = () => update({ [b.dataset.option]: b.dataset.value }));
  if (current === 'mouse') {
    $('#mouseClicks').onclick = () => update({ mouse_clicks: !values.mouse_clicks });
  }
  if (current === 'general') bindProfiles();
  syncControls();
  draw();
}

async function bindProfiles() {
  const list = $('#profileList'), load = $('#loadProfile'), del = $('#delProfile'), store = $('#storeProfile'), nameField = $('#profileName');
  async function refresh(name) {
    const names = await api.profile('list', '');
    if (!list.isConnected) return;
    list.replaceChildren(...names.map(n => new Option(n, n)));
    if (!names.length) list.add(new Option('尚无方案', ''));
    if (name) list.value = name;
    load.disabled = !names.length;
    del.disabled = !names.length;
  }
  store.onclick = async () => {
    const name = nameField.value.trim();
    if (!name) { message('请输入方案名称', true); return; }
    store.disabled = true;
    try {
      if (!await waitForSave()) { message('请等待当前设置保存', true); return; }
      await api.profile('save', name);
      await refresh(name);
      if (nameField.value.trim() === name) nameField.value = '';
      message('方案已保存');
    } catch (e) { message('保存失败，请检查名称是否重复', true); }
    finally { store.disabled = false; }
  };
  load.onclick = async () => {
    if (saving || Object.keys(pending).length) { message('请等待当前设置保存'); return; }
    applyingProfile = true; revision++; $('#controls').inert = true;
    try {
      values = await api.profile('apply', list.value);
      syncControls(); draw(); message('已应用方案');
    } catch (e) { message('无法读取方案', true); }
    finally { applyingProfile = false; revision++; $('#controls').inert = false; }
  };
  del.onclick = async () => {
    if (!list.value) return;
    try {
      await api.profile('delete', list.value);
      await refresh();
      message('已删除方案');
    } catch (e) { message('删除方案失败', true); }
  };
  try { await refresh(); } catch (e) { if (list.isConnected) message('无法读取方案列表', true); }
}

function syncControls() {
  window.syncStudio?.();
  window.studioTitle?.();
  const mouseSwitch = $('#mouseClicks');
  if (mouseSwitch) {
    mouseSwitch.setAttribute('aria-checked', String(values.mouse_clicks));
    mouseSwitch.textContent = values.mouse_clicks ? '已开启' : '已关闭';
  }
  document.querySelectorAll('[data-option]').forEach(b =>
    b.setAttribute('aria-pressed', String(values[b.dataset.option]) === b.dataset.value));
  const extraRow = $('#row_extra_brightness');
  if (extraRow) extraRow.hidden = values.extra_leds === 'off';
  document.querySelectorAll('[data-mode]').forEach(b => {
    const on = values.music_mode === b.dataset.mode;
    b.classList.toggle('selected', on);
    b.setAttribute('aria-pressed', on);
  });
  document.querySelectorAll('[data-range]').forEach(el => {
    const v = values[el.id];
    el.value = v;
    el.style.setProperty('--pct', 100 * (v - el.min) / (el.max - el.min) + '%');
    el.nextElementSibling.textContent = el.id.endsWith('_speed') ? (v / 100).toFixed(2) + '×' : v + '%';
    el.setAttribute('aria-valuetext', el.nextElementSibling.textContent);
  });
}

function lampLabel(lamp) {
  if (lamp.zone === 'logo') return 'G';
  if (lamp.zone === 'media') {
    return ({ 181: '⏭', 182: '⏮', 183: '■', 205: '▶', 226: '🔇' })[lamp.code] || '•';
  }
  const u = lamp.usage;
  if (u >= 4 && u <= 29) return String.fromCharCode(61 + u);
  if (u >= 30 && u <= 39) return (u - 29) % 10 + '';
  if (u >= 58 && u <= 69) return 'F' + (u - 57);
  if (u >= 89 && u <= 97) return '' + (u - 88);
  const names = {
    40: 'Enter', 41: 'Esc', 42: 'Back', 43: 'Tab', 44: 'Space', 45: '−', 46: '=', 47: '[', 48: ']', 49: '\\',
    51: ';', 52: "'", 53: '`', 54: ',', 55: '.', 56: '/', 57: 'Caps', 70: 'Prt', 71: 'Scr', 72: 'Pau',
    73: 'Ins', 74: 'Home', 75: 'PgUp', 76: 'Del', 77: 'End', 78: 'PgDn', 79: '→', 80: '←', 81: '↓', 82: '↑',
    83: 'Num', 84: '/', 85: '×', 86: '−', 87: '+', 88: 'Ent', 98: '0', 99: '.', 101: 'Menu',
    224: 'Ctrl', 225: 'Shift', 226: 'Alt', 227: 'Win', 228: 'Ctrl', 229: 'Shift', 230: 'Alt', 231: 'Win'
  };
  return names[u] || '';
}

function buildBoard() {
  // Exact Logitech G610 US ANSI keycap widths (including 5.75u Space, 1.5u Ctrl, 1.25u Alt, 1u Win/Menu)
  const widths = {
    40: 2.25, 42: 2.0, 43: 1.5, 44: 5.75, 49: 1.5, 57: 1.75, 98: 2.0,
    224: 1.5, 225: 2.25, 226: 1.25, 227: 1.0, 228: 1.5, 229: 2.75, 230: 1.25, 231: 1.0, 101: 1.0
  };
  const deckW = 446, deckH = 138, yOff = 22;
  lampMap.forEach(lamp => {
    const b = document.createElement('button');
    const isKey = lamp.zone === 'key';
    const isMedia = lamp.zone === 'media';
    const isLogo = lamp.zone === 'logo';
    b.className = 'key' + (isMedia ? ' media' : isLogo ? ' logo' : '');
    b.textContent = lampLabel(lamp);
    b.title = isKey ? ('试按 ' + b.textContent) : (isLogo ? 'G 标' : '媒体键');
    b.setAttribute('aria-label', b.title);
    b.style.left = (lamp.x_mm / deckW * 100) + '%';
    b.style.top = ((lamp.y_mm - yOff) / deckH * 100) + '%';
    if (isLogo) {
      b.style.width = (16.5 / deckW * 100) + '%';
      b.style.height = (14.5 / deckH * 100) + '%';
    } else if (isMedia) {
      b.style.width = (14.8 / deckW * 100) + '%';
      b.style.height = (10.5 / deckH * 100) + '%';
    } else {
      const tall = lamp.usage === 87 || lamp.usage === 88;
      const w = (widths[lamp.usage] || 1) * 19.05 - 2.6;
      const h = tall ? 29.8 : 13.8;
      b.style.width = (w / deckW * 100) + '%';
      b.style.height = (h / deckH * 100) + '%';
    }
    b.onclick = () => tap(lamp);
    $('#keys').appendChild(b);
    nodes.push({ lamp, b });
  });
}

function paintKey(b, v) {
  const t = clamp(v / 255);
  const bgR = Math.round(33 + (244 - 33) * t);
  const bgG = Math.round(37 + (248 - 37) * t);
  const bgB = Math.round(46 + (255 - 46) * t);
  const bdR = Math.round(58 + (255 - 58) * t);
  const bdG = Math.round(64 + (255 - 64) * t);
  const bdB = Math.round(77 + (255 - 77) * t);
  b.style.background = `rgb(${bgR},${bgG},${bgB})`;
  b.style.borderColor = `rgb(${bdR},${bdG},${bdB})`;
  b.style.color = v > 135 ? '#141923' : (v > 45 ? '#eef4ff' : '#96a0b2');
  b.style.boxShadow = v > 70
    ? `0 0 ${Math.round(3 + 8 * t)}px rgba(232,243,255,${(0.18 + 0.45 * t).toFixed(2)}), inset 0 0 0 1px rgba(255,255,255,${(0.25 * t).toFixed(2)})`
    : 'inset 0 -2px 0 #0f121880, 0 1px 2px #0008';
}

function paintLevels(encoded) {
  const raw = encoded ? atob(encoded) : '';
  if (raw && raw.length !== lampMap.length) return;
  nodes.forEach(({ lamp, b }) => paintKey(b, raw ? raw.charCodeAt(lamp.id) : 0));
}

function tap(lamp) {
  if (live) return;
  if (current === 'mouse') { mousePreview(true); return; }
  showSwatch = false;
  if (lamp.zone === 'key') exampleUsage = lamp.usage;
  pulses.push({ x: lamp.x_mm, y: lamp.y_mm, t: performance.now() });
  pulses = pulses.slice(-12);
  animate();
}

function animate() {
  if (!frameId) frameId = requestAnimationFrame(() => { frameId = 0; draw(); });
}

function draw() {
  if (!values || live) return;
  if (current === 'mouse') { mousePreview(false); return; }
  const now = performance.now();
  const speed = values.touch_speed / 100;
  const beatAge = (now - beatTime) / 1000 * values.music_speed / 100;
  pulses = pulses.filter(p => (now - p.t) * speed < 950);
  const beat = beatAge >= 0 && beatAge < 1.1;
  const dynamic = beat || pulses.length > 0;
  const anchor = nodes.find(n => n.lamp.usage === exampleUsage)?.lamp || keyLamps[6];
  const edgeLum = Math.max(0.06, Math.min(0.42, 0.19 * (100 / values.contrast) ** 0.85));
  const power = Math.max(1.3, Math.min(3.4, 2.2 * (values.contrast / 100) ** 0.7));
  const pal = x => edgeLum + (1 - edgeLum) * (clamp(x) ** power);
  const idle = values.idle_brightness ? (values.idle_brightness / 100) ** 1.35 : 0;
  const sampleRadius = fullSpan * values.music_range / 100 * (0.27 + 0.68 * values.music_sensitivity / 100);

  nodes.forEach(({ lamp, b }) => {
    const isExtra = lamp.zone !== 'key';
    if (isExtra && values.extra_leds === 'off') { paintKey(b, 0); return; }
    if (isExtra && values.extra_leds === 'steady') {
      paintKey(b, Math.round(255 * (values.brightness / 100) * (values.extra_brightness / 100)));
      return;
    }
    const d = Math.hypot(lamp.x_mm - centerX, lamp.y_mm - centerY);
    let heat = 0, music = 0, edgeMix = 1;
    if (beat && sampleRadius > 0 && d < sampleRadius + 10) {
      music = clamp(1 - Math.abs(d - 235 * beatAge) / 28) * (1 - beatAge / 1.1);
      edgeMix = clamp(d / Math.max(12, sampleRadius));
    }
    if (showSwatch && !dynamic && current === 'music' && sampleRadius > 0) {
      music = 0.68 * clamp(1 - d / (sampleRadius + 2));
      edgeMix = clamp(d / Math.max(12, sampleRadius));
    }
    if (values.music_mode === 'spectrum' && sampleRadius > 0 && (beat || (current === 'music' && showSwatch))) {
      const pos = clamp((lamp.x_mm - minX) / (maxX - minX)) * 2;
      const j = Math.min(1, Math.floor(pos));
      const samples = beat ? [0.95, 0.58, 0.32].map((v, i) => v * clamp(1 - Math.abs(beatAge - i * 0.12) * 1.7)) : [0.76, 0.48, 0.25];
      const amp = (samples[j] + (samples[j + 1] - samples[j]) * (pos - j)) * (0.4 + 0.6 * values.music_sensitivity / 100);
      const height = clamp((maxY - lamp.y_mm) / (maxY - minY));
      music = amp * clamp((amp * values.music_range / 100 - height) * 6 + 0.45);
      edgeMix = 1 - amp;
    }
    const spots = dynamic ? pulses : (current === 'music' || !showSwatch ? [] : [{ x: anchor.x_mm, y: anchor.y_mm, t: now - 150 / speed }]);
    spots.forEach((p, idx) => {
      const age = (now - p.t) / 1000 * speed;
      const radius = (46 + 57 * (1 - Math.exp(-age / 0.105))) * (values.touch_range / 100) * (1 + 0.12 * Math.min(4, idx));
      const u = clamp(Math.hypot(lamp.x_mm - p.x, lamp.y_mm - p.y) / radius);
      heat += (1 - u) ** 2 * (1 + 2 * u) * (1 - age / 0.95) ** 1.2;
    });
    heat = clamp(heat);
    const hotLum = pal(heat);
    const opacity = heat * (values.touch_brightness / 100);
    const musicScaled = clamp(music) * (values.music_brightness / 100);
    const musicLum = pal(1 - edgeMix);
    const signal = musicLum * musicScaled * (1 - opacity) + hotLum * opacity;
    const level = idle + (1 - idle) * clamp(signal);
    const scale = (values.brightness / 100) * (isExtra ? values.extra_brightness / 100 : 1);
    paintKey(b, Math.round(255 * scale * level));
  });
  if (dynamic) animate();
}

let mouseDemoTimer, mouseDemoId = 0;
function mousePreview(play) {
  clearTimeout(mouseDemoTimer);
  const id = ++mouseDemoId;
  const active = () => id === mouseDemoId && !live && current === 'mouse';
  mouseDemoTimer = setTimeout(async () => {
    if (!active()) return;
    try {
      const frames = await api.preview_mouse({ ...values });
      if (!active()) return;
      if (!play) { paintLevels(frames[Math.floor(frames.length * 0.18)]); return; }
      const start = performance.now();
      function step() {
        if (!active()) return;
        const idx = Math.min(frames.length - 1, Math.floor((performance.now() - start) * 30 / 1000));
        paintLevels(frames[idx]);
        if (idx < frames.length - 1) mouseDemoTimer = setTimeout(step, 1000 / 30);
      }
      step();
    } catch (e) { if (active()) message('无法试播鼠标灯效', true); }
  }, play ? 0 : 100);
}

let live = true, lastSeq = '', lastState = '', lastLevels = '';
function switchMode(on) {
  mouseDemoId++; clearTimeout(mouseDemoTimer);
  live = on; lastSeq = ''; lastState = ''; lastLevels = ''; pulses = []; beatTime = -10000;
  $('#live').setAttribute('aria-pressed', on);
  $('#demo').setAttribute('aria-pressed', !on);
  $('#sample').hidden = on;
  nodes.forEach(({ b }) => b.disabled = on);
  if (on) {
    paintLevels('');
    $('#frameStatus').textContent = '等待 G610 确认灯光帧';
  } else {
    showSwatch = true;
    $('#frameStatus').textContent = current === 'mouse' ? '点击「模拟点击」试播鼠标白光波纹' : '点击键帽或模拟节拍，离线试播单色白光效果';
    draw();
  }
}

async function readFrames() {
  if (live && !document.hidden) {
    try {
      const f = await api.frame(lastSeq);
      if (live) {
        if (f.state !== lastState) {
          $('#frameStatus').textContent = ({
            live: '正在同步 G610 110 颗白光灯位',
            disconnected: '等待 Logitech G610 USB 连接',
            offline: '暂无实时灯光帧'
          })[f.state] || '等待连接';
          if (f.state !== 'live') { paintLevels(''); lastLevels = ''; }
          lastState = f.state;
        }
        if (f.levels && f.levels !== lastLevels) { paintLevels(f.levels); lastLevels = f.levels; }
        lastSeq = f.seq;
      }
    } catch (e) {
      if (live) {
        lastSeq = ''; lastState = ''; lastLevels = ''; paintLevels('');
        $('#frameStatus').textContent = '同步中断，正在重连';
      }
    }
  }
  setTimeout(readFrames, live && !document.hidden ? 25 : 180);
}

function bindWindow() {
  async function act(action) {
    if (action === 'close' && !await waitForSave()) {
      message('请等设置保存后再关闭', true);
      return;
    }
    await api.window_action(action);
  }
  document.querySelectorAll('[data-win]').forEach(b => b.onclick = () => act(b.dataset.win));
  $('#dragbar').ondblclick = () => act('maximize');
  for (const side of ['left', 'right', 'top', 'bottom', 'bottom-left', 'bottom-right', 'top-left', 'top-right']) {
    const e = document.createElement('div');
    e.className = 'edge-grip ' + side + (side.includes('-') ? ' corner' : '');
    e.onpointerdown = () => act(side);
    document.body.append(e);
  }
}

function setRunning(on) {
  $('#service').classList.toggle('online', on);
  $('#service').disabled = on;
  $('#serviceText').textContent = on ? '灯控运行中' : '灯控已停止 · 点击启动';
  $('#stopBtn').hidden = !on;
  window.studioService?.();
}

function bindStartup() {
  const toggle = $('#startupToggle'), settingsBtn = $('#startupSettings');
  const labels = { on: '已开启', off: '已关闭', blocked: 'Windows 已禁用', repair: '启动项需要修复', unavailable: '打包后可用', error: '读取失败' };
  let status = 'off', rev = 0, writing = false, reading = false;
  function display(value) {
    status = value;
    toggle.setAttribute('aria-checked', String(value === 'on'));
    toggle.disabled = writing || ['unavailable', 'blocked', 'error'].includes(value);
    $('#startupText').textContent = labels[value] || value;
    settingsBtn.hidden = value !== 'blocked';
  }
  async function refresh() {
    if (writing || reading || document.hidden) return;
    const ver = rev; reading = true;
    try {
      const cur = await api.startup();
      if (ver === rev) display(cur);
    } catch (e) { if (ver === rev) display('error'); }
    finally { reading = false; }
  }
  toggle.onclick = async () => {
    const enable = status !== 'on';
    writing = true; rev++; toggle.disabled = true;
    try {
      const cur = await api.set_startup(enable);
      writing = false; display(cur);
      if (cur === 'blocked') message('请在 Windows 启动设置中启用 G610 灯效');
    } catch (e) {
      writing = false; message('更改自启动失败', true);
      display('error'); await refresh();
    }
  };
  settingsBtn.onclick = () => api.open_startup_settings().catch(() => message('请打开 Windows 设置 → 应用 → 启动', true));
  window.addEventListener('focus', refresh);
  document.addEventListener('visibilitychange', refresh);
  setInterval(refresh, 8000);
  refresh();
}

async function init() {
  api = window.studioApi || window.pywebview.api;
  try {
    const state = await api.state();
    ({ values, defaults, limits } = state);
    setRunning(state.running);
    buildBoard();
    render();
    switchMode(true);
    bindWindow();
    bindStartup();
    readFrames();
    message('已读取设置');
    window.mountStudio?.({get:()=>values, update, waitForSave, message, switchMode, busy:()=>applyingProfile});

    document.querySelectorAll('.nav').forEach(b => b.onclick = () => {
      if (current === b.dataset.page) return;
      current = b.dataset.page;
      render();
      if (!live) switchMode(false);
      $('main').scrollTop = 0;
    });
    $('#live').onclick = () => switchMode(true);
    $('#demo').onclick = () => switchMode(false);
    $('#sample').onclick = () => {
      if (current === 'mouse') { mousePreview(true); return; }
      showSwatch = false; beatTime = performance.now(); animate();
    };
    $('#service').onclick = async () => {
      try {
        await api.start_renderer();
        setTimeout(async () => setRunning(await api.running()), 800);
      } catch (e) { message('未能启动灯控程序', true); }
    };
    $('#stopBtn').onclick = async () => {
      try {
        await api.stop_renderer();
        setTimeout(async () => setRunning(await api.running()), 600);
        message('已停止灯控并交还 G HUB');
      } catch (e) { message('未能停止灯控程序', true); }
    };
    $('#reset').onclick = () => $('#confirm').showModal();
    $('#cancel').onclick = () => $('#confirm').close();
    $('#applyReset').onclick = () => { update({ ...defaults }); $('#confirm').close(); };

    let refreshing = false;
    setInterval(async () => {
      if (refreshing) return;
      refreshing = true;
      const before = revision, busy = applyingProfile || saving || Object.keys(pending).length;
      try {
        const st = await api.state();
        setRunning(st.running);
        if (busy || before !== revision || applyingProfile || saving || Object.keys(pending).length) return;
        if (document.querySelector('input:active')) return;
        if (JSON.stringify(values) !== JSON.stringify(st.values)) {
          values = st.values; syncControls(); draw();
        }
      } catch (e) { message('面板连接已中断', true); }
      finally { refreshing = false; }
    }, 3000);
  } catch (e) { message('无法载入设置，请重新打开面板', true); }
}

window.addEventListener('pywebviewready', init, { once: true });
})();
