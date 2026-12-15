const messages = {
  NotAllowedError: 'Camera permission denied. Allow camera access for this site and retry.',
  NotFoundError: 'No webcam found. Check the laptop camera and driver.',
  NotReadableError: 'Camera busy or blocked. Close other camera apps and check the privacy shutter.',
  SecurityError: 'Browser policy blocks the camera. Use the approved top-level HTTPS site.'
};

export function drawQR(canvas, value) {
  const code = window.qrcode(0, 'M');
  code.addData(value);
  code.make();
  const n = code.getModuleCount(), size = 12;
  canvas.width = canvas.height = (n + 8) * size;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = 'white';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = 'black';
  for (let i = 0; i < n; i++) for (let j = 0; j < n; j++)
    if (code.isDark(i, j)) ctx.fillRect((j + 4) * size, (i + 4) * size, size, size);
}

export function cameraAdapter(api) {
  const video = document.querySelector('video');
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 400;
  const ctx = canvas.getContext('2d', {willReadFrequently:true});
  const state = document.getElementById('cameraState');
  const startButton = document.getElementById('startCamera');
  const stopButton = document.getElementById('stopCamera');
  const wake = document.getElementById('wake');
  let current;
  function supported() {
    return window.isSecureContext && window.top === window && !!navigator.mediaDevices?.getUserMedia && !!window.jsQR;
  }
  function stop(reason='Camera paused', status='paused') {
    const run = current;
    current = null;
    if (!run) return;
    clearTimeout(run.timer);
    run.media?.getTracks().forEach(t => t.stop());
    run.lock?.release().catch(()=>{});
    video.srcObject = null;
    ctx.clearRect(0, 0, 400, 400);
    video.hidden = stopButton.hidden = wake.hidden = true;
    startButton.hidden = false;
    state.textContent = reason;
    if (run.stream) api('stop', {streamId:run.stream.streamId,status}, true).catch(()=>{});
  }
  function decode() {
    const {videoWidth:w, videoHeight:h} = video;
    const size = Math.min(w,h);
    if (!size) return;
    ctx.drawImage(video,(w-size)/2,(h-size)/2,size,size,0,0,400,400);
    const pixels = ctx.getImageData(0,0,400,400);
    try {
      return window.jsQR(pixels.data,400,400,{inversionAttempts:'dontInvert'})?.data;
    } finally {
      pixels.data.fill(0);
      ctx.clearRect(0,0,400,400);
    }
  }
  async function frame(run) {
    if (current !== run) return;
    try {
      if (video.readyState >= 2 && video.currentTime !== run.frameTime) {
        run.frameTime = video.currentTime;
        const start = performance.now(), observedAt = new Date().toISOString();
        const value = decode();
        if (/^AT1\.[A-Za-z0-9_-]{32}$/.test(value)) {
          const sample = {visualToken:value, sequence:++run.sequence, observedAt,
                          sampleAgeMs: Math.round(performance.now()-start)};
          const result = await api('observations',{...run.stream,samples:[sample]});
          if (current !== run) return;
          if (result.accepted) {
            run.last = start;
            state.textContent = 'Camera on · checkpoint sighting confirmed';
          }
        }
      }
      if (performance.now() - run.last > 2500)
        state.textContent = 'Camera on · no readable tag. Increase screen brightness and center the code.';
    } catch (e) {
      if (current !== run) return;
      if (e.status === 422) state.textContent = 'Tag invalid or expired. Wait for a new visual tag.';
      else return stop('Camera paused. Check network and station access, then restart.');
    }
    if (current === run) run.timer = setTimeout(()=>frame(run),300);
  }
  async function start(generation) {
    if (current) return;
    if (!supported()) {
      state.textContent = 'Camera unavailable. Open the trusted HTTPS site directly in a browser with camera support.';
      return;
    }
    const run = current = {sequence:0,last:performance.now()};
    startButton.hidden = true;
    stopButton.hidden = false;
    state.textContent = 'Waiting for permission';
    try {
      const media = await navigator.mediaDevices.getUserMedia({video:true,audio:false});
      if (current !== run) return media.getTracks().forEach(t=>t.stop());
      run.media = media;
      media.getVideoTracks()[0].onended = () => { if (run === current) stop('Camera disconnected. Check hardware and retry.'); };
      video.srcObject = media;
      video.hidden = false;
      await video.play();
      if (current !== run) return;
      const {stream} = await api('start',{generation});
      if (current !== run) return api('stop',{streamId:stream.streamId}).catch(()=>{});
      run.stream = stream;
      wake.hidden = !navigator.wakeLock;
      wake.textContent = 'Keep awake';
      state.textContent = 'Camera on · looking for the visual tag';
      frame(run);
    } catch (e) {
      if (current === run) stop(messages[e.name] || e.message || 'Camera failed. Check permissions and retry.');
    }
  }
  wake.onclick = async()=>{
    const run = current;
    if (!run) return;
    try {
      const lock = await navigator.wakeLock.request('screen');
      if (run !== current) return lock.release();
      run.lock = lock;
      wake.hidden = true;
      lock.onrelease = ()=>{ if (current === run) wake.hidden = false; };
    } catch { wake.textContent = 'Wake lock unavailable'; }
  };
  stopButton.onclick = ()=>stop();
  return {start,stop,supported,stream:()=>current?.stream};
}
