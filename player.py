"""The video player: draws the slides on a 1280x720 canvas in the browser.

Drawing on a canvas lets the same page play the lesson and save it as a video.
"""

PLAYER = r"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; font-family: system-ui, "Segoe UI", Tahoma, Arial, sans-serif;
         background: transparent; color: #ECEEF9; }
  #player { max-width: 760px; margin: 0 auto; background: #0C0C0D; border-radius: 14px;
            border: 1px solid #2A2A2D; overflow: hidden; }
  #player:fullscreen { max-width: none; border: 0; border-radius: 0; display: flex;
            flex-direction: column; justify-content: center; }
  canvas { display: block; width: 100%; max-height: calc(100vh - 100px);
           object-fit: contain; cursor: pointer; }
  #controls { display: flex; flex-wrap: wrap; justify-content: center; gap: 7px; padding: 9px; }
  button, select, a.file { min-height: 38px; padding: 6px 11px; border-radius: 10px;
            font-size: 14px; border: 1px solid #333A5C; background: #181B2E;
            color: #ECEEF9; cursor: pointer; text-decoration: none; }
  button:disabled, select:disabled { opacity: .4; cursor: default; }
  #play { background: #9AA5FF; color: #0E1126; font-weight: 600; border-color: #9AA5FF; }
  [hidden] { display: none !important; }
  #info { font-size: 12px; color: #A7AECB; text-align: center; padding: 0 10px 8px; }
  #info a { color: inherit; }
</style>
</head>
<body>
<div id="player">
  <canvas id="screen" width="1280" height="720"></canvas>
  <div id="controls">
    <button id="back" aria-label="Previous scene">⏮</button>
    <button id="play">▶ Play</button>
    <button id="next" aria-label="Next scene">⏭</button>
    <button id="sound" aria-label="Sound">🔊</button>
    <select id="speed" aria-label="Speed">
      <option value="0.8">0.8x</option><option value="1" selected>1x</option>
      <option value="1.25">1.25x</option>
    </select>
    <button id="full" aria-label="Full screen">⛶</button>
    <button id="record" hidden>🎞 Save video</button>
    <a id="file" class="file" hidden>⬇️ Download video</a>
  </div>
  <div id="info"><div id="notice"></div><div id="credit" dir="auto"></div></div>
</div>
<script type="application/json" id="data">__DATA__</script>
<script>
const data = JSON.parse(document.getElementById("data").textContent);
const $ = id => document.getElementById(id);
const canvas = $("screen"), ctx = canvas.getContext("2d");
const W = 1280, H = 720, FONT = 'system-ui, "Segoe UI", Tahoma, Arial, sans-serif';
const THEMES = {
  "Classic":    { bg: "#0F1120", bg2: "#252A55", ink: "#F2F3FC", soft: "#BEC3DE",
                  accent: "#9AA5FF", card: "#1B1F36", onAccent: "#0E1126" },
  "Whiteboard": { bg: "#FAFAF7", bg2: "#E9EEF6", ink: "#1D2430", soft: "#4C586B",
                  accent: "#2563EB", card: "#FFFFFF", onAccent: "#FFFFFF" },
  "Paper":      { bg: "#F3E9D7", bg2: "#E6D3B3", ink: "#3B2C1E", soft: "#6B5844",
                  accent: "#B4532A", card: "#FBF5EA", onAccent: "#FFF8EE" },
  "Ocean":      { bg: "#071A2C", bg2: "#0E3A52", ink: "#EFFAFF", soft: "#ABD0DF",
                  accent: "#38C8D8", card: "#0F2B42", onAccent: "#052029" },
};
const theme = THEMES[data.style] || THEMES.Classic;
const rtl = ["ar", "he", "fa", "ur"].includes(data.lang);
const natural = data.scenes.every(s => s.audio);   // A recorded voice for every scene
const speech = window.speechSynthesis || null;

const images = data.scenes.map(s => {
  if (!s.image) return null;
  const image = new Image();
  image.onload = () => draw();
  image.src = s.image.src;
  return image;
});

let scene = 0, playing = false, muted = false, run = 0, timer = null, started = false;
let elapsed = 0, lastTick = 0, sentence = 0, zoomed = false, imageBox = null;
let current = null;                        // Keeps the utterance alive until it ends
let audioContext = null, recordingOutput = null, speaker = null;
let recorder = null;
const audio = new Audio();

// ---------- Text ----------
function sentences(text) {
  const parts = text.replace(/([.!?؟۔…]+)\s+/g, "$1\n").split("\n");
  return parts.map(s => s.trim()).filter(Boolean);
}
const words = text => text.split(/\s+/).filter(Boolean);
function setFont(size, weight) { ctx.font = `${weight || 400} ${size}px ${FONT}`; }

function wrap(text, width) {
  const lines = [];
  let line = "";
  for (let word of words(text)) {
    const longer = line ? line + " " + word : word;
    if (ctx.measureText(longer).width <= width) { line = longer; continue; }
    if (line) lines.push(line);
    while (ctx.measureText(word).width > width && word.length > 1) {  // Very long word
      let cut = word.length - 1;
      while (cut > 1 && ctx.measureText(word.slice(0, cut)).width > width) cut--;
      lines.push(word.slice(0, cut));
      word = word.slice(cut);
    }
    line = word;
  }
  if (line) lines.push(line);
  return lines;
}

// Largest font at which every text fits in its box
function fit(texts, width, height, size, minimum, gap, weight) {
  for (;; size -= 2) {
    setFont(size, weight);
    const blocks = texts.map(t => wrap(t, width));
    const total = blocks.reduce((sum, lines) => sum + lines.length * size * 1.3, 0)
                  + gap * (blocks.length - 1);
    if (total <= height || size <= minimum) return { size, blocks, total };
  }
}

function write(lines, x, y, size, color, align) {
  ctx.fillStyle = color;
  ctx.textBaseline = "top";
  ctx.direction = rtl ? "rtl" : "ltr";
  ctx.textAlign = align || (rtl ? "right" : "left");
  lines.forEach((line, i) => ctx.fillText(line, x, y + i * size * 1.3 + size * .12));
}

// ---------- Shapes ----------
function box(x, y, w, h, r, color) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
  if (color) { ctx.fillStyle = color; ctx.fill(); }
}
function circle(x, y, r, color) {
  ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fillStyle = color; ctx.fill();
}
const ease = p => 1 - Math.pow(1 - Math.min(1, Math.max(0, p)), 3);

