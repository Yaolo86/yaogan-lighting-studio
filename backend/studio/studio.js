'use strict';
window.studioApi = new Proxy({}, {
  get: (_, method) => (...args) => window.pywebview.api.invoke(studio.key, method, args)
});

window.mountStudio = ({get, update, waitForSave, message, switchMode, busy}) => {
  const $ = s => document.querySelector(s);
  const bridge = window.pywebview.api;
  document.querySelector('.brand small').title='Yaogan Lighting Studio 2.0.0';
  const mono = studio.key === 'g610';
  const [model, feature] = studio.models[studio.key];
  document.title = '耀感灯控 · ' + model;
  $('.brand small').textContent = 'LIGHTING STUDIO';
  $('.appmark').innerHTML = '<svg viewBox="0 0 40 40"><path d="M8 19v4m6-12v18m6-23v28m6-21v14m6-10v5" stroke="white" stroke-width="3.4" stroke-linecap="round"/></svg>';
  $('.device').remove();
  $('.brand').insertAdjacentHTML('afterend', `
    <div class="picker"><select id="model" aria-label="选择键盘"></select>
    <div><span id="signal">检测设备中</span><button id="rescan" title="重新检测设备" aria-label="重新检测设备"><i>&#xE72C;</i></button></div></div>`);
  mountUniversal(bridge);
  const picker = $('#model');
  for(const [key,[name]] of Object.entries(studio.models))
    picker.add(new Option(name, key, false, key === studio.key));
  picker.onchange = async () => {
    const key = picker.value;
    picker.value = studio.key;
    picker.disabled = true;
    try {
      if (busy() || !await waitForSave()) return message('请等待设置保存后再切换', true);
      document.querySelector('.shell').inert=true;
      switchMode(false);
      await bridge.select(key);
    } catch { $('.shell').inert=false; message('切换失败，请重试', true); }
    finally { picker.disabled = false; }
  };
  $('.preview h2').textContent = model;
  $('.preview h2').insertAdjacentHTML('beforeend', '<small>'+feature+'</small>');
  const main = $('.nav[data-page="general"]');
  main.lastChild.textContent = '灯效总览';
  const title = () => {
    const home = main.classList.contains('active');
    $('#quick').hidden = !home;
    if(home) {
      $('#pageTitle').textContent = '灯效总览';
      $('#intro').textContent = '选择场景，或单独调整每层灯光。试播时更改设置也会自动保存。';
    }
  };
  const scenes = [
    ['专注', '仅按键响应', 'M4 9V4h5m6 0h5v5M4 15v5h5m6 0h5v-5M9 12h6', 62,85,false,0,4],
    ['游戏', '键鼠联动', 'M8 6h8q4 0 5 10t-6 0H9q-7 10-6 0T8 6M6 11h5m-2.5-2.5v5M15 12h.1M18 10h.1',100,100,true,0,8],
    ['律动', '三频分区', 'M3 10v4m4-8v12m5-15v18m5-14v10m4-7v4',90,35,false,100,0],
    ['夜间', '柔和低亮', 'M20 15A9 9 0 0 1 9 3a9 9 0 1 0 11 12Z',20,52,false,0,2]
  ];
  const layers = [['touch','指尖热区'],['mouse','鼠标联动'],['music','音乐律动']];
  $('.preview').insertAdjacentHTML('afterend', `<section id="quick">
    <div class="quickhead"><h2>快捷场景</h2><button id="undo" disabled>撤销场景</button></div>
    <div class="scenes">${scenes.map(([name,desc,path],i)=>`<button data-scene="${i}"><svg viewBox="0 0 24 24"><path d="${path}"/></svg><span>${name}<small>${desc}</small></span></button>`).join('')}</div>
    <div class="layers">${layers.map(([id,name])=>`<button role="switch" data-layer="${id}">${name}<b></b></button>`).join('')}</div>
  </section>`);
  window.studioTitle = title;
  title();
  const remembered = {};
  let previous;
  function preset([,,,brightness,touch_brightness,mouse_clicks,music_brightness,idle]) {
    const changes = {brightness,touch_brightness,mouse_clicks,music_brightness};
    if(mono) Object.assign(changes,{idle_brightness:idle,extra_leds:'follow'});
    else changes.ambient_brightness = brightness > 30 ? 65 : 15;
    if(mouse_clicks) changes.mouse_brightness = 95;
    if(music_brightness) Object.assign(changes,{music_range:95,music_sensitivity:85,music_mode:'spectrum'});
    return changes;
  }
  const presets = scenes.map(preset);
  const matches = patch => Object.entries(patch).every(([k,v])=>get()[k]===v);
  window.syncStudio = () => {
    document.querySelectorAll('[data-scene]').forEach((b,i)=>b.setAttribute('aria-pressed',matches(presets[i])));
    for(const [id] of layers) {
      const v = get();
      const on = v[id+'_brightness']>0 && (id!=='mouse'||v.mouse_clicks) && (id!=='music'||v.music_range>0);
      $('[data-layer='+id+']').setAttribute('aria-checked', on);
    }
    $('#undo').disabled = !previous || !matches(previous.patch);
  };
  document.querySelectorAll('[data-scene]').forEach((b,i)=>b.onclick=()=>{
    const patch=presets[i];
    if(matches(patch)) return;
    previous={patch, old:Object.fromEntries(Object.keys(patch).map(k=>[k,get()[k]]))};
    update(patch);
  });
  $('#undo').onclick=()=>{const old=previous.old; previous=null; update(old)};
  for(const [id] of layers) {
    const b=$('[data-layer='+id+']');
    b.onclick=()=>{
      const key=id+'_brightness', v=get(), enable=b.getAttribute('aria-checked')!=='true';
      if(v[key]) remembered[id]=v[key];
      const patch={[key]:enable?(remembered[id]||90):0};
      if(id==='mouse') {
        patch.mouse_clicks=enable;
        if(!enable) delete patch[key];
      }
      if(id==='music' && enable && !v.music_range) patch.music_range=90;
      update(patch);
    };
  }
  window.syncStudio();
  if (!$('#stopBtn')) {
    $('#service').insertAdjacentHTML('afterend','<button id="stopBtn" class="quiet">停止灯效</button>');
  }
  $('#service').after($('#stopBtn'));
  let found=false, scanning=false;
  function service() {
    const running=$('#service').classList.contains('online');
    $('#stopBtn').hidden=!running;
    $('#service').disabled=running||!found;
    if(!running&&!found) $('#serviceText').textContent='灯控未启动';
    if(!running&&found) $('#serviceText').textContent='启动灯控';
  }
  window.studioService = service;
  $('#stopBtn').onclick=async()=>{
    try {
      await window.studioApi.stop_renderer();
      message('已请求停止灯控');
    } catch {message('未能停止灯控', true)}
  };
  async function scan(first=false) {
    if(scanning) return;
    scanning=true;
    $('#rescan').disabled=true;
    try {
      const devices=await bridge.devices();
      if(first && !Object.values(devices).some(Boolean)) $('#universalOpen').click();
      found=devices[studio.key]===true;
      $('#signal').textContent=found?(mono?'已连接':'接收器已连接'):devices[studio.key]===null?'检测失败':'未连接';
      $('#signal').classList.toggle('found',found);
      for(const opt of picker.options) opt.textContent=studio.models[opt.value][0]+(opt.selected?'':devices[opt.value]?' · 在线':' · 离线');
      if(first && (!found || !$('#service').classList.contains('online'))) switchMode(false);
      service();
    } catch { $('#signal').textContent='检测失败'; }
    finally { scanning=false; $('#rescan').disabled=false; }
  }
  $('#rescan').onclick=()=>scan();
  scan(true);
  setInterval(scan,5000);
};

