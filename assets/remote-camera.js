(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const preview = $('preview');
  const partSize = 4 * 1024 * 1024;
  const queueLimit = 12 * 1024 * 1024;
  const retryLimit = 24000;
  let ticket = location.hash.slice(1);
  // Keep the invitation out of HTTP requests, history and referrers. A reload
  // before shooting can reuse the invitation within this tab.
  try {
    if (ticket) sessionStorage.setItem('jett.pair', ticket);
    else ticket = sessionStorage.getItem('jett.pair') || '';
    if (location.hash) history.replaceState(null, '', location.pathname);
  } catch (_) { /* Private browsing may disallow session storage. */ }

  function show(state, status, message) {
    document.body.dataset.state = state;
    if ($('status').textContent !== status) $('status').textContent = status;
    if ($('notice').textContent !== message) $('notice').textContent = message;
  }
  if (!/^[A-Za-z0-9_-]{43}$/.test(ticket)) {
    show('error', '缺少配对信息', '请重新扫描电脑上的二维码，或打开完整的配对链接。');
    return;
  }
  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    show('error', '当前浏览器无法拍摄', '请用最新版 Safari 或 Chrome 打开完整的 HTTPS 配对链接。');
    return;
  }
  const client = Array.from(crypto.getRandomValues(new Uint8Array(16)),
    n => n.toString(16).padStart(2, '0')).join('');
  const queue = [];
  let stream, recorder, wake, timer, started, controller;
  let peer, channel;
  let front = false, active = false, stopping = false, ended = false, closed = false;
  let transmitting = false, queuedBytes = 0, next = 0, lastPacket, interrupted = false;
  const choose = value => {
    front = value;
    $('front').setAttribute('aria-pressed', String(value));
    $('rear').setAttribute('aria-pressed', String(!value));
  };
  $('rear').onclick = () => choose(false);
  $('front').onclick = () => choose(true);
  $('start').disabled = false;

  async function keepAwake() {
    if (wake || !active || document.hidden || !navigator.wakeLock) return;
    try {
      const lock = await navigator.wakeLock.request('screen');
      if (!active || wake) { await lock.release(); return; }
      wake = lock;
      lock.addEventListener('release', () => { if (wake === lock) wake = null; });
    } catch (_) { /* Low power mode can prevent a wake lock. */ }
  }
  document.addEventListener('visibilitychange', keepAwake);
  window.addEventListener('beforeunload', event => {
    if (active) { event.preventDefault(); event.returnValue = ''; }
  });
  window.addEventListener('pagehide', () => {
    if (active) finish('拍摄已中断，请让电脑端重新生成配对链接。');
  });

  function releaseCamera() {
    clearInterval(timer);
    stream?.getTracks().forEach(track => track.stop());
    preview.srcObject = null;
    preview.hidden = true;
    $('guide').hidden = false;
  }
  function finish(error) {
    if (closed) return;
    closed = true;
    active = false;
    controller?.abort();
    closeDirect();
    try { sessionStorage.removeItem('jett.pair'); } catch (_) {}
    if (recorder?.state === 'recording') recorder.stop();
    releaseCamera();
    wake?.release().catch(() => {});
    queue.length = 0;
    $('stop').hidden = $('start').hidden = $('settings').hidden = true;
    $('tip').textContent = '拍摄已结束';
    if (error) show('error', '连接已结束', error);
    else if (interrupted) show('error', '摄像头中断', '已传送最后的画面，请在电脑上检查录像。');
    else show('done', '传送完成', '请在电脑上确认录像已保存。现在可以关闭此页。');
  }

  // Keep a single request in flight. A retry uses exactly the same client ID
  // and sequence number even if only the previous acknowledgement was lost.
  async function post(path, body, seq) {
    const headers = {'X-JETT-Pair': ticket, 'X-JETT-Client': client};
    if (path === '/chunk') {
      headers['Content-Type'] = 'application/octet-stream';
      headers['X-JETT-Seq'] = String(seq);
    } else {
      headers['Content-Type'] = 'application/json';
      body = JSON.stringify(body);
    }
    const deadline = performance.now() + retryLimit;
    for (let delay = 300; !closed; delay = Math.min(2400, delay * 2)) {
      controller = new AbortController();
      const limit = path === '/chunk' ? 15000 : path === '/answer' ? 4000 : 8000;
      const timeout = setTimeout(() => controller.abort(), Math.min(limit, deadline - performance.now()));
      let response, data;
      try {
        // WebKit sends "Origin: null" for same-origin POSTs under no-referrer.
        // Keep the origin check intact. The ticket is never in the request URL.
        response = await fetch(path, {method:'POST', mode:'same-origin', referrerPolicy:'same-origin', credentials:'omit',
          redirect:'error', cache:'no-store', headers, body, signal:controller.signal});
        data = await response.json();
      } catch (_) { /* Retry transient failures, including a missing reply. */ }
      finally { clearTimeout(timeout); }
      if (closed) return;
      if (response?.ok && data?.ok === true) {
        if (seq !== undefined && data.next !== seq + 1) throw Error('片段顺序不一致，请在电脑上重新配对。');
        return data;
      }
      if (path === '/answer') throw Error('直连不可用。');
      if (response && response.status < 500 && ![408,429].includes(response.status)) {
        throw Error(data?.error || '电脑已停止接收，请重新配对。');
      }
      if (performance.now() + delay >= deadline) throw Error('连接超时，请检查网络并在电脑上重新配对。');
      show('waiting', '正在重连', '请保持本页打开。网络恢复后会按顺序补传画面。');
      await new Promise(resolve => setTimeout(resolve, delay));
    }
  }
  function closeDirect() {
    channel?.close();
    peer?.close();
    channel = peer = null;
  }
  async function waitForRTC(check, timeout) {
    const until = performance.now() + timeout;
    while (!closed && peer && peer.connectionState !== 'failed' && performance.now() < until) {
      if (check()) return true;
      await new Promise(resolve => setTimeout(resolve, 50));
    }
    return false;
  }
  async function connectDirect(offer) {
    if (!window.RTCPeerConnection || typeof offer !== 'string' || !offer) return;
    show('waiting', '尝试直连', '正在连接电脑，直连不可用时会自动切换到中转。');
    try {
      const pc = peer = new RTCPeerConnection({iceServers:[{urls:'stun:stun.cloudflare.com:3478'}]});
      pc.ondatachannel = event => {
        const incoming = event.channel;
        if (pc !== peer || channel || incoming.label !== 'jett-camera') incoming.close();
        else {
          channel = incoming;
          incoming.addEventListener('message', ({data}) => {
            if (data === 'stop' && !closed) finish('电脑已停止接收，摄像头已关闭。');
          });
        }
      };
      await pc.setRemoteDescription({type:'offer', sdp:offer});
      await pc.setLocalDescription(await pc.createAnswer());
      await waitForRTC(() => pc.iceGatheringState === 'complete', 2500);
      if (closed) return;
      await post('/answer', {answer:pc.localDescription.sdp});
      if (await waitForRTC(() => channel?.readyState === 'open', 5000)) return;
    } catch (_) { /* The authenticated HTTP upload path remains available. */ }
    closeDirect();
  }
  async function sendDirect(blob, seq) {
    const dc = channel;
    if (!dc || dc.readyState !== 'open') return false;
    const bytes = blob && await blob.arrayBuffer();
    if (closed || dc.readyState !== 'open') return false;
    return new Promise(resolve => {
      const timer = setTimeout(() => complete(false), 4000);
      function complete(ok) {
        clearTimeout(timer);
        dc.onmessage = dc.onerror = dc.onclose = null;
        resolve(ok);
      }
      dc.onerror = dc.onclose = () => complete(false);
      dc.onmessage = event => {
        try {
          const ack = JSON.parse(event.data);
          complete(bytes ? ack.next === seq + 1 : ack.finished === true);
        }
        catch (_) { complete(false); }
      };
      try {
        if (!bytes) { dc.send(JSON.stringify({finish:seq})); return; }
        dc.send(JSON.stringify({seq, size:blob.size}));
        const frame = 16 * 1024;
        for (let i = 0; i < bytes.byteLength; i += frame) dc.send(bytes.slice(i, i + frame));
      } catch (_) { complete(false); }
    });
  }
  async function transmit() {
    if (transmitting || closed) return;
    transmitting = true;
    try {
      while (queue.length) {
        const blob = queue[0];
        // A lost data-channel reply must not create a gap or duplicate.
        // Both transports use the same server-side sequence counter.
        if (peer && !await sendDirect(blob, next)) closeDirect();
        if (closed) return;
        if (!peer) await post('/chunk', blob, next);
        if (closed) return;
        next++;
        queuedBytes -= blob.size;
        queue.shift();
        if (stopping) show('waiting', '正在收尾', '正在传送最后的画面，请勿关闭页面。');
        else if (queue.length > 3) show('waiting', '网络较慢', '正在补传画面，请保持网络畅通。');
        else show('live', peer ? '直连拍摄中' : '拍摄中', '画面正在传送到电脑。请保持本页打开，避免锁屏。');
      }
      if (ended) {
        if (!peer || !await sendDirect(null, next)) await post('/finish', {next});
        if (!closed) finish(next ? '' : '未收到摄像头画面，请重新配对。');
      }
    } catch (error) { finish(error.message); }
    finally { transmitting = false; }
  }
  function enqueue({data}) {
    if (closed || !data.size) return;
    lastPacket = performance.now();
    if (queuedBytes + data.size > queueLimit) {
      finish('网络过慢，未传送的画面无法保存。请在电脑上检查录像并重新配对。');
      return;
    }
    queuedBytes += data.size;
    for (let i = 0; i < data.size; i += partSize) queue.push(data.slice(i, i + partSize));
    transmit();
  }
  function stop(unexpected) {
    if (closed || stopping) return;
    interrupted = unexpected;
    stopping = true;
    $('stop').disabled = true;
    show('waiting', '正在收尾', '正在传送最后的画面，请勿关闭页面。');
    if (recorder.state !== 'inactive') recorder.stop();
    // MediaRecorder delivers its final dataavailable before stop.
  }
  $('stop').onclick = () => {
    // The camera can already be open while the first request is retrying.
    if (!started) finish('连接已取消，摄像头已关闭。');
    else stop(false);
  };
  function tick() {
    const now = performance.now();
    const seconds = Math.floor((now - started) / 1000);
    const pad = value => String(value).padStart(2,'0');
    $('elapsed').textContent = pad(Math.floor(seconds / 60)) + ':' + pad(seconds % 60);
    if (now - lastPacket > 20000) stop(true);
  }
  function createRecorder(audio) {
    const types = [
      'video/mp4;codecs=avc1.42E01E' + (audio ? ',mp4a.40.2' : ''),
      'video/mp4',
      'video/webm;codecs=vp8' + (audio ? ',opus' : ''),
      'video/webm'
    ];
    for (const mimeType of types) {
      if (!MediaRecorder.isTypeSupported(mimeType)) continue;
      try {
        // Chromium can buffer an entire GOP despite the timeslice argument.
        // Some WebKit versions fill recorder.mimeType only after start().
        const encoder = new MediaRecorder(stream, {mimeType, videoBitsPerSecond:2200000,
          audioBitsPerSecond:96000, videoKeyFrameIntervalDuration:1000});
        return {encoder, format:mimeType.startsWith('video/mp4') ? 'mp4' : 'webm'};
      } catch (_) { /* Some browsers restrict the available encoder by device. */ }
    }
    throw Error('浏览器不支持录制，请使用最新版 Safari 或 Chrome。');
  }
  $('start').onclick = async () => {
    if (active || closed) return;
    active = true;
    $('start').disabled = $('settings').disabled = true;
    show('waiting', '正在准备', '请允许使用摄像头。选择录音时还需要麦克风权限。');
    const audio = $('audio').checked;
    let format;
    try {
      stream = await navigator.mediaDevices.getUserMedia({audio, video:{
        facingMode:{ideal:front ? 'user' : 'environment'},
        width:{ideal:1280}, height:{ideal:720}, frameRate:{ideal:30,max:30}
      }});
      if (closed) { releaseCamera(); return; }
      ({encoder:recorder, format} = createRecorder(audio));
    } catch (error) {
      if (closed) return;
      active = false;
      releaseCamera();
      $('start').disabled = $('settings').disabled = false;
      const message = error.name === 'NotAllowedError' ? '请在浏览器设置中允许摄像头和所选麦克风权限，再点开始拍摄。' :
        error.name === 'Error' ? error.message : '请检查设备是否被占用，或尝试关闭录制声音后重试。';
      show('error', '无法开始拍摄', message);
      return;
    }
    preview.srcObject = stream;
    preview.hidden = false;
    $('guide').hidden = true;
    preview.play().catch(() => {});
    keepAwake();
    $('start').hidden = true;
    $('stop').textContent = '取消连接';
    $('stop').hidden = false;
    show('waiting', '连接电脑', '连接成功后自动传送画面。请保持本页打开。');
    try {
      const session = await post('/start', {format}, -1);
      if (closed) return;
      await connectDirect(session.offer);
      if (closed) return;
      recorder.ondataavailable = enqueue;
      recorder.onerror = () => stop(true);
      recorder.onstop = () => {
        if (closed) return;
        if (!stopping) interrupted = true;
        stopping = ended = true;
        $('stop').disabled = true;
        releaseCamera();
        transmit();
      };
      stream.getVideoTracks()[0].onended = () => stop(true);
      recorder.start(900);
      started = lastPacket = performance.now();
      timer = setInterval(tick, 500);
      $('stop').textContent = '停止拍摄';
      show('waiting', peer ? '直连拍摄中' : '拍摄中', '正在传送第一段画面，请保持本页打开。');
    } catch (error) { finish(error.message || '无法开始拍摄，请在电脑上重新配对。'); }
  };
})();
