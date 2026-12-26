(function () {
  "use strict";
  const stage = document.getElementById("scenic-photo-stage");
  if (!stage) return;
  const photos = Array.from(stage.querySelectorAll(".scenic-photo"));
  if (!photos.length) return;
  const reduce = matchMedia("(prefers-reduced-motion: reduce)");
  const fine = matchMedia("(pointer: fine)");
  const clamp = (n, min, max) => Math.min(max, Math.max(min, n));
  const smooth = n => n * n * (3 - 2 * n);
  const ready = img => img.complete && img.naturalWidth > 0;
  let position = 0, target = 0, px = 0, py = 0, mx = 0, my = 0, frame = 0, last = 0;
  function scrollPosition() {
    const range = document.documentElement.scrollHeight - window.innerHeight;
    return range > 0 ? clamp(window.scrollY / range, 0, 1) * (photos.length - 1) : 0;
  }
  function render() {
    const available = photos.map((img, i) => ready(img) ? i : -1).filter(i => i >= 0);
    if (!available.length) return;
    const loc = reduce.matches ? 0 : position;
    const lower = available.filter(i => i <= loc).pop();
    const upper = available.find(i => i > loc);
    const a = lower === undefined ? available[0] : lower;
    const b = upper === undefined ? a : upper;
    const fraction = a === b ? 0 : clamp((loc - a) / (b - a), 0, 1);
    // The lower photo stays fully opaque while the next one dissolves over it.
    // Failed or still-loading photos are skipped, never exposing a blank stage.
    const blend = smooth(clamp((fraction - .15) / .70, 0, 1));
    photos.forEach((img, i) => {
      const visible = i === a || (i === b && blend > 0);
      img.classList.toggle("is-visible", visible && !reduce.matches);
      img.style.opacity = i === a ? "1" : i === b ? String(blend) : "0";
      img.style.zIndex = i === a ? "1" : i === b ? "2" : "0";
      if (!visible) return;
      if (reduce.matches) { img.style.transform = "none"; return; }
      const travel = clamp(loc - i, -1, 1);
      const direction = i % 2 ? -1 : 1;
      const scale = 1.12 + Math.abs(travel) * .055;
      const x = direction * travel * 2.1 + px * 1.25;
      const y = travel * -1.8 + py * .9;
      img.style.transform = "translate3d(" + x.toFixed(3) + "%," + y.toFixed(3) +
        "%,0) rotateX(" + (py * -.7).toFixed(3) + "deg) rotateY(" +
        (px * .8).toFixed(3) + "deg) scale(" + scale.toFixed(4) + ")";
    });
  }
  function tick(now) {
    frame = 0;
    const elapsed = last ? Math.min(now - last, 64) : 16;
    last = now;
    const ease = 1 - Math.exp(-elapsed / 135);
    position += (target - position) * ease;
    px += (mx - px) * ease;
    py += (my - py) * ease;
    const moving = Math.abs(target - position) + Math.abs(mx - px) + Math.abs(my - py) > .001;
    if (!moving) { position = target; px = mx; py = my; }
    render();
    if (moving && !reduce.matches && !document.hidden) frame = requestAnimationFrame(tick);
    else last = 0;
  }
  function schedule() {
    if (reduce.matches) {
      if (frame) cancelAnimationFrame(frame);
      frame = 0; last = 0; position = target = px = py = mx = my = 0;
      render();
    } else if (!frame && !document.hidden) frame = requestAnimationFrame(tick);
  }
  function onScroll() { target = scrollPosition(); schedule(); }
  function resetPointer() { mx = my = 0; schedule(); }
  window.addEventListener("scroll", onScroll, { passive: true });
  window.addEventListener("resize", onScroll, { passive: true });
  window.addEventListener("pointermove", e => {
    if (!fine.matches || e.pointerType === "touch" || reduce.matches) return;
    mx = clamp(e.clientX / Math.max(1, window.innerWidth) * 2 - 1, -1, 1);
    my = clamp(e.clientY / Math.max(1, window.innerHeight) * 2 - 1, -1, 1);
    schedule();
  }, { passive: true });
  document.addEventListener("pointerleave", resetPointer);
  window.addEventListener("blur", resetPointer);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      if (frame) cancelAnimationFrame(frame);
      frame = 0; last = 0;
    } else onScroll();
  });
  if (reduce.addEventListener) reduce.addEventListener("change", onScroll);
  else if (reduce.addListener) reduce.addListener(onScroll);
  photos.forEach(img => {
    img.addEventListener("load", schedule);
    img.addEventListener("error", schedule);
  });
  position = target = scrollPosition();
  schedule();
})();
