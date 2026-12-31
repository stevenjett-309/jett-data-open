(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const t = text => window.JETTI18n?.translate(text) || text;
  const time = seconds => Math.floor(seconds / 60) + ':' + String(Math.floor(seconds % 60)).padStart(2, '0');

  // Only the invitation and SDP need the HTTPS relay when both peers can
  // connect directly. Both transports use the same ordered recording queue.
  async function directReceiver(token, api) {
    let pc, channel, session, packet;
    function close() {
      packet = null;
      if (pc && pc.signalingState !== 'closed') pc.close();
    }
    try {
      pc = new RTCPeerConnection({iceServers:[{urls:'stun:stun.cloudflare.com:3478'}]});
      channel = pc.createDataChannel('jett-camera', {ordered:true});
      channel.binaryType = 'arraybuffer';
      channel.onclose = close;
      channel.onerror = close;
      channel.onmessage = async event => {
        try {
          if (!session) throw Error();
          if (typeof event.data === 'string') {
            if (packet || event.data.length > 128) throw Error();
            const {seq,size,finish} = JSON.parse(event.data);
            if (Number.isSafeInteger(finish)) {
              await api('remote-finish', {session,next:finish});
              channel.send(JSON.stringify({finished:true}));
              return;
            }
            if (!Number.isSafeInteger(seq) || seq < 0 || !Number.isInteger(size) || size < 1 || size > 4194304) throw Error();
            packet = {seq, data:new Uint8Array(size), offset:0};
            return;
          }
          if (!packet || !(event.data instanceof ArrayBuffer) || !event.data.byteLength || event.data.byteLength > 16384) throw Error();
          packet.data.set(new Uint8Array(event.data), packet.offset);
          packet.offset += event.data.byteLength;
          if (packet.offset !== packet.data.length) return;
          const {seq,data} = packet;
          const response = await fetch('/api/live/remote-chunk', {method:'POST',body:data,cache:'no-store',
            headers:{'Content-Type':'application/octet-stream','X-JETT-Token':token,
                     'X-JETT-Session':session,'X-JETT-Seq':String(seq)}});
          const ack = await response.json();
          if (!response.ok || ack.next !== seq + 1) throw Error();
          packet = null;
          channel.send(JSON.stringify({next:ack.next}));
        } catch (_) { close(); }
      };
      await pc.setLocalDescription(await pc.createOffer());
      if (pc.iceGatheringState !== 'complete') await new Promise(resolve => {
        const timeout = setTimeout(resolve, 2500);
        pc.onicegatheringstatechange = () => {
          if (pc.iceGatheringState === 'complete') { clearTimeout(timeout); resolve(); }
        };
      });
      return {offer:pc.localDescription.sdp, close,
        get connected() { return channel.readyState === 'open'; },
        stopPhone() { if (this.connected) channel.send('stop'); },
        accept(data) {
          if (!data.answer || session) return;
          session = data.session;
          pc.setRemoteDescription({type:'answer',sdp:data.answer}).catch(close);
        }};
    } catch (_) { close(); return null; }
  }

  // The server keeps the entire game on disk. Keep only a short window around
  // the playhead in MediaSource, including after a jump to an earlier period.
  function player(video, token, session, onError) {
    const media = new MediaSource(), url = URL.createObjectURL(media);
    let buffer, closed = false, busy = false, started = false, limit = 0, target = null;
    let initialized = false, failed = false, retries = 0;
    const loaded = new Set();
    video.dataset.live = 'true';
    video.src = url;
    video.playsInline = true;
    video.muted = true;
    function fail() {
      if (closed || failed) return;
      failed = true;
      onError();
    }
    function pump() {
      if (closed || busy || failed || !buffer || buffer.updating || media.readyState !== 'open') return;
      try {
        // duration also makes unbuffered positions available to native seek controls.
        if (!Number.isFinite(media.duration) || media.duration < limit) media.duration = limit;
        const at = target ?? video.currentTime;
        const first = Math.max(1, Math.floor(at)), last = Math.min(limit, first + 6);
        const low = Math.max(0, Math.floor(at) - 22), high = Math.ceil(at) + 12;
        if (buffer.buffered.length) {
          const end = buffer.buffered.end(buffer.buffered.length - 1);
          if (buffer.buffered.start(0) < low - 2) {
            for (const n of loaded) if (n <= low) loaded.delete(n);
            buffer.remove(0, low);
            return;
          }
          if (end > high + 2) {
            for (const n of loaded) if (n > high) loaded.delete(n);
            buffer.remove(high, end + 1);
            return;
          }
        }
        let index = initialized ? first : 0;
        while (loaded.has(index)) index++;
        if (index <= last) {
          busy = true;
          fetch('/api/live/fragment?' + new URLSearchParams({session: session.session, index}),
            {headers: {'X-JETT-Token': token}, cache: 'no-store'})
            .then(response => { if (!response.ok) throw Error(); return response.arrayBuffer(); })
            .then(data => {
              if (closed) return;
              busy = false;
              buffer.appendBuffer(data);
              retries = 0;
              loaded.add(index);
              initialized = true;
            }).catch(() => {
              busy = false;
              if (++retries >= 3) fail();
              else if (!closed) setTimeout(pump, 600);
            });
        }
      } catch (_) { fail(); }
    }
    function advance() {
      if (closed) return;
      if (target !== null && loaded.has(Math.floor(target) + 1) && video.readyState >= 1) {
        const at = target;
        target = null;
        video.currentTime = at;
        if (!started) {
          started = true;
          video.playbackRate = 1;
          video.play().catch(() => {});
        }
      }
      pump();
    }
    function seek(seconds) {
      target = Math.min(Math.max(0, seconds), Math.max(0, limit - .1));
      if (video.readyState >= 1) video.currentTime = target;
      advance();
    }
    function update(count) {
      if (!limit) target = Math.max(0, count - 1.35);
      limit = count;
      pump();
    }
    media.addEventListener('sourceopen', () => {
      if (closed || buffer) return;
      try {
        buffer = media.addSourceBuffer(session.mime);
        buffer.addEventListener('updateend', advance);
        buffer.addEventListener('error', fail);
        pump();
      } catch (_) { fail(); }
    });
    video.addEventListener('error', fail);
    video.addEventListener('loadedmetadata', advance);
    video.addEventListener('seeking', pump);
    video.addEventListener('timeupdate', pump);
    return {update, seek, close() {
      closed = true;
      video.pause();
      video.removeEventListener('error', fail);
      video.removeEventListener('loadedmetadata', advance);
      video.removeEventListener('seeking', pump);
      video.removeEventListener('timeupdate', pump);
      delete video.dataset.live;
      URL.revokeObjectURL(url);
    }};
  }

  async function attach({project, token, refresh, sports = false}) {
    const video = $(sports ? 'video' : 'videoPlayer');
    const choice = $(sports ? 'videoSelect' : 'jettDesktopVideoChoice');
    const open = $(sports ? 'importVideo' : 'jettDesktopUseVideo');
    if (!video || !project || $('jettLiveOpen')) return;
    const css = document.createElement('link');
    css.rel = 'stylesheet'; css.href = '/assets/live.css'; document.head.append(css);
    const button = document.createElement('button');
    button.type = 'button'; button.id = 'jettLiveOpen'; button.textContent = t('现场记录');
    open.after(button);
    const bar = document.createElement('div');
    bar.id = 'jettLiveBar'; bar.hidden = true;
    bar.innerHTML = '<strong id="liveState"></strong><span id="liveSize" data-jett-preserve></span>' +
      '<button id="liveRewind" type="button">回退 10 秒</button><button id="liveEdge" type="button">回到现场</button>' +
      '<button id="liveStop" type="button">停止录像</button>';
    if (sports) video.before(bar);
    else $('jettVideoSource').prepend(bar);
    const feedback = document.createElement('div');
    feedback.id = 'liveFeedback'; feedback.setAttribute('role', 'status');
    if (sports) video.before(feedback);
    else $('jettDesktopVideoPicker').append(feedback);
    const dialog = document.createElement('dialog');
    dialog.id = 'jettLiveDialog'; dialog.setAttribute('aria-labelledby', 'liveTitle');
    dialog.innerHTML = '<form><h2 id="liveTitle">现场记录</h2>' +
      '<div class="live-tabs"><button type="button" id="liveLocal">摄像头 / 采集卡</button><button type="button" id="liveNetwork">网络直播</button><button type="button" id="liveRemote">远程机位</button></div>' +
      '<div id="liveCamera"><label>视频设备<select id="liveVideoInput" data-jett-preserve></select></label>' +
      '<label>录制声音<select id="liveAudioInput"></select></label><button type="button" id="liveRefresh">读取设备</button></div>' +
      '<label id="liveAddress">直播流地址<input autocomplete="off" autocapitalize="none" spellcheck="false" id="liveUrl" placeholder="rtsp://…  ·  https://…/live.m3u8"></label>' +
      '<div id="remoteSetup" hidden><div id="remoteInstructions"><label>连接通道<select id="remoteProvider" data-jett-preserve><option value="localhost.run">localhost.run</option><option value="cloudflare">Cloudflare</option></select></label>' +
      '<p>现场人员用手机扫码，或在 Safari / Chrome 打开配对链接。点「开始拍摄」后，电脑自动接收并保存录像。</p></div>' +
      '<div id="remotePair" hidden><img id="remoteQR" alt="手机配对二维码" width="232" height="232" hidden>' +
      '<strong id="remoteState" role="status"></strong><div id="remoteLink" hidden>' +
      '<input id="remoteURL" aria-label="配对链接" data-jett-preserve readonly autocomplete="off" spellcheck="false"><button type="button" id="remoteCopy">复制链接</button></div></div></div>' +
      '<p id="liveHelp"></p><p id="liveError" role="alert"></p><footer><button id="liveCancel" type="button">取消</button><button type="submit" id="liveStart">开始录像</button></footer></form>';
    document.body.append(dialog);
    for (const name of ['keydown','keyup']) dialog.addEventListener(name, event => event.stopPropagation());
    const local = $('liveLocal'), network = $('liveNetwork'), remote = $('liveRemote'), start = $('liveStart');
    const error = $('liveError'), input = $('liveVideoInput'), audio = $('liveAudioInput');
    let kind, live = null, view = null, timer, starting = false, stopping = false, wasMuted, speed, failed = false;
    let invitation = null, direct = null;
    function closeDirect() { direct?.close(); direct = null; }
    function message(text, bad = false) {
      feedback.dataset.error = String(bad);
      feedback.textContent = t(text);
    }
    async function api(action, data = {}) {
      const response = await fetch('/api/live/' + action, {method:'POST', cache:'no-store',
        headers:{'Content-Type':'application/json','X-JETT-Token':token}, body: JSON.stringify({project, ...data})});
      const body = await response.json();
      if (!response.ok) throw Error(body.error || t('连接失败，请重试。'));
      return body;
    }
    function choose(value) {
      kind = value;
      const camera = value === 'camera', stream = value === 'network', phone = value === 'remote';
      local.setAttribute('aria-pressed', String(camera)); network.setAttribute('aria-pressed', String(stream));
      remote.setAttribute('aria-pressed', String(phone));
      $('liveCamera').hidden = !camera; $('liveAddress').hidden = !stream;
      $('remoteSetup').hidden = !phone;
      $('liveUrl').required = stream; start.disabled = camera && !input.value;
      start.textContent = t(phone ? '生成配对链接' : '开始录像');
      $('liveHelp').textContent = t(phone ? remoteHelp() :
        camera ? '录像保存在本场比赛的 videos 文件夹。回看时继续录制。' :
        '支持 RTSP、RTMP、HTTP(S) 视频流。请填写可直接播放的地址，直播网页无法接入。');
      error.textContent = '';
    }
    async function devices() {
      $('liveRefresh').disabled = true;
      try {
        const list = await api('devices');
        const option = d => {
          const node = new Option(d.name, d.id); node.dataset.jettPreserve = ''; return node;
        };
        input.replaceChildren(...list.video.map(option));
        audio.replaceChildren(new Option(t('不录制声音'), ''), ...list.audio.map(option));
        if (kind === 'camera') {
          start.disabled = !input.value;
          error.textContent = input.value ? '' : t('未找到摄像头或采集卡，请检查连接。');
        }
        $('liveRefresh').textContent = t('刷新设备');
      } catch (e) { error.textContent = e.message; }
      finally { $('liveRefresh').disabled = false; }
    }
    local.onclick = () => { choose('camera'); if (!input.value) devices(); };
    network.onclick = () => { choose('network'); $('liveUrl').focus(); };
    remote.onclick = () => choose('remote');
    function remoteHelp() {
      const provider = $('remoteProvider').value;
      return t('优先直连，无法直连时通过所选通道传输。') + (provider === 'custom' ? '' :
        t(provider === 'localhost.run' ? '免费通道可能更换地址。' : '临时通道仅供试用，首次可能下载连接工具。'));
    }
    $('remoteProvider').onchange = () => choose('remote');
    $('liveRefresh').onclick = devices;
    $('liveCancel').onclick = () => invitation ? cancelPair() : dialog.close();
    dialog.oncancel = e => {
      if (starting || invitation) e.preventDefault();
      if (invitation) cancelPair();
    };
    dialog.onclose = () => { $('liveUrl').value = ''; };
    $('remoteURL').onclick = e => e.target.select();
    $('remoteCopy').onclick = async () => {
      const field = $('remoteURL');
      if (!field.value) return;
      try { await navigator.clipboard.writeText(field.value); }
      catch (_) {
        field.focus(); field.select();
        if (!document.execCommand('copy')) {
          error.textContent = t('请选择并复制配对链接。');
          return;
        }
      }
      $('remoteCopy').textContent = t('已复制');
      setTimeout(() => { $('remoteCopy').textContent = t('复制链接'); }, 1800);
    };
    function clearPair() {
      clearTimeout(timer);
      invitation = null;
      $('remoteURL').value = '';
      $('remoteQR').removeAttribute('src');
      start.hidden = dialog.querySelector('.live-tabs').hidden = false;
      $('remotePair').hidden = true;
      $('remoteInstructions').hidden = false;
      $('liveCancel').textContent = t('取消');
    }
    function pairing(data) {
      if (!data.active || data.name) {
        clearPair();
        if (data.name && (data.active || data.count)) {
          dialog.close();
          connect(data);
        } else {
          closeDirect();
          choose('remote');
          error.textContent = t(data.error || '未保存录像');
        }
        return;
      }
      invitation = data.session;
      const ready = data.phase === 'waiting';
      $('remoteInstructions').hidden = start.hidden = dialog.querySelector('.live-tabs').hidden = true;
      $('remotePair').hidden = false;
      $('remoteQR').hidden = $('remoteLink').hidden = !ready;
      $('liveCancel').textContent = t('取消配对');
      if (ready && $('remoteURL').value !== data.invite) {
        $('remoteURL').value = data.invite;
        $('remoteQR').src = data.qr;
        $('liveHelp').textContent = t('仅将链接发给拍摄者。手机扫码或打开链接，点「开始拍摄」。');
      }
      $('remoteState').textContent = ready ? t('等待手机连接') + ' · ' + time(data.remaining) : t('连接中…');
      if (!dialog.open) dialog.showModal();
      timer = setTimeout(pollPair, 700);
    }
    async function pollPair() {
      const session = invitation;
      if (!session || stopping) return;
      try {
        const data = await api('status', {session});
        if (session === invitation && !stopping) {
          error.textContent = '';
          pairing(data);
        }
      } catch (e) {
        if (session !== invitation || stopping) return;
        error.textContent = e.message;
        timer = setTimeout(pollPair, 1500);
      }
    }
    async function cancelPair() {
      if (!invitation || stopping) return;
      stopping = true;
      clearTimeout(timer);
      $('liveCancel').disabled = true;
      $('remoteState').textContent = t('正在关闭连接…');
      $('remoteQR').hidden = $('remoteLink').hidden = true;
      try {
        const saved = await api('stop', {session:invitation});
        closeDirect();
        clearPair(); dialog.close();
        if (saved.count) connect(saved);
      } catch (e) {
        error.textContent = e.message;
        timer = setTimeout(pollPair, 700);
      } finally { stopping = false; $('liveCancel').disabled = false; }
    }
    button.onclick = () => {
      if (window.JETTRecordModel?.selection().recording) {
        message('请先结束当前计时，再切换视频源。', true);
        return;
      }
      if (!window.MediaSource) { message('此播放器不支持现场回看。', true); return; }
      choose('camera');
      if (!input.options.length) input.add(new Option(t('请点击下方读取设备'), ''));
      if (!audio.options.length) audio.add(new Option(t('不录制声音'), ''));
      dialog.showModal();
    };
    function show(active) {
      bar.hidden = !active;
      button.hidden = active;
      choice.parentElement.hidden = active;
      open.hidden = active;
      if (sports) $('videoHint').hidden = active;
      else $('jettDesktopVideoFeedback').textContent = '';
    }
    function paint() {
      if (!live) return;
      const delay = Math.max(0, live.duration - video.currentTime);
      $('liveState').textContent = live.phase === 'closing' ? t('正在关闭连接…') :
        live.phase === 'reconnecting' && live.count ? t('等待手机重连…') :
        failed ? t('录制中') : !view || video.readyState < 1 ? t('连接中…') :
        video.paused || delay > 3.6 ? t('回看') + ' −' + time(delay) : t(direct?.connected ? '手机直连' : '现场');
      $('liveSize').textContent = time(live.duration) + ' · ' + (live.bytes / 1048576).toFixed(1) + ' MB';
      $('liveRewind').disabled = !view || failed || video.readyState < 1;
      $('liveEdge').disabled = !view && !failed;
      $('liveEdge').textContent = t(failed ? '重试画面' : '回到现场');
    }
    function display() {
      direct?.accept(live);
      if (live.count >= 2 && !view && !failed) {
        view = player(video, token, live, () => {
          failed = true;
          message('画面加载失败，录像仍在保存。可重试画面。', true);
        });
      }
      view?.update(live.count);
      paint();
    }
    async function poll() {
      const session = live?.session;
      if (!session || stopping) return;
      try {
        const next = await api('status', {session});
        if (live?.session !== session || stopping) return;
        if (!next.active) {
          stopping = true;
          try { return await finish(next); }
          finally { stopping = false; }
        }
        live = next;
        display();
      } catch (e) {
        if (live?.session === session) message(t('无法确认录像状态。') + ' ' + e.message, true);
      }
      if (live?.session === session && !stopping) timer = setTimeout(poll, 400);
    }
    function connect(data) {
      wasMuted = video.muted;
      speed = window.JETTPlayer?.speed;
      window.JETTPlayer?.setSpeed(1, false);
      live = data;
      failed = false;
      video.pause();
      video.onerror = null;
      if ($('videoFileInput')) $('videoFileInput').value = '';
      show(true);
      message('');
      display();
      timer = setTimeout(poll, 300);
    }
    dialog.querySelector('form').onsubmit = async event => {
      event.preventDefault();
      if (starting || stopping || live || invitation) return;
      starting = true;
      const params = kind === 'camera' ? {kind, video: input.value, audio: audio.value} :
        kind === 'network' ? {kind, url: $('liveUrl').value.trim()} : {kind, provider: $('remoteProvider').value};
      for (const node of dialog.querySelectorAll('button,select,input')) node.disabled = true;
      start.textContent = t('连接中…'); error.textContent = '';
      try {
        await window.JETTRecordModel?.flush();
        if (kind === 'remote') {
          direct = await directReceiver(token, api);
          params.offer = direct?.offer;
        }
        const permissions = window.webkit?.messageHandlers?.jettLivePermissions;
        if (kind === 'camera' && permissions) await permissions.postMessage({audio: !!params.audio});
        const data = await api('start', params);
        if (data.remote) return pairing(data);
        dialog.close();
        connect(data);
      } catch (e) { closeDirect(); error.textContent = e.message || String(e); }
      finally {
        for (const node of dialog.querySelectorAll('button,select,input')) node.disabled = false;
        start.textContent = t(kind === 'remote' ? '生成配对链接' : '开始录像');
        starting = false;
      }
    };
    async function finish(result) {
      clearTimeout(timer);
      closeDirect();
      const at = video.currentTime;
      const hadView = Boolean(view);
      view?.close();
      live = null; view = null; failed = false;
      video.muted = wasMuted;
      if (speed) window.JETTPlayer?.setSpeed(speed, false);
      show(false);
      if (result.count) {
        if (sports) $('videoHint').textContent = '';
        const savedURL = new URL('/api/project/video-content?' + new URLSearchParams({name:result.name, project, token}), location.href).href;
        if (hadView) video.addEventListener('loadedmetadata', () => {
          if (!live && video.src === savedURL) video.currentTime = Math.min(at, Math.max(0, video.duration - .05));
        }, {once:true});
        video.src = savedURL;
        video.load();
      }
      message([result.error, result.count ? '录像已保存' : '未保存录像'].filter(Boolean).join(' '), !!result.error);
      if (result.count) {
        const filename = document.createElement('span'); filename.dataset.jettPreserve = '';
        filename.textContent = ' · ' + result.name;
        feedback.append(filename);
      }
      await refresh();
      if (result.count) {
        choice.value = result.name;
        if (!sports) open.disabled = false;
      }
    }
    $('liveStop').onclick = async () => {
      if (!live || stopping) return;
      stopping = true;
      $('liveStop').disabled = true;
      try { direct?.stopPhone(); } catch (_) {}
      try { await finish(await api('stop', {session:live.session})); }
      catch (e) { message(e.message, true); if (live) timer = setTimeout(poll, 500); }
      finally { stopping = false; $('liveStop').disabled = false; }
    };
    $('liveRewind').onclick = () => { view?.seek(video.currentTime - 10); video.focus({preventScroll:true}); };
    $('liveEdge').onclick = () => {
      if (failed) {
        view?.close(); view = null; failed = false; message(''); display(); return;
      }
      window.JETTPlayer?.setSpeed(1, false);
      video.playbackRate = 1;
      view?.seek(live.duration - 1.35);
      video.play().catch(() => {});
      video.focus({preventScroll:true});
    };
    function guard(event) {
      if (!window.JETTLive.busy) return;
      event.preventDefault(); event.stopImmediatePropagation();
      message('请先停止录像，已录画面会保存在本场比赛中。', true);
    }
    for (const node of document.querySelectorAll('#jettDesktopBack,#jettDesktopFinish,.topbar a,#finish')) {
      node.addEventListener('click', guard, true);
    }
    window.JETTLive = {
      get busy() { return Boolean(live || starting || stopping || invitation); },
      get active() { return Boolean(live); }, get name() { return live?.name || ''; },
      get duration() { return live?.duration || 0; },
      get ready() { return !!view && !failed && video.readyState >= 2 && !video.seeking; }
    };
    const current = await api('status');
    if (current.custom_remote) {
      $('remoteProvider').add(new Option(t('专用通道'), 'custom', true, true), 0);
    }
    if (current.active && current.remote && !current.name) { choose('remote'); pairing(current); }
    else if (current.active) connect(current);
    else if (!sports && sessionStorage.getItem('jett.setup.live') === project) {
      sessionStorage.removeItem('jett.setup.live');
      button.click();
    }
  }
  window.JETTLiveAttach = attach;
  function ready() {
    if (!$('videoPlayer') || !window.JETTDesktopBridge) return;
    window.JETTDesktopBridge.liveContext().then(attach).catch(e => window.JETTPlayer?.recordFeedback(e.message));
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', ready);
  else ready();
})();