function mountUniversal(bridge) {
  const $ = id => document.getElementById(id);
  document.querySelector('.picker').insertAdjacentHTML('afterend', `
    <button id="universalOpen"><i>&#xE710;</i> 通用设备 <span id="uDot"></span></button>`);
  document.body.insertAdjacentHTML('beforeend', `
    <dialog id="hub" aria-labelledby="hubTitle">
      <header><div><h2 id="hubTitle">通用设备</h2><p>Windows 动态照明 · OpenRGB · QMK / VIA</p></div>
        <button class="quiet" id="uClose">关闭</button></header>
      <div class="uFlex"><select id="uDevice" aria-label="目标键盘"></select><button class="quiet" id="uScan">重新检测</button></div>
      <p id="uHint"></p>
      <section id="uEditor" hidden>
        <div class="uFlex"><label for="uMode">灯效</label><select id="uMode"></select>
          <label for="uColor">颜色</label><input type="color" id="uColor"></div>
        <label class="uFlex">亮度<input id="uLight" type="range" min="0" max="100"><output id="uLevel"></output></label>
        <label class="uFlex" id="uRate"><span id="uRateName">速度</span><input id="uSpeed" type="range" min="0" max="100"><output id="uSpeedLabel"></output></label>
        <div id="uSwatch" aria-label="颜色预览"></div>
        <p id="uExplain"></p>
      </section>
      <div class="uFlex"><span role="status" id="uStatus"></span>
        <button class="quiet" id="uStop" hidden>停止</button><button class="primary" id="uStart" disabled>应用并启动</button></div>
      <p role="alert" id="uError"></p>
      <details id="uHelp"><summary>连接帮助与 AI 接口</summary>
        <p>Windows 11　打开「设置 → 个性化 → 动态照明」，检查应用优先级。</p>
        <p>OpenRGB　请在 SDK Server 页面启动本机服务，端口 6742。仅支持可逐灯控制的键盘。</p>
        <p>QMK　仅为已知启用 VIA 12/13 标准 RGB Matrix 或 RGBLight 的键盘选择此项。请先打开键盘灯光，关闭其他 VIA 客户端。候选设备不代表兼容。</p>
        <p>同一把键盘只选一种方式。通用通道一次控制一把，关闭窗口后继续运行。</p>
        <p>AI 可执行 YaoganCtl.exe devices 查看设备，执行 schema 查看参数。详见包内 AI-API.md。</p>
      </details>
    </dialog>`);
  const labels={solid:'常亮',breath:'呼吸',wave:'流光',music:'音乐律动',reactive:'键鼠联动'};
  const brands={windows:'Windows',openrgb:'OpenRGB',via:'VIA'};
  let rows=[], current={}, busy=false, serial=0, dirty=false, last='';
  const target=()=>$('uDevice').value;
  const row=()=>rows.find(r=>r.id===target());
  const active=()=>['starting','live','stopping'].includes(current.state);
  const settings=()=>({mode:$('uMode').value,brightness:+$('uLight').value,color:$('uColor').value,
                        ...(target().startsWith('via:')?{}:{speed:+$('uSpeed').value})});
  function preview() {
    const v=settings();
    for (const id of ['uLight','uSpeed']) $(id).style.setProperty('--pct', $(id).value+'%');
    $('uLevel').textContent=v.brightness+'%';
    $('uSpeedLabel').textContent=v.speed+'%';
    $('uRate').hidden=v.mode==='solid';
    $('uRateName').textContent=v.mode==='music'?'灵敏度':'速度';
    $('uSwatch').style.background=v.color;
    $('uSwatch').style.opacity=v.brightness/100;
    $('uExplain').textContent=target().startsWith('via:')?'仅限标准 VIA 固件。启动会验证灯光通道，临时切换为常亮。':
      ({reactive:'响应系统键盘和鼠标点击，整板亮起后消退。',music:'跟随 Windows 默认播放设备的音量变化。',wave:'Windows 按灯位横坐标流动，OpenRGB 按灯珠顺序流动。'}[v.mode]||'下方操作只影响当前选定的通用设备。');
  }
  function display() {
    const running=active(), same=current.id===target();
    const who=rows.find(r=>r.id===current.id)?.name || current.id?.split(':')[0] || '';
    $('uDot').textContent=running?'●':'';
    $('uStop').hidden=!running;
    $('uStop').disabled=busy||current.state==='stopping';
    $('uStart').disabled=busy||$('uEditor').hidden||!row()?.available||(running&&(!same||current.state!=='live'));
    $('uStart').textContent=running&&same?'应用更改':'应用并启动';
    $('uStatus').textContent=running ? who+' · '+({starting:'启动中',live:'运行中',stopping:'释放中'})[current.state] :
      current.state==='error' ? who+' · '+current.error : '通用灯控已停止';
  }
  function populate(v) {
    $('uMode').value=v.mode;
    $('uLight').value=v.brightness;
    $('uSpeed').value=v.speed;
    $('uColor').value=v.color;
    last=JSON.stringify(v);
    dirty=false;
    preview();
  }
  async function select() {
    const r=row(), ticket=++serial;
    $('uEditor').hidden=true;
    $('uHint').textContent=r?.note||'';
    $('uError').textContent='';
    display();
    if(!r?.available) return;
    $('uStart').disabled=true;
    const result=await bridge.universal('get',r.id,null);
    if(ticket!==serial) return;
    $('uMode').replaceChildren(...r.modes.map(m=>new Option(labels[m],m)));
    populate(result.values);
    $('uEditor').hidden=false;
    display();
  }
  async function refresh() {
    const result=await bridge.universal('status','',null);
    if(busy) return;
    current=result;
    display();
    if($('hub').open && !dirty && current.state==='live' && current.id===target() &&
       current.applied && JSON.stringify(current.applied)!==last) populate(current.applied);
  }
  async function perform(action) {
    if(busy) return;
    busy=true;
    $('uError').textContent='';
    $('uScan').disabled=$('uDevice').disabled=true;
    display();
    try {
      if(action==='scan') {
        $('uHint').textContent='正在查找键盘…';
        const prior=target(), result=await bridge.universal_scan();
        current=await bridge.universal('status','',null);
        rows=result.devices;
        const menu=$('uDevice');
        menu.replaceChildren(...rows.map(r=>new Option(brands[r.id.split(':')[0]]+' · '+r.name+(r.count?'  /  '+r.count+' 灯':''),r.id)));
        if(!rows.length) menu.add(new Option('未发现通用键盘',''));
        const best=rows.find(r=>r.id===current.id&&active())||rows.find(r=>r.id===prior)||rows.find(r=>r.available);
        if(best) menu.value=best.id;
        await select();
        if(!rows.some(r=>r.available)) $('uHelp').open=true;
        const notes=Object.keys(result.errors).map(k=>k==='openrgb'?'未连接 OpenRGB 本机服务':brands[k]+' 检测失败');
        if(notes.length) $('uHint').textContent=[$('uHint').textContent,...notes].filter(Boolean).join(' · ');
      } else if(action==='select') await select();
      else {
        const stop=action==='stop';
        const result=await bridge.universal(action,stop?current.id:target(),stop?null:settings());
        current=result.status;
        if(!stop) populate(result.values);
      }
    } catch(e) { $('uError').textContent=e.message||String(e); }
    finally {
      busy=false;
      $('uScan').disabled=$('uDevice').disabled=false;
      display();
    }
  }
  $('universalOpen').onclick=()=>{ $('hub').showModal();perform('scan') };
  $('uClose').onclick=()=>$('hub').close();
  $('uScan').onclick=()=>perform('scan');
  $('uDevice').onchange=()=>perform('select');
  $('uStart').onclick=()=>perform('start');
  $('uStop').onclick=()=>perform('stop');
  $('uEditor').oninput=()=>{dirty=true;preview()};
  const tick=()=>refresh().catch(()=>{$('uStatus').textContent='无法读取通用灯控状态'});
  tick();
  setInterval(tick,1500);
}