// Fade and slide an element in, starting 'delay' seconds into the scene
function appear(t, delay, paint) {
  const p = ease((t - delay) / .6);
  if (p <= 0) return;
  ctx.save();
  ctx.globalAlpha *= p;
  ctx.translate(0, (1 - p) * 28);
  paint();
  ctx.restore();
}
// Mirror a left-to-right position for right-to-left languages
const side = (x, w) => rtl ? W - x - (w || 0) : x;

// ---------- Slide layouts ----------
function background(t) {
  const fill = ctx.createLinearGradient(0, 0, W, H);
  fill.addColorStop(0, theme.bg2);
  fill.addColorStop(.7, theme.bg);
  ctx.fillStyle = fill;
  ctx.fillRect(0, 0, W, H);
  ctx.save();
  ctx.globalAlpha = .08;
  circle(side(1150) + Math.sin(t / 3 + scene) * 30, 90, 210, theme.accent);
  circle(side(80) + Math.cos(t / 4 + scene) * 25, 690, 150, theme.accent);
  ctx.restore();
}

function picture(t, x, y, w, h) {
  const image = images[scene];
  const left = side(x, w);
  imageBox = { x: left, y, w, h };
  appear(t, .3, () => {
    box(left, y, w, h, 24, "#FFFFFF");
    ctx.save();
    box(left, y, w, h, 24);
    ctx.clip();
    const grow = 1 + .04 * Math.min(1, t / 12);     // Slow zoom
    const scale = Math.min((w - 30) / image.naturalWidth, (h - 64) / image.naturalHeight) * grow;
    const iw = image.naturalWidth * scale, ih = image.naturalHeight * scale;
    ctx.drawImage(image, left + (w - iw) / 2, y + (h - 34 - ih) / 2, iw, ih);
    ctx.restore();
    setFont(18);
    write([wrap(data.scenes[scene].image.credit, w - 30)[0] || ""],
          left + w / 2, y + h - 32, 18, "#555B66", "center");
  });
}

