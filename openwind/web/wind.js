// Copyright (C) 2026 Hasan Aufar. Made by Hasan Aufar.
// SPDX-License-Identifier: AGPL-3.0-only
// Additional terms under section 7 apply, see NOTICE.md: keep "Made by Hasan Aufar" in the source and on the screen.
"use strict";
// Lines of wind behind the panel. They blow while OpenWind listens or works, settle, and then cost nothing.
const wind = (() => {
  const cv = document.getElementById("wind"), cx = cv.getContext("2d"), still = matchMedia("(prefers-reduced-motion: reduce)");
  let want = .25, force = .25, level = 0, t = 40, last = 0, until = 0, frame = 0, w = 0, h = 0, colour = "";
  function size() {
    const r = Math.min(devicePixelRatio, 2); w = cv.clientWidth; h = cv.clientHeight;
    cv.width = w * r; cv.height = h * r; cx.setTransform(r, 0, 0, r, 0, 0);
    colour = getComputedStyle(cv).color; draw();
  }
  function draw() {
    cx.clearRect(0, 0, w, h); cx.lineCap = "round";
    const lines = 13, lift = 5 + 20 * force + 60 * level;
    for (let i = 0; i < lines; i++) {
      const y0 = h * (.06 + .88 * i / (lines - 1)), f = i / lines, wave = x =>
        y0 + Math.sin(x * .0085 + t * .7 + f * 4.2) * lift + Math.sin(x * .021 - t * 1.1 + f * 9) * lift * .28;
      cx.strokeStyle = colour; cx.lineWidth = 1; cx.globalAlpha = .16; cx.beginPath();
      for (let x = -10; x <= w + 10; x += 12) x < 0 ? cx.moveTo(x, wave(x)) : cx.lineTo(x, wave(x));
      cx.stroke();
      // a gust travelling along the line
      const len = 60 + 130 * ((i * 37 % 10) / 10), head = ((t * (70 + i * 41 % 60) + i * 173) % (w + len * 2)) - len;
      for (let s = 0; s < 6; s++) {
        cx.globalAlpha = (.18 + .5 * force) * (s + 1) / 6; cx.lineWidth = .8 + s * .28; cx.beginPath();
        const a = head - len + len * s / 6; cx.moveTo(a, wave(a)); cx.lineTo(a + len / 12, wave(a + len / 12)); cx.lineTo(a + len / 6, wave(a + len / 6)); cx.stroke();
      }
    }
    cx.globalAlpha = 1;
  }
  function tick(now) {
    frame = 0;
    if (now - last > 30) {
      const dt = Math.min(.06, (now - last) / 1000); last = now;
      force += (want - force) * .08; level *= .86; t += dt * (.35 + 2.6 * force); draw();
    }
    if (!document.hidden && (want > .3 || now < until)) frame = requestAnimationFrame(tick);
  }
  function wake(ms = 3500) { if (still.matches) return draw(); until = performance.now() + ms; if (!frame) { last = performance.now(); frame = requestAnimationFrame(tick); } }
  new ResizeObserver(size).observe(cv);
  document.addEventListener("visibilitychange", () => wake());
  return { blow(v) { want = v; wake(); }, level(v) { level = Math.max(level, Math.min(1, v * 6)); if (!frame) wake(400); }, colour: size };
})();
wind.blow(.25);
