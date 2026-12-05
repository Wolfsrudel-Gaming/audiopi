/* Soundpi – gemeinsame Bildschirmtastatur (deutsche Belegung). Ohne Abhängigkeiten.
 *
 *   const text = await window.osk.open({ title: "WLAN-Passwort", value: "", password: true, layout: "text" });
 *   // text === null  ->  abgebrochen
 *
 * Hängt ihr eigenes CSS selbst an. Farben kommen aus den CSS-Variablen der Seite
 * (--bg, --text, --accent …) mit dunklen Ersatzwerten.
 */
(function () {
  "use strict";

  const CSS = `
.osk { position: fixed; inset: 0; z-index: 1000; display: flex; flex-direction: column;
  background: var(--bg, #0b0f14); color: var(--text, #f1f5f9);
  font-family: "Inter", system-ui, "Noto Sans", "DejaVu Sans", sans-serif;
  user-select: none; -webkit-user-select: none; touch-action: manipulation; }
.osk * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
.osk-top { flex: 1; min-height: 0; display: flex; flex-direction: column; justify-content: center;
  gap: 8px; padding: 8px 16px; }
.osk-title { font-size: 20px; font-weight: 600; color: var(--muted, #94a3b8);
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.osk-field { display: flex; gap: 8px; align-items: stretch; }
.osk-value { flex: 1; min-width: 0; height: 64px; padding: 0 18px; border-radius: 14px;
  border: 2px solid var(--accent, #5eead4); background: var(--panel, rgba(255,255,255,.06));
  font-size: 30px; line-height: 60px; white-space: pre; overflow: hidden; direction: rtl; text-align: left; }
.osk-value .osk-inner { display: inline-block; direction: ltr; white-space: pre; }
.osk-value .osk-caret { display: inline-block; width: 2px; height: 34px; vertical-align: middle;
  background: var(--accent, #5eead4); margin-left: 2px; }
.osk-value .osk-hint { color: var(--muted, #94a3b8); }
.osk-field .osk-key.osk-show { flex: 0 0 170px; height: 64px; }
.osk-keys { flex: none; display: flex; flex-direction: column; gap: 6px; padding: 0 8px 8px; }
.osk-row { display: flex; gap: 6px; justify-content: center; }
.osk-key { flex: 1 1 0; min-width: 0; height: 66px; border: 0; border-radius: 12px; padding: 0;
  background: var(--panel-2, rgba(255,255,255,.1)); color: inherit; font: inherit;
  font-size: 28px; font-weight: 500; cursor: pointer; display: flex; align-items: center; justify-content: center; }
.osk-key:active { background: var(--accent, #5eead4); color: var(--accent-ink, #042f2e); }
.osk-key.fn { flex-grow: 1.6; font-size: 20px; font-weight: 600; background: var(--panel, rgba(255,255,255,.06));
  border: 1px solid var(--line, rgba(255,255,255,.1)); }
.osk-key.space { flex-grow: 4.5; }
.osk-key.on { background: var(--accent, #5eead4); color: var(--accent-ink, #042f2e); }
.osk-key.ok { flex-grow: 2.2; background: var(--accent, #5eead4); color: var(--accent-ink, #042f2e); border: 0; }
.osk-key.cancel { flex-grow: 2.2; }
.osk-key svg { width: 30px; height: 30px; fill: currentColor; }
.osk.num .osk-keys { align-self: center; width: 560px; }
.osk.num .osk-key { height: 84px; font-size: 34px; }
.osk.num .osk-key.fn { flex-grow: 1; font-size: 22px; }
`;

  const BACKSPACE = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M22 3H7c-.69 0-1.23.35-1.59.88L0 12l5.41 8.11c.36.53.9.89 1.59.89h15c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zm-3 12.59L17.59 17 14 13.41 10.41 17 9 15.59 12.59 12 9 8.41 10.41 7 14 10.59 17.59 7 19 8.41 15.41 12 19 15.59z"/></svg>';

  // Sondertasten: {shift} {back} {sym} {abc} {space} {cancel} {ok}
  const LAYERS = {
    text: [
      "1 2 3 4 5 6 7 8 9 0",
      "q w e r t z u i o p ü",
      "a s d f g h j k l ö ä",
      "{shift} y x c v b n m ß {back}",
      "{sym} , {space} . - {cancel} {ok}",
    ],
    sym: [
      "1 2 3 4 5 6 7 8 9 0",
      "! \" § $ % & / ( ) = ?",
      "@ # € + * ~ ' : ; _ \\",
      "< > [ ] { } | ^ ° {back}",
      "{abc} , {space} . - {cancel} {ok}",
    ],
    num: [
      "1 2 3",
      "4 5 6",
      "7 8 9",
      ", 0 . {back}",
      "- {cancel} {ok}",
    ],
  };
  const FN_LABEL = { shift: "⇧", sym: "?123", abc: "ABC", space: "Leerzeichen", cancel: "Abbrechen", ok: "OK" };

  let styleAdded = false;
  let current = null;           // offene Tastatur: {root, finish}

  function addStyle() {
    if (styleAdded) return;
    const el = document.createElement("style");
    el.dataset.osk = "1";
    el.textContent = CSS;
    document.head.appendChild(el);
    styleAdded = true;
  }

  function open(options) {
    const opts = Object.assign({ title: "", value: "", password: false, layout: "text", max: 200 }, options || {});
    addStyle();
    if (current) current.finish(null);

    return new Promise((resolve) => {
      const numeric = opts.layout === "num";
      let value = String(opts.value ?? "");
      let layer = numeric ? "num" : "text";
      let shift = 0;            // 0 = klein, 1 = nächster Buchstabe groß, 2 = Feststellen
      let visible = !opts.password;

      const root = document.createElement("div");
      root.className = "osk" + (numeric ? " num" : "");
      root.setAttribute("role", "dialog");
      root.setAttribute("aria-label", opts.title || "Tastatur");
      root.innerHTML = `<div class="osk-top"><div class="osk-title"></div>
        <div class="osk-field"><div class="osk-value" aria-live="off"></div></div></div>
        <div class="osk-keys"></div>`;
      root.querySelector(".osk-title").textContent = opts.title || "";
      const valueEl = root.querySelector(".osk-value");
      const keysEl = root.querySelector(".osk-keys");
      let showBtn = null;
      if (opts.password) {
        showBtn = document.createElement("button");
        showBtn.type = "button";
        showBtn.className = "osk-key fn osk-show";
        showBtn.dataset.fn = "show";
        root.querySelector(".osk-field").appendChild(showBtn);
      }

      function paintValue() {
        const shown = visible ? value : "•".repeat(value.length);
        valueEl.textContent = "";
        const span = document.createElement("span");
        span.textContent = shown;
        const caret = document.createElement("i");
        caret.className = "osk-caret";
        const inner = document.createElement("span");
        inner.className = "osk-inner";
        inner.append(span, caret);
        valueEl.append(inner);
        if (showBtn) {
          showBtn.textContent = visible ? "Verbergen" : "Anzeigen";
          showBtn.classList.toggle("on", visible);
        }
      }

      function paintKeys() {
        keysEl.textContent = "";
        for (const line of LAYERS[layer]) {
          const row = document.createElement("div");
          row.className = "osk-row";
          for (const token of line.split(" ")) {
            const b = document.createElement("button");
            b.type = "button";
            b.className = "osk-key";
            const fn = /^\{(\w+)\}$/.exec(token);
            if (fn) {
              b.dataset.fn = fn[1];
              b.classList.add("fn", fn[1]);
              if (fn[1] === "back") { b.innerHTML = BACKSPACE; b.setAttribute("aria-label", "Löschen"); }
              else b.textContent = FN_LABEL[fn[1]];
              if (fn[1] === "shift") {
                b.setAttribute("aria-label", "Umschalt");
                b.classList.toggle("on", shift > 0);
                if (shift === 2) b.textContent = "⇪";
              }
            } else {
              const ch = layer === "text" && shift ? upper(token) : token;
              b.dataset.ch = ch;
              b.textContent = ch;
            }
            row.appendChild(b);
          }
          keysEl.appendChild(row);
        }
      }

      function upper(ch) { return ch === "ß" ? "ẞ" : ch.toLocaleUpperCase("de-DE"); }

      function type(ch) {
        if (value.length >= opts.max) return;
        value += ch;
        if (shift === 1) { shift = 0; paintKeys(); }
        paintValue();
      }

      function press(b) {
        if (b.dataset.ch !== undefined) { type(b.dataset.ch); return; }
        switch (b.dataset.fn) {
          case "back": value = [...value].slice(0, -1).join(""); paintValue(); break;
          case "space": type(" "); break;
          case "shift": shift = (shift + 1) % 3; paintKeys(); break;
          case "sym": layer = "sym"; paintKeys(); break;
          case "abc": layer = "text"; paintKeys(); break;
          case "show": visible = !visible; paintValue(); break;
          case "cancel": finish(null); break;
          case "ok": finish(value); break;
        }
      }

      // pointerdown statt click: reagiert sofort und verschluckt keine schnellen Tipps
      function onPointer(e) {
        const b = e.target.closest(".osk-key");
        e.preventDefault();
        if (b) press(b);
      }
      // Echte Tastatur (zum Testen am Rechner)
      function onKey(e) {
        if (e.key === "Enter") finish(value);
        else if (e.key === "Escape") finish(null);
        else if (e.key === "Backspace") { value = [...value].slice(0, -1).join(""); paintValue(); }
        else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey) { if (value.length < opts.max) { value += e.key; paintValue(); } }
        else return;
        e.preventDefault();
        e.stopPropagation();
      }

      function finish(result) {
        if (!current || current.root !== root) return;
        current = null;
        root.removeEventListener("pointerdown", onPointer);
        document.removeEventListener("keydown", onKey, true);
        root.remove();
        resolve(result);
      }

      root.addEventListener("pointerdown", onPointer);
      document.addEventListener("keydown", onKey, true);
      current = { root, finish };
      paintValue();
      paintKeys();
      document.body.appendChild(root);
    });
  }

  function close() { if (current) current.finish(null); }

  window.osk = { open, close, get isOpen() { return !!current; } };
})();
