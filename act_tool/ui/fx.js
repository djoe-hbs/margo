// Margo – motion, depth and sound. Everything here is decoration: the app works the same without it.
// Off when Windows' "Animation effects" are off, or with Settings > Animations > Calm.
const FX = (() => {
  const osCalm = window.matchMedia("(prefers-reduced-motion: reduce)");
  let motionOn = true, soundOn = true;
  const calm = () => !motionOn || osCalm.matches;
  const root = document.documentElement;
  const now = () => performance.now();
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

  function setMotion(on) { motionOn = on !== false; root.classList.toggle("calm", calm()); }
  osCalm.addEventListener?.("change", () => setMotion(motionOn));

  /* ---------------------------------------------------------- sound: small synthesised notes, no files */
  let ac = null, out = null, last = 0;
  function audio() {
    if (!ac) {
      const C = window.AudioContext || window.webkitAudioContext;
      if (!C) return null;
      ac = new C();
      out = ac.createGain(); out.gain.value = 0.16;
      const soft = ac.createBiquadFilter(); soft.type = "lowpass"; soft.frequency.value = 5200;
      out.connect(soft); soft.connect(ac.destination);
    }
    if (ac.state === "suspended") ac.resume().catch(() => {});
    return ac;
  }
  function note(f, { at = 0, len = 0.09, to = f, type = "sine", vol = 1 } = {}) {
    const t = ac.currentTime + at, o = ac.createOscillator(), g = ac.createGain();
    o.type = type; o.frequency.setValueAtTime(f, t); o.frequency.exponentialRampToValueAtTime(Math.max(30, to), t + len);
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(vol, t + 0.006); g.gain.exponentialRampToValueAtTime(0.0001, t + len);
    o.connect(g); g.connect(out); o.start(t); o.stop(t + len + 0.02);
  }
  const SOUNDS = {
    tick: () => note(1500, { len: 0.03, to: 1100, vol: 0.35 }),
    on: () => { note(420, { len: 0.08, to: 700, vol: 0.7 }); note(880, { at: 0.05, len: 0.07, vol: 0.35 }); },
    off: () => note(520, { len: 0.1, to: 280, vol: 0.6 }),
    open: () => note(380, { len: 0.12, to: 640, vol: 0.4 }),
    close: () => note(560, { len: 0.1, to: 340, vol: 0.35 }),
    accept: () => { note(660, { len: 0.1, vol: 0.7 }); note(990, { at: 0.07, len: 0.16, vol: 0.6 }); },
    reject: () => { note(240, { len: 0.14, to: 130, type: "triangle", vol: 1 }); },
    save: () => { note(520, { len: 0.07, vol: 0.5 }); note(780, { at: 0.06, len: 0.08, vol: 0.5 }); note(1040, { at: 0.12, len: 0.14, vol: 0.4 }); },
    run: () => note(220, { len: 0.28, to: 660, vol: 0.6 }),
    done: () => [523, 659, 784, 1047].forEach((f, i) => note(f, { at: i * 0.085, len: 0.26, vol: 0.55 })),
    error: () => { note(300, { len: 0.12, type: "triangle" }); note(225, { at: 0.12, len: 0.2, type: "triangle" }); },
  };
  function play(name) {
    if (!soundOn || (name === "tick" && now() - last < 45)) return;
    last = now();
    try { if (audio()) SOUNDS[name]?.(); } catch { /* sound is optional */ }
  }
  let hum = null;
  function humStart(ms) {                       // rising tone while a button is held
    if (!soundOn) return;
    try {
      if (!audio()) return;
      const o = ac.createOscillator(), g = ac.createGain(), t = ac.currentTime;
      o.type = "triangle"; o.frequency.setValueAtTime(130, t); o.frequency.exponentialRampToValueAtTime(420, t + ms / 1000);
      g.gain.setValueAtTime(0.0001, t); g.gain.linearRampToValueAtTime(0.3, t + ms / 1000);
      o.connect(g); g.connect(out); o.start(); hum = { o, g };
    } catch { hum = null; }
  }
  function humStop() {
    if (!hum) return;
    try { const t = ac.currentTime; hum.g.gain.cancelScheduledValues(t); hum.g.gain.setTargetAtTime(0.0001, t, 0.03); hum.o.stop(t + 0.15); } catch { /* already stopped */ }
    hum = null;
  }

  /* ---------------------------------------------------------- pointer: magnetic buttons, tilt, light */
  const px = { x: 0, y: 0 };
  let keys = false;                               // the last action came from the keyboard: cards then change without moving
  let frame = 0, magnets = [], tilted = null;
  function follow(e) {
    px.x = e.clientX; px.y = e.clientY;
    if (!frame) frame = requestAnimationFrame(pointerFrame);
  }
  function pointerFrame() {
    frame = 0;
    if (calm()) return;
    for (const el of magnets) {
      const r = el.getBoundingClientRect();
      if (!r.width) continue;
      const pull = el._pull || [0, 0];          // the box without its current shift
      const cx = r.left - pull[0] + r.width / 2, cy = r.top - pull[1] + r.height / 2;
      const dx = px.x - cx, dy = px.y - cy, reach = 26;
      const near = !el.disabled && !el.matches(".holding") && Math.abs(dx) < r.width / 2 + reach && Math.abs(dy) < r.height / 2 + reach;
      const t = near ? [clamp(dx * 0.12, -9, 9), clamp(dy * 0.22, -6, 6)] : [0, 0];
      if (t[0] !== pull[0] || t[1] !== pull[1]) { el._pull = t; el.style.translate = near ? `${t[0].toFixed(1)}px ${t[1].toFixed(1)}px` : ""; }
      if (near) { el.style.setProperty("--mx", `${clamp(px.x - r.left, 0, r.width)}px`); el.style.setProperty("--my", `${clamp(px.y - r.top, 0, r.height)}px`); }
    }
    const el = document.elementFromPoint(px.x, px.y)?.closest?.("[data-tilt]") || null;
    if (tilted && tilted !== el) { tilted.style.removeProperty("--rx"); tilted.style.removeProperty("--ry"); }
    tilted = el;
    if (el) {
      const r = el.getBoundingClientRect(), x = (px.x - r.left) / r.width, y = (px.y - r.top) / r.height, k = +el.dataset.tilt || 8;
      el.style.setProperty("--ry", `${((x - 0.5) * 2 * k).toFixed(1)}deg`); el.style.setProperty("--rx", `${((0.5 - y) * 2 * k).toFixed(1)}deg`);
      el.style.setProperty("--mx", `${(x * 100).toFixed(0)}%`); el.style.setProperty("--my", `${(y * 100).toFixed(0)}%`);
    }
  }

  /* menus and dialogs grow out of the spot that opened them */
  function origin(el, from) {
    const r = el.getBoundingClientRect(), s = from?.getBoundingClientRect?.();
    const x = s ? s.left + s.width / 2 : px.x, y = s ? s.top + s.height / 2 : px.y;
    el.style.transformOrigin = x || y ? `${(x - r.left).toFixed(0)}px ${(y - r.top).toFixed(0)}px` : "";
  }

  /* ---------------------------------------------------------- hold to confirm */
  // The fill follows a timer, not an animation, so it works in calm mode too. The keyboard works the same way (hold Space
  // or Enter). A click without a press (screen readers) goes to onTap, which must ask in another way.
  function hold(btn, { ms = 900, onHold, onTap, onShort }) {
    let t0 = 0, raf = 0, timer = 0, held = false;
    const set = (p) => btn.style.setProperty("--p", p.toFixed(3));
    const step = () => {
      set(clamp((now() - t0) / ms, 0, 1));
      raf = requestAnimationFrame(step);
    };
    const full = () => {
      if (!t0) return;
      held = true; stop(true);
      btn.classList.add("held"); setTimeout(() => btn.classList.remove("held"), 450);
      onHold();
    };
    const start = () => { if (btn.disabled || t0) return; t0 = now(); held = false; btn.classList.add("holding"); humStart(ms); raf = requestAnimationFrame(step); timer = setTimeout(full, ms); };
    const stop = (done) => {
      if (!t0) return;
      const short = !done;
      cancelAnimationFrame(raf); clearTimeout(timer); t0 = 0; humStop(); btn.classList.remove("holding"); set(0);
      if (short) { btn.classList.remove("nudge"); void btn.offsetWidth; btn.classList.add("nudge"); onShort?.(); }
    };
    btn.classList.add("hold");
    btn.addEventListener("pointerdown", (e) => { if (e.button === 0) { try { btn.setPointerCapture(e.pointerId); } catch { /* synthetic */ } start(); } });
    ["pointerup", "pointercancel", "blur"].forEach((n) => btn.addEventListener(n, () => stop(false)));
    btn.addEventListener("keydown", (e) => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); if (!e.repeat) start(); } else if (e.key === "Escape") stop(false); });
    btn.addEventListener("keyup", (e) => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); stop(false); } });
    btn.addEventListener("click", (e) => { if (e.detail === 0 && !held) onTap?.(); held = false; });
  }

  /* ---------------------------------------------------------- own drop-down lists, on top of the real <select> */
  function dropdown(sel) {
    const b = document.createElement("button");
    b.type = "button"; b.className = "dd"; b.setAttribute("aria-haspopup", "listbox"); b.setAttribute("aria-expanded", "false");
    sel.after(b); sel.classList.add("dd-src"); sel.tabIndex = -1;
    let menu = null, at = 0;
    const label = () => { const o = sel.selectedOptions[0]; b.innerHTML = `<span></span><svg viewBox="0 0 24 24"><path d="m7 10 5 5 5-5"/></svg>`; b.firstChild.textContent = b.title = o ? o.textContent.trim() : ""; b.disabled = sel.disabled || !sel.options.length; };
    const close = (back) => { if (!menu) return; const m = menu; menu = null; b.setAttribute("aria-expanded", "false"); m.classList.add("bye"); setTimeout(() => m.remove(), calm() ? 0 : 130); if (back) b.focus(); };
    const mark = () => menu && [...menu.children].forEach((c, i) => { c.classList.toggle("at", i === at); if (i === at) c.scrollIntoView({ block: "nearest" }); });
    const pick = (i) => { close(true); if (i !== sel.selectedIndex) { sel.selectedIndex = i; label(); play("tick"); sel.dispatchEvent(new Event("change", { bubbles: true })); } };
    const open = () => {
      if (menu || b.disabled) return;
      menu = document.createElement("div"); menu.className = "menu dd-menu"; menu.setAttribute("role", "listbox");
      [...sel.options].forEach((o, i) => {
        const x = document.createElement("button"); x.type = "button"; x.textContent = o.textContent; x.setAttribute("role", "option"); x.setAttribute("aria-selected", o.selected);
        x.style.setProperty("--i", Math.min(i, 8)); x.tabIndex = -1; x.onpointerdown = (e) => e.preventDefault(); x.onclick = () => pick(i); x.onpointermove = () => { at = i; mark(); };
        menu.append(x);
      });
      document.body.append(menu);
      const r = b.getBoundingClientRect(), h = Math.min(menu.offsetHeight, 320), below = r.bottom + h + 12 < innerHeight;
      menu.style.minWidth = `${Math.max(r.width, 180)}px`; menu.style.maxHeight = "320px";
      menu.style.left = `${clamp(r.left, 8, Math.max(8, innerWidth - Math.max(menu.offsetWidth, r.width) - 8))}px`;
      menu.style.top = `${below ? r.bottom + 6 : Math.max(8, r.top - h - 6)}px`;
      origin(menu, b); b.setAttribute("aria-expanded", "true"); at = Math.max(0, sel.selectedIndex); mark(); play("open");
    };
    b.onclick = (e) => { e.stopPropagation(); menu ? close() : open(); };
    b.onkeydown = (e) => {
      if (!menu) { if (["ArrowDown", "ArrowUp"].includes(e.key)) { e.preventDefault(); open(); } return; }
      e.stopPropagation();
      if (e.key === "Escape") { e.preventDefault(); close(true); }
      else if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(at); }
      else if (e.key === "Tab") close();
      else {
        const n = sel.options.length, to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: n - 1 }[e.key];
        if (to !== undefined) { e.preventDefault(); at = (to + n) % n; mark(); }
        else if (e.key.length === 1) { const i = [...sel.options].findIndex((o) => o.textContent.trim().toLowerCase().startsWith(e.key.toLowerCase())); if (i >= 0) { at = i; mark(); } }
      }
    };
    document.addEventListener("click", () => close()); window.addEventListener("resize", () => close()); b.addEventListener("blur", () => setTimeout(() => close(), 120));
    new MutationObserver(label).observe(sel, { childList: true, subtree: true, attributes: true });
    sel.addEventListener("change", label); sel.focus = () => b.focus();
    label();
  }

  /* ---------------------------------------------------------- moving things */
  // the Apply button opens into the progress bar, and the bar closes back into the button
  function morph(from, to) {
    if (calm() || !from || !to.animate) return;
    const b = to.getBoundingClientRect();
    if (!b.width || !from.width) return;
    const ins = `inset(${Math.max(0, from.top - b.top)}px ${Math.max(0, b.right - from.right)}px ${Math.max(0, b.bottom - from.bottom)}px ${Math.max(0, from.left - b.left)}px round 14px)`;
    to.animate([{ clipPath: ins }, { clipPath: "inset(-6px -6px -6px -6px round 14px)" }], { duration: 320, easing: "cubic-bezier(.3,1.2,.3,1)" });
  }
  // a reviewed card shrinks into its counter
  function fly(card, target, cls) {
    if (calm() || keys || !card?.animate || !target) return;
    const a = card.getBoundingClientRect(), z = target.getBoundingClientRect();
    if (!a.width || a.bottom < 0 || a.top > innerHeight) return;
    const g = card.cloneNode(true);
    g.className += ` flyer ${cls}`; g.removeAttribute("data-id"); g.setAttribute("aria-hidden", "true");
    Object.assign(g.style, { left: `${a.left}px`, top: `${a.top}px`, width: `${a.width}px`, height: `${a.height}px` });
    document.body.append(g);
    const dx = z.left + z.width / 2 - a.left - a.width / 2, dy = z.top + z.height / 2 - a.top - a.height / 2;
    g.animate([{ transform: "none", opacity: 1 }, { transform: "scale(.94) rotate(-1deg)", opacity: 1, offset: 0.22 },
      { transform: `translate(${dx}px, ${dy}px) scale(.08)`, opacity: 0.25 }], { duration: 300, easing: "cubic-bezier(.5,0,.3,1)" }).onfinish = () => { g.remove(); bump(target); };
    setTimeout(() => g.remove(), 900);
  }
  function bump(el) { if (calm()) return; el.classList.remove("gulp"); void el.offsetWidth; el.classList.add("gulp"); }
  // run change(), then slide what moved from its old place
  function flip(box, sel, change) {
    if (calm() || keys) return change();
    const view = box.getBoundingClientRect(), was = new Map();
    for (const el of box.querySelectorAll(sel)) { const r = el.getBoundingClientRect(); if (r.top > view.bottom + 260) break; if (r.bottom > view.top - 60) was.set(el, r.top); }
    change();
    let i = 0;
    for (const [el, top] of was) {
      if (!el.isConnected) continue;
      const d = top - el.getBoundingClientRect().top;
      if (Math.abs(d) > 1) el.animate([{ transform: `translateY(${d}px)` }, { transform: "none" }], { duration: 240, delay: Math.min(i++, 6) * 10, easing: "cubic-bezier(.2,1.25,.35,1)", fill: "backwards" });
    }
  }
  // light and dark: a circle that opens from the button
  function reveal(change) {
    if (calm() || !document.startViewTransition || !(px.x || px.y)) return change();
    const x = px.x, y = px.y, r = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
    root.classList.add("vt");
    const t = document.startViewTransition(change);
    t.ready.then(() => root.animate({ clipPath: [`circle(0 at ${x}px ${y}px)`, `circle(${r}px at ${x}px ${y}px)`] }, { duration: 520, easing: "cubic-bezier(.4,0,.2,1)", pseudoElement: "::view-transition-new(root)" })).catch(() => {});
    t.finished.finally(() => root.classList.remove("vt"));
  }

  /* ---------------------------------------------------------- help text of buttons (data-tip) */
  function tips() {
    const tip = document.createElement("div");
    tip.className = "tip"; tip.setAttribute("aria-hidden", "true"); document.body.append(tip);
    let on = null, timer = 0, top = 0;
    const hide = () => { clearTimeout(timer); on = null; tip.classList.remove("on"); };
    function show(el) {
      if (el === on) return;
      hide(); on = el;
      timer = setTimeout(() => {
        if (!el.isConnected || !el.offsetParent) return hide();
        tip.textContent = el.dataset.tip;
        const r = el.getBoundingClientRect(), w = tip.offsetWidth, h = tip.offsetHeight;
        top = r.top;
        const below = r.bottom + 9 + h <= innerHeight - 8;
        tip.style.left = `${clamp(r.left + r.width / 2 - w / 2, 8, Math.max(8, innerWidth - w - 8))}px`;
        tip.style.top = `${below ? r.bottom + 9 : Math.max(8, r.top - 9 - h)}px`;
        tip.classList.add("on");
      }, 350);
    }
    document.addEventListener("pointerover", (e) => { const el = e.target.closest?.("[data-tip]"); if (el) show(el); else if (on) hide(); });
    document.documentElement.addEventListener("pointerleave", hide);
    document.addEventListener("focusin", (e) => { if (e.target.matches?.("[data-tip]:focus-visible")) show(e.target); });
    for (const ev of ["focusout", "pointerdown", "keydown"]) document.addEventListener(ev, hide, { capture: true, passive: true });
    document.addEventListener("scroll", (e) => { if (on && tip.classList.contains("on") && e.target.contains?.(on) && Math.abs(on.getBoundingClientRect().top - top) > 3) hide(); }, { capture: true, passive: true });   // only when the button itself moved
    window.addEventListener("blur", hide); window.addEventListener("resize", hide);
  }

  /* ---------------------------------------------------------- wiring */
  function init({ motion, sound } = {}) {
    soundOn = sound !== false; setMotion(motion);
    document.querySelectorAll("select").forEach((s) => { if (["doc", "profile"].includes(s.id)) dropdown(s); });
    magnets = [...document.querySelectorAll("[data-magnet]")];
    tips();
    window.addEventListener("pointermove", follow, { passive: true });
    window.addEventListener("keydown", () => (keys = true), true); window.addEventListener("pointerdown", () => (keys = false), true);
    window.addEventListener("pointerdown", (e) => { px.x = e.clientX; px.y = e.clientY; }, { passive: true, capture: true });
    document.addEventListener("change", (e) => {
      if (!e.target.matches?.(".switch input")) return;
      play(e.target.checked ? "on" : "off");
      const s = e.target.parentElement; s.classList.remove("go"); void s.offsetWidth; s.classList.add("go");
    });
    document.addEventListener("click", (e) => { if (e.isTrusted && e.target.closest?.("button.chip, .tabs button, .segmented button, .stat, .nav-item, .nav-kid, .ghead, .info-btn, #modeFilters button")) play("tick"); });
  }
  return { init, play, calm, hold, origin, morph, fly, flip, bump, reveal, setMotion, setSound: (on) => { soundOn = on !== false; if (soundOn) play("on"); }, get sound() { return soundOn; }, get motion() { return motionOn; } };
})();
