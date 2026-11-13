"""The notes-mode script and style, added to the page only when the server runs with ``--notes`` (see notes.py).

DOM methods only (no innerHTML): note text and element text never become markup. It reads the page's TOKEN and S (screen state) when
they exist, and works without them, so it keeps working while the page itself is being redesigned.
"""

NOTES_SNIPPET = r"""
<style id="pn-style">
.pn-btn { position:fixed; right:16px; bottom:16px; z-index:99990; font:600 14px/1 system-ui,"Hiragino Sans",sans-serif; padding:10px 16px; background:#17140f; color:#f4f1ea; border:2px solid #f4f1ea; box-shadow:0 2px 10px rgba(0,0,0,.35); cursor:pointer; border-radius:0; }
.pn-btn:hover { background:#d9381e; }
.pn-btn.on { background:#d9381e; }
.pn-layer { position:fixed; inset:0; z-index:99980; pointer-events:none; }
.pn-pin { position:fixed; width:24px; height:24px; margin:-12px 0 0 -12px; border-radius:50% !important; background:#d9381e; color:#fff; border:2px solid #fff; font:700 12px/20px system-ui,sans-serif; text-align:center; padding:0; cursor:pointer; pointer-events:auto; box-shadow:0 1px 6px rgba(0,0,0,.4); }
.pn-pin.done { background:#6b655a; }
.pn-hover { position:fixed; z-index:99970; pointer-events:none; outline:2px dashed #d9381e; background:rgba(217,56,30,.10); }
.pn-banner { position:fixed; left:50%; top:12px; transform:translateX(-50%); z-index:99995; background:#17140f; color:#f4f1ea; padding:8px 18px; font:14px/1.4 system-ui,"Hiragino Sans",sans-serif; box-shadow:0 2px 10px rgba(0,0,0,.35); }
.pn-dialog { position:fixed; z-index:99996; width:340px; max-width:calc(100vw - 24px); background:#f4f1ea; color:#17140f; border:2px solid #17140f; padding:12px; font:13px/1.45 system-ui,"Hiragino Sans",sans-serif; box-shadow:0 6px 24px rgba(0,0,0,.4); }
.pn-dialog h4 { margin:0 0 6px; font:700 14px/1.2 system-ui,"Hiragino Sans",sans-serif; }
.pn-dialog .pn-el { color:#6b655a; overflow-wrap:anywhere; max-height:3.2em; overflow:hidden; margin-bottom:6px; }
.pn-dialog img { display:block; max-width:100%; max-height:120px; border:1px solid #17140f; margin:0 0 6px; background:#fff; }
.pn-dialog textarea { width:100%; min-height:72px; font:inherit; padding:6px; border:1px solid #17140f; background:#fff; color:#17140f; resize:vertical; box-sizing:border-box; }
.pn-dialog .pn-row { display:flex; gap:8px; margin-top:8px; }
.pn-dialog .pn-row .pn-sp { flex:1; }
.pn-dialog button { font:inherit; padding:4px 12px; background:transparent; color:#17140f; border:1px solid #17140f; cursor:pointer; border-radius:0; }
.pn-dialog button.pn-primary { background:#d9381e; border-color:#d9381e; color:#fff; }
.pn-dialog .pn-reply { margin-top:6px; padding:6px; background:#ebe6da; }
</style>
<script id="pn-script">
(function () {
  "use strict";
  const token = (typeof TOKEN !== "undefined") ? TOKEN : "";
  let notes = [], picking = false, hoverEl = null, dialog = null, version = null, reloadPending = false;
  const mk = (tag, props, ...kids) => {
    const e = document.createElement(tag);
    for (const k in (props || {})) { const v = props[k]; if (k === "class") e.className = v; else if (k === "text") e.textContent = v; else if (k.slice(0, 2) === "on") e.addEventListener(k.slice(2), v); else if (v != null && v !== false) e.setAttribute(k, v); }
    for (const kid of kids) if (kid != null) e.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
    return e;
  };
  const mine = (el) => !!(el && el.closest && el.closest(".pn-btn,.pn-layer,.pn-dialog,.pn-banner,.pn-hover"));
  async function call(method, url, body) {
    const r = await fetch(url, { method, headers: { "X-AnimeCheck-Token": token, "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
    if (!r.ok) throw new Error("HTTP " + r.status);
    return r.status === 204 ? null : r.json();
  }

  /* which screen are we on: a short, stable name plus detail */
  function screenKind() {
    try {
      const modal = document.getElementById("modal");
      if (modal && modal.classList.contains("open")) return "report";
      if (typeof S !== "undefined") { if (S.pickerOpen) return "picker"; if (S.cut) return "viewer"; return "empty"; }
    } catch (e) { /* page state not readable */ }
    return "page";
  }
  function screenName() {
    const kind = screenKind();
    try { if (typeof S !== "undefined" && S.cut && kind !== "picker") return kind + ":" + S.cut.cut_name + " frame " + S.frame + (typeof lang !== "undefined" ? " (" + lang + ")" : ""); } catch (e) { /* ignore */ }
    return kind + (typeof lang !== "undefined" ? " (" + lang + ")" : "");
  }

  /* a CSS path to the element that still works after the page redraws */
  function cssPath(el) {
    const parts = [];
    for (let n = el; n && n.nodeType === 1 && n !== document.documentElement && parts.length < 7; n = n.parentElement) {
      if (n.id && !n.id.startsWith("pn-")) { parts.unshift("#" + CSS.escape(n.id)); break; }
      let s = n.tagName.toLowerCase();
      const cls = [...n.classList].filter((c) => !c.startsWith("pn-") && c !== "sel" && c !== "on" && c !== "open").slice(0, 2);
      if (cls.length) s += "." + cls.map((c) => CSS.escape(c)).join(".");
      const same = n.parentElement ? [...n.parentElement.children].filter((c) => c.tagName === n.tagName) : [];
      if (same.length > 1) s += ":nth-of-type(" + (same.indexOf(n) + 1) + ")";
      parts.unshift(s);
    }
    return parts.join(" > ");
  }
  const visibleText = (el) => ((el.innerText || el.value || el.alt || el.title || "") + "").trim().replace(/\s+/g, " ").slice(0, 160);

  /* a picture of the element: the DOM drawn through an SVG foreignObject (no library, nothing leaves the page) */
  async function snapshot(el) {
    try {
      const r = el.getBoundingClientRect();
      const W = Math.max(40, Math.min(Math.ceil(r.width), 520)), H = Math.max(24, Math.min(Math.ceil(r.height), 320));
      let nodes = 0;
      const copy = (src) => {
        const c = src.cloneNode(false);
        if (src.nodeType !== 1) return c;
        if (++nodes > 600 || mine(src)) return document.createComment("");
        const cs = getComputedStyle(src);
        let css = "";
        for (const p of cs) css += p + ":" + cs.getPropertyValue(p) + ";";
        c.setAttribute("style", css);
        c.removeAttribute("id"); c.removeAttribute("class");
        for (const k of src.childNodes) c.append(copy(k));
        return c;
      };
      const clone = copy(el);
      clone.style.margin = "0"; clone.style.position = "static"; clone.style.width = Math.ceil(r.width) + "px"; clone.style.height = Math.ceil(r.height) + "px";
      const xml = new XMLSerializer().serializeToString(clone);
      const svg = '<svg xmlns="http://www.w3.org/2000/svg" width="' + W + '" height="' + H + '"><foreignObject x="0" y="0" width="' + W + '" height="' + H + '"><div xmlns="http://www.w3.org/1999/xhtml" style="width:' + W + 'px;height:' + H + 'px;overflow:hidden;background:#f4f1ea">' + xml + "</div></foreignObject></svg>";
      const img = new Image();
      await new Promise((ok, no) => { img.onload = ok; img.onerror = no; img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg); });
      const cv = mk("canvas", { width: W, height: H });
      cv.getContext("2d").drawImage(img, 0, 0);
      return cv.toDataURL("image/png");
    } catch (e) { return null; }
  }

  /* pins */
  let layer = null;
  function openCount() { return notes.filter((n) => n.status === "open").length; }
  function renderButton() { btn.textContent = "メモ" + (openCount() ? " (" + openCount() + ")" : ""); btn.classList.toggle("on", picking); }
  function renderPins() {
    layer.replaceChildren();
    const kind = screenKind();
    for (const n of notes) {
      if ((n.screen || "").split(/[:( ]/)[0] !== kind) continue;
      let el = null;
      try { el = document.querySelector(n.selector); } catch (e) { /* selector no longer valid */ }
      if (!el) continue;
      const r = el.getBoundingClientRect();
      if (!r.width && !r.height) continue;
      const x = Math.min(Math.max(r.left + 2, 12), innerWidth - 12), y = Math.min(Math.max(r.top + 2, 12), innerHeight - 12);
      const pin = mk("button", { type: "button", class: "pn-pin" + (n.status === "done" ? " done" : ""), title: n.note, text: String(n.id), onclick: (ev) => { ev.stopPropagation(); showNote(n, x, y); } });
      pin.style.left = x + "px"; pin.style.top = y + "px";
      layer.append(pin);
    }
  }

  /* dialogs */
  function closeDialog() { if (dialog) dialog.remove(); dialog = null; if (reloadPending) location.reload(); }
  function place(d, x, y) { document.body.append(d); const w = d.offsetWidth, h = d.offsetHeight; d.style.left = Math.max(8, Math.min(x + 12, innerWidth - w - 8)) + "px"; d.style.top = Math.max(8, Math.min(y + 12, innerHeight - h - 8)) + "px"; }
  function newNote(el, x, y, crop) {
    closeDialog();
    const ta = mk("textarea", { placeholder: "気づいたこと・直してほしいこと" });
    const save = mk("button", { type: "button", class: "pn-primary", text: "保存" });
    dialog = mk("div", { class: "pn-dialog" }, mk("h4", { text: "新しいメモ" }), mk("div", { class: "pn-el", text: cssPath(el) + (visibleText(el) ? ' 「' + visibleText(el) + '」' : "") }),
      crop ? mk("img", { src: crop, alt: "" }) : null, ta,
      mk("div", { class: "pn-row" }, save, mk("button", { type: "button", text: "キャンセル", onclick: closeDialog })));
    save.addEventListener("click", async () => {
      const text = ta.value.trim(); if (!text) { ta.focus(); return; }
      save.disabled = true;
      try {
        await call("POST", "/api/notes", { screen: screenName(), selector: cssPath(el), element_text: visibleText(el), note: text, crop, viewport: { w: innerWidth, h: innerHeight } });
        await refresh(); closeDialog();
      } catch (e) { save.disabled = false; alert("メモを保存できませんでした: " + e.message); }
    });
    place(dialog, x, y); ta.focus();
  }
  function showNote(n, x, y) {
    closeDialog();
    const ta = mk("textarea", {}); ta.value = n.note;
    const save = mk("button", { type: "button", class: "pn-primary", text: "保存" });
    const done = mk("button", { type: "button", text: n.status === "done" ? "未完了に戻す" : "完了にする" });
    dialog = mk("div", { class: "pn-dialog" }, mk("h4", { text: "メモ #" + n.id + (n.status === "done" ? "（完了）" : "") }), mk("div", { class: "pn-el", text: n.screen + " — " + n.selector }),
      n.crop ? mk("div", { class: "pn-el", text: "切り抜き: " + n.crop }) : null, ta, n.reply ? mk("div", { class: "pn-reply", text: "返信: " + n.reply }) : null,
      mk("div", { class: "pn-row" }, save, done, mk("span", { class: "pn-sp" }), mk("button", { type: "button", text: "削除", onclick: async () => { if (!confirm("このメモを削除しますか？")) return; await call("DELETE", "/api/notes/" + n.id); await refresh(); closeDialog(); } }), mk("button", { type: "button", text: "閉じる", onclick: closeDialog })));
    save.addEventListener("click", async () => { const t = ta.value.trim(); if (!t) return; await call("PUT", "/api/notes/" + n.id, { note: t }); await refresh(); closeDialog(); });
    done.addEventListener("click", async () => { await call("PUT", "/api/notes/" + n.id, { status: n.status === "done" ? "open" : "done" }); await refresh(); closeDialog(); });
    place(dialog, x, y);
  }

  /* pick mode */
  const hoverBox = mk("div", { class: "pn-hover" }); hoverBox.hidden = true;
  const banner = mk("div", { class: "pn-banner", text: "メモしたい場所をクリック（Escで中止）" }); banner.hidden = true;
  function setPicking(on) { picking = on; banner.hidden = !on; hoverBox.hidden = !on; document.documentElement.style.cursor = on ? "crosshair" : ""; renderButton(); }
  document.addEventListener("mousemove", (ev) => {
    if (!picking) return;
    const el = document.elementFromPoint(ev.clientX, ev.clientY);
    if (!el || mine(el)) { hoverBox.hidden = true; hoverEl = null; return; }
    hoverEl = el; const r = el.getBoundingClientRect();
    Object.assign(hoverBox.style, { left: r.left + "px", top: r.top + "px", width: r.width + "px", height: r.height + "px" }); hoverBox.hidden = false;
  }, true);
  document.addEventListener("click", async (ev) => {
    if (!picking || mine(ev.target)) return;
    ev.preventDefault(); ev.stopPropagation();
    const el = hoverEl || ev.target, x = ev.clientX, y = ev.clientY;
    setPicking(false); hoverBox.hidden = true;
    const crop = await snapshot(el);  // taken before the dialog opens, so the dialog never shows up in it
    newNote(el, x, y, crop);
  }, true);
  document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") { if (picking) setPicking(false); else if (dialog) closeDialog(); } }, true);

  const btn = mk("button", { type: "button", class: "pn-btn", onclick: () => { closeDialog(); setPicking(!picking); } });
  layer = mk("div", { class: "pn-layer" });
  document.body.append(layer, hoverBox, banner, btn);
  async function refresh() { try { notes = (await call("GET", "/api/notes")).notes; } catch (e) { notes = []; } renderButton(); renderPins(); }
  refresh();
  setInterval(renderPins, 500);
  addEventListener("resize", renderPins);

  /* live reload: when any UI file changes, refresh (after an open note dialog is closed, so typing is never lost) */
  async function poll() {
    try {
      const v = (await call("GET", "/api/ui-version")).version;
      if (version === null) version = v;
      else if (v !== version) { if (dialog) reloadPending = true; else location.reload(); }
    } catch (e) { /* server restarting */ }
  }
  setInterval(poll, 1000); poll();
})();
</script>
"""