function list(t, items, x, y, w, h, delay, mark) {
  const { size, blocks, total } = fit(items, w - 70, h, 42, 22, 26);
  let top = y + Math.max(0, (h - total) / 2);
  blocks.forEach((lines, i) => {
    const at = top;
    appear(t, delay(i), () => {
      const mx = side(x + 20), my = at + size * .68;
      if (mark === "number") {
        circle(mx, my, 24, theme.accent);
        setFont(26, 700);
        write([String(i + 1)], mx, my - 17, 26, theme.onAccent, "center");
        if (i < blocks.length - 1) {
          ctx.fillStyle = theme.accent;
          ctx.fillRect(mx - 2, my + 28, 4, lines.length * size * 1.3 + 26 - 56);
        }
      } else if (mark === "check") {
        circle(mx, my, 18, theme.accent);
        ctx.strokeStyle = theme.onAccent; ctx.lineWidth = 5; ctx.beginPath();
        ctx.moveTo(mx - 8, my); ctx.lineTo(mx - 2, my + 7); ctx.lineTo(mx + 9, my - 6);
        ctx.stroke();
      } else {
        circle(mx, my, 9, theme.accent);
      }
      setFont(size);
      write(lines, side(x + 70), at, size, theme.ink);
    });
    top += lines.length * size * 1.3 + 26;
  });
}

function cards(t, items, y, h, delay, numbered) {
  const columns = numbered || items.length === 3 ? items.length : Math.min(2, items.length);
  const rows = Math.ceil(items.length / columns);
  const gap = 28, w = (W - 150 - gap * (columns - 1)) / columns;
  const tall = Math.min((h - gap * (rows - 1)) / rows, rows === 1 ? 300 : 200);
  const offset = (h - rows * tall - gap * (rows - 1)) / 2;
  items.forEach((item, i) => {
    const x = side(75 + (i % columns) * (w + gap), w);
    const top = y + offset + Math.floor(i / columns) * (tall + gap);
    appear(t, delay(i), () => {
      box(x, top, w, tall, 22, theme.card);
      box(x + 28, top, w - 56, 7, 3, theme.accent);
      let space = tall - 40;
      let start = top + 20;
      if (numbered) {
        circle(x + w / 2, top + 62, 30, theme.accent);
        setFont(30, 700);
        write([String(i + 1)], x + w / 2, top + 42, 30, theme.onAccent, "center");
        space -= 90; start += 90;
      }
      const text = fit([item], w - 40, space, 36, 20, 0);
      setFont(text.size);
      write(text.blocks[0], x + w / 2, start + Math.max(0, (space - text.total) / 2),
            text.size, theme.ink, "center");
    });
  });
}

function heading(t, text) {
  const title = fit([text], W - 170, 140, 56, 34, 0, 700);
  appear(t, 0, () => {
    setFont(title.size, 700);
    write(title.blocks[0], side(75), 52, title.size, theme.ink);
    box(side(75, 110), 62 + title.total, 110, 7, 3, theme.accent);
  });
  return 100 + title.total;
}

