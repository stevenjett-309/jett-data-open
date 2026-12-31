(() => {
  'use strict';
  // Each embedded recorder creates a new document but shares the same Window.
  const currentDocument = document;
  const recorder = new URL(document.currentScript.src).searchParams.has('recorder');
  const desktop = location.protocol === 'http:' && ['127.0.0.1', 'localhost'].includes(location.hostname);
  const pending = new Set(desktop ? ['bridge', 'settings', 'document'] : ['document']);
  let failed = false, revealed = false, timeout, checking;
  const strings = {
    zh: ['正在加载…', '正在读取视频…', '加载失败，请重试。', '重新加载', '返回首页'],
    en: ['Loading…', 'Loading video…', 'Loading failed. Please retry.', 'Reload', 'Back to home'],
    ja: ['読み込み中…', '動画を読み込み中…', '読み込みに失敗しました。', '再読み込み', 'ホームに戻る']
  };
  function words() {
    let language = window.JETTSettings?.language;
    try { language ||= JSON.parse(localStorage.getItem('jett.settings.v1') || '{}').language; } catch (_) {}
    return window.JETT_LANGUAGE_CONFIG?.[language]?.loading || strings[language] || strings.zh;
  }
  const sports=['basketball','soccer','football','tennis','badminton','tabletennis','volleyball','baseball'];
  const emblemMarkup="<div class=\"jett-loading-emblem\"><span class=\"jett-loading-ring\" aria-hidden=\"true\"><svg class=\"jett-loading-flow\" viewBox=\"0 0 160 160\" aria-hidden=\"true\"><defs><linearGradient id=\"jettLoadTrail\" gradientUnits=\"userSpaceOnUse\" x1=\"4\" y1=\"107\" x2=\"80\" y2=\"0\"><stop stop-color=\"#111\" stop-opacity=\"0\"/><stop offset=\".35\" stop-color=\"#111\" stop-opacity=\".12\"/><stop offset=\"1\" stop-color=\"#111\" stop-opacity=\".72\"/></linearGradient></defs><path d=\"M4.8 107.4 A80 80 0 0 1 80 0\" fill=\"none\" stroke=\"url(#jettLoadTrail)\" stroke-width=\"2.8\" stroke-linecap=\"round\"/><path class=\"jett-flow-detail\" d=\"M7.2 97.9 A75 75 0 0 1 80 5\" fill=\"none\" stroke=\"url(#jettLoadTrail)\" stroke-width=\"1\" stroke-linecap=\"round\" stroke-dasharray=\"14 4\" opacity=\".55\"/></svg><span class=\"jett-loading-sport\"><svg viewBox=\"0 0 40 40\" aria-hidden=\"true\"><use href=\"/assets/brand/sport-icons.svg#basketball\"></use></svg></span></span><img src=\"/assets/brand/jett-symbol.svg\" alt=\"JETT logo\"></div>";
  let emblemSerial=0;
  function animateEmblem(emblem){
    if(!emblem||emblem.dataset.sport)return;
    const gradient=emblem.querySelector('linearGradient'),gradientId='jettLoadTrail'+(++emblemSerial);if(gradient){gradient.id=gradientId;for(const path of emblem.querySelectorAll('.jett-loading-flow path'))path.setAttribute('stroke','url(#'+gradientId+')');}
    let index=0;const use=emblem.querySelector('use'),ring=emblem.querySelector('.jett-loading-ring');
    function update(){emblem.dataset.sport=sports[index];use.setAttribute('href','/assets/brand/sport-icons.svg#'+sports[index]);}
    update();ring.addEventListener('animationiteration',event=>{if(event.target!==ring||emblem.hasAttribute('data-stopped')||emblem.closest('[hidden]')||document.hidden)return;index=(index+1)%sports.length;update();});
  }
  function screen() { return currentDocument.getElementById('jettLoadingScreen'); }
  function updateMessage() {
    const node = screen()?.querySelector('.jett-loading-message');
    if (node && !failed) node.textContent = words()[0];
  }
  function fail(detail) {
    if (revealed || failed || window.JETTLoading !== controller) return;
    failed = true; clearTimeout(timeout); clearTimeout(checking);
    const node = screen(); if (!node) return;
    node.setAttribute('aria-busy', 'false');
    node.querySelector('.jett-loading-emblem').dataset.stopped='true';
    node.querySelector('.jett-loading-message').textContent = words()[2];
    node.title = String(detail || '');
    const actions = currentDocument.createElement('div'); actions.className = 'jett-loading-actions';
    for (const [label, action] of [[words()[3], () => location.reload()], [words()[4], () => location.assign(location.pathname)]]) {
      const button = currentDocument.createElement('button'); button.type = 'button'; button.textContent = label; button.onclick = action; actions.append(button);
    }
    node.append(actions);
  }
  async function check() {
    if (failed || revealed || window.JETTLoading !== controller || pending.size) return;
    // Styles are added on DOMContentLoaded; window.load alone is insufficient
    // when their responses arrive after bootstrap. Wait for all actual sheets.
    const links = Array.from(currentDocument.querySelectorAll('link[rel="stylesheet"]'));
    if (links.some(link => !link.sheet)) { checking = setTimeout(check, 40); return; }
    if (recorder && !window.JETTRecordModel) { fail('Recorder scripts did not initialize'); return; }
    if (recorder && (!window.JETTPlayer || (!window.JETTRosters && !(document.body.classList.contains('personal-system') && window.JETTPersonal)) || !window.JETTRecording)) { fail('Recorder controls did not initialize'); return; }
    await currentDocument.fonts.ready;
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    if (failed || revealed || window.JETTLoading !== controller) return;
    revealed = true; clearTimeout(timeout); clearTimeout(checking);
    currentDocument.documentElement.removeAttribute('data-jett-loading');
    screen()?.setAttribute('aria-busy', 'false');
    if (screen()) screen().hidden = true;
    currentDocument.dispatchEvent(new Event('jett:loaded'));
  }
  function ready(part) { if (window.JETTLoading !== controller) return; pending.delete(part); updateMessage(); check(); }
  function attachVideo(video, viewport) {
    const layer = currentDocument.createElement('div');
    layer.className = 'jett-video-loading'; layer.hidden = true;
    layer.setAttribute('role', 'status'); layer.setAttribute('aria-live', 'polite');
    layer.innerHTML = emblemMarkup+'<p class="jett-loading-message"></p>';animateEmblem(layer.querySelector('.jett-loading-emblem'));
    viewport.append(layer);
    let watchdog;
    function hide() {
      clearTimeout(watchdog); layer.hidden = true; viewport.removeAttribute('aria-busy');
    }
    function error() {
      if (layer.hidden) return;
      layer.setAttribute('aria-busy', 'false'); viewport.removeAttribute('aria-busy');
      layer.querySelector('.jett-loading-emblem').dataset.stopped='true';
      layer.querySelector('p').textContent = words()[2];
      if (!layer.querySelector('button')) {
        const actions = currentDocument.createElement('div'); actions.className = 'jett-loading-actions';
        const button = currentDocument.createElement('button'); button.type = 'button'; button.textContent = words()[3];
        button.onclick = () => { video.load(); video.play().catch(() => {}); };
        actions.append(button); layer.append(actions);
      }
    }
    function show() {
      if (!video.currentSrc && !video.getAttribute('src')) return;
      clearTimeout(watchdog); layer.querySelector('.jett-loading-actions')?.remove();
      layer.querySelector('.jett-loading-emblem').removeAttribute('data-stopped');
      layer.querySelector('p').textContent = words()[1]; layer.hidden = false;
      layer.setAttribute('aria-busy', 'true'); viewport.setAttribute('aria-busy', 'true');
      watchdog = setTimeout(error, 30000);
    }
    video.addEventListener('loadstart', show);
    video.addEventListener('waiting', () => { if (!video.paused) show(); });
    for (const name of ['loadeddata', 'canplay', 'playing', 'seeked']) video.addEventListener(name, () => { if (video.readyState >= 2) hide(); });
    video.addEventListener('pause', () => { if (video.readyState >= 2) hide(); });
    video.addEventListener('error', () => { if (!layer.hidden) error(); });
    // Loading only watches media readiness: recording timers never gate playback.
    if ((video.currentSrc || video.getAttribute('src')) && video.readyState < 2) show();
    return { show, hide };
  }
  const controller = { ready, fail, attachVideo, get status() { return { pending: [...pending], failed, revealed, recorder }; } };
  window.JETTLoading = controller;
  currentDocument.addEventListener('keydown', event => {
    if (window.JETTLoading === controller && currentDocument.documentElement.hasAttribute('data-jett-loading')) {
      if (!failed) event.preventDefault();
      event.stopImmediatePropagation();
    }
  }, true);
  window.addEventListener('load', () => ready('document'), { once: true });
  window.addEventListener('error', event => {
    if (event.target?.tagName === 'LINK' || event.target?.tagName === 'SCRIPT') fail('Resource unavailable: ' + (event.target.src || event.target.href));
  }, true);
  currentDocument.addEventListener('jett:settings', updateMessage);
  currentDocument.addEventListener('DOMContentLoaded', () => {
    if (window.JETTLoading !== controller) return;
    animateEmblem(screen()?.querySelector('.jett-loading-emblem'));
    updateMessage(); timeout = setTimeout(() => fail('Initialization timed out'), 30000);
  }, { once: true });
})();