function paintScene(t, length) {
  const s = data.scenes[scene];
  const shown = images[scene] && images[scene].complete && images[scene].naturalWidth;
  const n = Math.max(1, s.points.length);
  // Points appear one by one while the narrator talks
  const delay = i => .7 + i * Math.min(3.5, length * .7 / n);
  const bottom = 560;                       // Captions live below this line
  imageBox = null;

  if (scene === 0) {                        // Cover
    const width = shown ? 620 : 1000;
    const x = shown ? side(75) : W / 2;
    const align = shown ? null : "center";
    const title = fit([s.title], width, 270, 76, 40, 0, 800);
    const top = Math.max(90, 270 - title.total / 2);
    appear(t, 0, () => {
      setFont(title.size, 800);
      write(title.blocks[0], x, top, title.size, theme.ink, align);
      const lineX = shown ? side(75, 160) : W / 2 - 80;
      box(lineX, top + title.total + 20, 160, 9, 4, theme.accent);
    });
    const sub = fit(s.points.slice(0, 3), width, bottom - top - title.total - 60, 38, 22, 8);
    let line = top + title.total + 52;
    sub.blocks.forEach((lines, i) => {
      const at = line;
      appear(t, delay(i), () => {
        setFont(sub.size);
        write(lines, x, at, sub.size, theme.soft, align);
      });
      line += lines.length * sub.size * 1.3 + 8;
    });
    if (shown) picture(t, 750, 80, 455, 460);
    return;
  }

  const top = heading(t, s.title);
  const last = scene === data.scenes.length - 1;
  const space = bottom - top;
  if (shown) {
    list(t, s.points, 75, top, 600, space, delay,
         last ? "check" : s.layout === "steps" ? "number" : "dot");
    picture(t, 725, top, 480, space);
  } else if (!last && s.layout === "keyfact" && s.highlight) {
    const big = fit([s.highlight], W - 260, 190, 88, 40, 0, 800);
    appear(t, .4, () => {
      box(110, top, W - 220, 220, 30, theme.card);
      setFont(big.size, 800);
      write(big.blocks[0], W / 2, top + (220 - big.total) / 2, big.size, theme.accent, "center");
    });
    list(t, s.points, 150, top + 240, W - 300, space - 240, delay, "dot");
  } else if (!last && s.points.length > 1 && (s.layout === "steps" || s.layout === "cards")) {
    cards(t, s.points, top, space, delay, s.layout === "steps");
  } else {
    list(t, s.points, 75, top, W - 150, space, delay, last ? "check" : "dot");
  }
}

function caption(text) {
  if (!text) return;
  const sub = fit([text], 1120, 112, 32, 20, 0);
  const h = sub.total + 20, y = 695 - h;
  setFont(sub.size);
  const widest = Math.max(...sub.blocks[0].map(l => ctx.measureText(l).width));
  box((W - widest) / 2 - 26, y, widest + 52, h, 16, "rgba(0, 0, 0, .74)");
  write(sub.blocks[0], W / 2, y + 10, sub.size, "#FFFFFF", "center");
}

// ---------- Timing ----------
function duration() {
  if (natural && isFinite(audio.duration) && audio.duration > 0) return audio.duration;
  return Math.max(6, words(data.scenes[scene].narration).length * .43);
}
function captionAt(t) {
  const parts = sentences(data.scenes[scene].narration);
  if (!natural) return parts[Math.min(sentence, parts.length - 1)];
  // Share the audio time between sentences according to their length
  const total = parts.reduce((sum, p) => sum + p.length, 0);
  let passed = 0;
  for (const part of parts) {
    passed += part.length;
    if (t / duration() <= passed / total) return part;
  }
  return parts[parts.length - 1];
}
const time = () => natural ? audio.currentTime : elapsed;

function draw() {
  const still = !started;                   // Before playing, show the whole slide
  const t = still ? 999 : time();
  ctx.save();
  background(still ? 0 : t);
  paintScene(t, duration());
  caption(still ? "" : captionAt(t));
  ctx.fillStyle = theme.accent;
  const part = still ? 0 : Math.min(1, t / duration());
  const done = W * (scene + part) / data.scenes.length;
  ctx.fillRect(rtl ? W - done : 0, H - 8, done, 8);
  if (zoomed && images[scene]) {
    ctx.fillStyle = "rgba(0, 0, 0, .94)";
    ctx.fillRect(0, 0, W, H);
    const image = images[scene];
    const scale = Math.min(1220 / image.naturalWidth, 660 / image.naturalHeight);
    ctx.drawImage(image, (W - image.naturalWidth * scale) / 2,
                  (H - image.naturalHeight * scale) / 2,
                  image.naturalWidth * scale, image.naturalHeight * scale);
  }
  ctx.restore();
}

function tick(now) {
  if (playing) {
    if (!natural) elapsed += Math.min(.1, (now - lastTick) / 1000) * Number($("speed").value);
    draw();
  }
  lastTick = now;
  requestAnimationFrame(tick);
}

// ---------- Voice ----------
function stopVoice() {
  run++;                                    // Ignore events from the old voice
  clearTimeout(timer);
  audio.pause();
  if (speech) speech.cancel();
}

function connectAudio() {                   // Needed to put the voice in the video
  const Context = window.AudioContext || window.webkitAudioContext;
  if (!natural || audioContext || !Context) return;
  audioContext = new Context();
  const source = audioContext.createMediaElementSource(audio);
  speaker = audioContext.createGain();
  source.connect(speaker).connect(audioContext.destination);
  if (audioContext.createMediaStreamDestination) {
    recordingOutput = audioContext.createMediaStreamDestination();
    source.connect(recordingOutput);
  }
}

function speak() {
  stopVoice();
  const mine = run;
  if (natural) {
    if (audioContext) audioContext.resume();
    audio.playbackRate = Number($("speed").value);
    audio.play().catch(() => {
      if (mine !== run) return;
      setPlaying(false);
      $("notice").textContent = "Press Play again to start the sound.";
    });
    return;
  }
  const parts = sentences(data.scenes[scene].narration);
  if (sentence >= parts.length) {
    timer = setTimeout(() => mine === run && advance(), 900);
    return;
  }
  const text = parts[sentence];
  const rate = Number($("speed").value);
  let finished = false;
  const finish = () => {
    if (mine !== run || finished) return;
    finished = true;
    if (sentence < parts.length) sentence++;
    speak();
  };
  const readingTime = Math.max(2200, words(text).length * 430) / rate;
  const voices = speech ? speech.getVoices() : [];
  const chosen = voices.find(v => v.lang.toLowerCase().startsWith(data.lang || "??"));
  const canSpeak = speech && !muted && (chosen || !data.lang || !voices.length);
  $("notice").textContent = !muted && !canSpeak
    ? "No voice for this language on this device: showing captions only." : "";
  if (!canSpeak) { timer = setTimeout(finish, readingTime); return; }
  current = new SpeechSynthesisUtterance(text);
  if (chosen) current.voice = chosen;
  if (data.lang) current.lang = chosen ? chosen.lang : data.lang;
  current.rate = rate;
  let spoke = false;
  current.onstart = () => { spoke = true; };
  current.onend = finish;
  current.onerror = () => { if (mine === run) timer = setTimeout(finish, readingTime); };
  speech.speak(current);
  timer = setTimeout(() => {                // Some phones stay silent without an error
    if (mine === run && !spoke) {
      $("notice").textContent = "The voice did not start: showing captions only.";
      speech.cancel();
      finish();
    }
  }, Math.max(4000, readingTime));
}

audio.onended = () => {
  const mine = run;
  timer = setTimeout(() => mine === run && advance(), 700);
};

// ---------- Controls ----------
function load(index) {
  scene = Math.max(0, Math.min(index, data.scenes.length - 1));
  elapsed = 0; sentence = 0; zoomed = false;
  if (natural) audio.src = data.scenes[scene].audio;
  const info = data.scenes[scene].image;
  $("credit").replaceChildren();
  if (info && info.link) {
    const link = document.createElement("a");
    link.textContent = info.credit;
    link.href = info.link;
    link.target = "_blank";
    link.rel = "noopener";
    $("credit").append(link);
  }
  draw();
}

function setPlaying(value) {
  playing = value;
  $("play").textContent = value ? "⏸ Pause" : "▶ Play";
}

function play() {
  if ($("play").textContent.includes("Replay")) load(0);
  started = true; zoomed = false;
  connectAudio();
  setPlaying(true);
  speak();
}
function pause() { setPlaying(false); stopVoice(); draw(); }

function go(index) {
  stopVoice();
  load(index);
  if (playing) speak(); else $("play").textContent = "▶ Play";
}

function advance() {
  if (scene < data.scenes.length - 1) { go(scene + 1); return; }
  setPlaying(false);
  stopVoice();
  $("play").textContent = "↻ Replay";
  if (recorder) recorder.stop();
}

// ---------- Save as a video file ----------
const FORMATS = ["video/mp4;codecs=avc1.4D401F,mp4a.40.2", "video/mp4",
                 "video/webm;codecs=vp9,opus", "video/webm"];
const canRecord = natural && window.MediaRecorder && canvas.captureStream
                  && (window.AudioContext || window.webkitAudioContext);
$("record").hidden = !canRecord;

function lock(value) {
  ["back", "play", "next", "sound", "speed"].forEach(id => $(id).disabled = value);
  $("record").textContent = value ? "✖ Cancel" : "🎞 Save video";
}

function startRecording() {
  pause();
  connectAudio();
  if (!recordingOutput) { $("notice").textContent = "This browser cannot save videos."; return; }
  const type = FORMATS.find(f => MediaRecorder.isTypeSupported(f));
  const stream = new MediaStream([
    ...canvas.captureStream(30).getVideoTracks(),
    ...recordingOutput.stream.getAudioTracks(),
  ]);
  const pieces = [];
  const active = new MediaRecorder(stream, { mimeType: type, videoBitsPerSecond: 4000000 });
  active.ondataavailable = event => event.data.size && pieces.push(event.data);
  active.onstop = () => {
    recorder = null;
    lock(false);
    speaker.gain.value = muted ? 0 : 1;
    if (active.cancelled) { $("notice").textContent = ""; return; }
    const kind = (type || "video/webm").includes("mp4") ? "mp4" : "webm";
    const link = $("file");
    link.href = URL.createObjectURL(new Blob(pieces, { type: "video/" + kind }));
    link.download = "video_lesson." + kind;
    link.hidden = false;
    link.click();
    $("notice").textContent = "Your video is ready.";
  };
  $("file").hidden = true;
  $("speed").value = "1";
  recorder = active;
  lock(true);
  $("notice").textContent = "Recording... keep this page open and visible until the end.";
  load(0);
  recorder.start(1000);
  play();
}

$("record").onclick = () => {
  if (!recorder) { startRecording(); return; }
  recorder.cancelled = true;
  recorder.stop();
  pause();
};
$("play").onclick = () => playing ? pause() : play();
$("back").onclick = () => go(scene - 1);
$("next").onclick = () => go(scene + 1);
$("sound").onclick = () => {
  muted = !muted;
  $("sound").textContent = muted ? "🔇" : "🔊";
  if (speaker) speaker.gain.value = muted ? 0 : 1;
  audio.muted = muted && !speaker;
  if (playing && !natural) speak();
};
$("speed").onchange = () => {
  if (natural) audio.playbackRate = Number($("speed").value);
  else if (playing) speak();
};
$("full").hidden = !document.fullscreenEnabled;
$("full").onclick = () => document.fullscreenElement
  ? document.exitFullscreen() : $("player").requestFullscreen().catch(() => {});
canvas.onclick = event => {
  if (recorder) return;
  const area = canvas.getBoundingClientRect();
  const x = (event.clientX - area.left) * W / area.width;
  const y = (event.clientY - area.top) * H / area.height;
  const onImage = imageBox && x >= imageBox.x && x <= imageBox.x + imageBox.w
                  && y >= imageBox.y && y <= imageBox.y + imageBox.h;
  if (zoomed) { zoomed = false; draw(); }
  else if (onImage) { if (playing) pause(); zoomed = true; draw(); }
  else playing ? pause() : play();
};
audio.onloadedmetadata = () => draw();
window.addEventListener("pagehide", stopVoice);
if (speech) speech.getVoices();             // Ask the browser to load its voices early
load(0);
requestAnimationFrame(tick);
</script>
</body>
</html>
"""