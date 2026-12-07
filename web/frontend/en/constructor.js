/* Английский конструктор: только превью (без покупки). Работает с теми же /api/templates и /api/preview,
 * что и русский app.js, но отдельным небольшим файлом: заказ, промокоды и оплата здесь не нужны.
 * В API уходят русские имена цветов (контракт API), подписи для людей английские. */
(function () {
  "use strict";

  var COLOR_LABEL = { "Черный": "Black", "Белый": "White", "Красный": "Red", "Желтый": "Yellow", "Синий": "Blue", "Зеленый": "Green" };
  var FONT_CSS = {
    "Golos Text": "'Golos Text', sans-serif", "Tenor Sans": "'Tenor Sans', serif",
    "Fira Sans Cond": "'Fira Sans Condensed', sans-serif", "PT Sans Narrow": "'PT Sans Narrow', sans-serif",
    "Caveat": "'Caveat', cursive"
  };
  var FONT_WEIGHT = { "Golos Text": 700, "Fira Sans Cond": 800, "PT Sans Narrow": 700, "Tenor Sans": 400, "Caveat": 700 };
  var FONT_NOTE = {
    "Golos Text": "universal, for any text",
    "Fira Sans Cond": "narrow and bold: long lines, readable from afar",
    "PT Sans Narrow": "narrow and dense: many characters per line",
    "Tenor Sans": "thin and strict: for reading up close",
    "Caveat": "handwritten: greetings, personal notes"
  };
  var MIN_MM = 100, MAX_MM = 3000;

  var $ = function (id) { return document.getElementById(id); };
  var el = {
    sizeGrid: $("size-grid"), bg: $("bg-swatches"), tx: $("text-swatches"), lines: $("text-lines"),
    add: $("add-line-btn"), fonts: $("font-list"), img: $("preview-img"), ph: $("preview-placeholder"),
    loader: $("preview-loader"), meta: $("preview-meta"), w: $("custom-w"), h: $("custom-h"), hint: $("custom-size-hint")
  };
  var state = { size: null, bg: null, text: null, font: null, lines: ["", ""], maxLines: 6, names: [], customW: null, customH: null };
  var seq = 0, timer = null, retry = null;

  function esc(s) { return String(s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function metres(mm) { return (mm / 1000).toFixed(mm % 1000 === 0 ? 0 : 1); }

  function renderSizes(sizes) {
    el.sizeGrid.innerHTML = "";
    sizes.forEach(function (s, i) {
      var b = document.createElement("button");
      b.className = "size-btn" + (i === 0 ? " active" : "");
      b.dataset.size = s.key;
      b.innerHTML = '<span class="size-key">' + esc(s.label.replace(" м", " m")) + '</span><span class="size-desc">' +
        esc(metres(s.width_mm) + "×" + metres(s.height_mm) + " m") + "</span>";
      el.sizeGrid.appendChild(b);
    });
    if (sizes.length) state.size = sizes[0].key;
  }

  function renderColors(colors) {
    state.names = colors.map(function (c) { return c.name; });
    [el.bg, el.tx].forEach(function (box, ci) {
      box.innerHTML = "";
      var def = ci === 0 ? 0 : Math.min(1, colors.length - 1);
      colors.forEach(function (c, i) {
        var b = document.createElement("button");
        b.className = "swatch" + (i === def ? " active" : "");
        b.dataset.color = c.name;
        b.title = COLOR_LABEL[c.name] || c.name;
        b.setAttribute("aria-label", b.title);
        b.style.background = "rgb(" + c.rgb.join(",") + ")";
        if (c.name === "Белый") b.style.borderColor = "var(--border)";
        var bright = (c.rgb[0] * 299 + c.rgb[1] * 587 + c.rgb[2] * 114) / 1000;
        b.innerHTML = '<span class="swatch-check" style="color:' + (bright > 128 ? "#1a1a1a" : "#fff") + '">✓</span>';
        box.appendChild(b);
      });
      state[ci === 0 ? "bg" : "text"] = colors[def].name;
    });
  }

  function renderFonts(fonts) {
    el.fonts.innerHTML = "";
    fonts.forEach(function (name, i) {
      var b = document.createElement("button");
      b.className = "font-btn" + (i === 0 ? " active" : "");
      b.dataset.font = name;
      b.innerHTML = '<span class="font-name">' + esc(name) + '<small class="font-note">' + esc(FONT_NOTE[name] || "") + "</small></span>" +
        '<span class="font-sample" style="font-family:' + (FONT_CSS[name] || "sans-serif") + ";font-weight:" + (FONT_WEIGHT[name] || 400) + '">Sale 123-45-67</span>' +
        '<span class="font-check">✓</span>';
      el.fonts.appendChild(b);
    });
    if (fonts.length) state.font = fonts[0];
  }

  function renderLines() {
    el.lines.innerHTML = "";
    state.lines.forEach(function (text, i) {
      var row = document.createElement("div");
      row.className = "text-line-row";
      row.innerHTML = '<span class="line-num">' + (i + 1) + '</span><div class="line-body"><input class="line-input" type="text" maxlength="120" placeholder="' +
        (i === 0 ? "YOUR AD HERE" : i === 1 ? "Phone or address" : "Line " + (i + 1)) + '" value="' + esc(text) + '"></div>' +
        '<button class="remove-line-btn" title="Remove the line">×</button>';
      row.querySelector("input").addEventListener("input", function (e) { state.lines[i] = e.target.value; schedule(); });
      row.querySelector(".remove-line-btn").addEventListener("click", function () {
        if (state.lines.length <= 1) return;
        state.lines.splice(i, 1); renderLines(); schedule();
      });
      el.lines.appendChild(row);
    });
    el.add.disabled = state.lines.length >= state.maxLines;
  }

  function activate(box, attr, value) {
    Array.prototype.forEach.call(box.children, function (b) { b.classList.toggle("active", b.dataset[attr] === value); });
  }

  function dimension(input) {
    var n = Number(input.value);
    return input.value !== "" && Number.isInteger(n) && n >= MIN_MM && n <= MAX_MM ? n : null;
  }

  function customChanged() {
    var w = dimension(el.w), h = dimension(el.h);
    state.customW = w; state.customH = h;
    if (!el.w.value && !el.h.value) { el.hint.textContent = "100 to 3000 mm per side"; el.hint.style.color = ""; return; }
    if (w && h) {
      el.hint.textContent = w + " × " + h + " mm"; el.hint.style.color = "";
      state.size = "custom"; activate(el.sizeGrid, "size", "custom"); schedule();
    } else {
      el.hint.textContent = (el.w.value && el.h.value) ? "Enter whole numbers from 100 to 3000" : "Fill in both fields";
      el.hint.style.color = (el.w.value && el.h.value) ? "var(--accent)" : "";
    }
  }

  function config() {
    var lines = state.lines.map(function (t) { return t.trim(); }).filter(Boolean).map(function (t) { return { text: t, scale: 100 }; });
    var cfg = { bg_color: state.bg, text_color: state.text, font: state.font, text_lines: lines, lang: "en" };
    if (state.size === "custom") { cfg.width_mm = state.customW; cfg.height_mm = state.customH; } else { cfg.size_key = state.size; }
    return cfg;
  }

  function showPlaceholder() { el.img.classList.add("hidden"); el.ph.classList.remove("hidden"); el.loader.classList.add("hidden"); el.meta.textContent = ""; }

  function schedule() { clearTimeout(timer); timer = setTimeout(preview, 350); }

  function preview() {
    var cfg = config();
    if (!cfg.text_lines.length || (state.size === "custom" && !(state.customW && state.customH))) { seq++; showPlaceholder(); return; }
    var mine = ++seq;
    el.ph.classList.add("hidden"); el.loader.classList.remove("hidden");
    fetch("/api/preview", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(cfg) })
      .then(function (r) {
        if (r.status === 429) { clearTimeout(retry); retry = setTimeout(schedule, 6000); throw new Error("Too many requests, the preview will refresh in a few seconds."); }
        if (!r.ok) throw new Error("Could not load the preview.");
        return r.json();
      })
      .then(function (d) {
        if (mine !== seq) return;
        el.img.src = "data:image/jpeg;base64," + d.preview_base64;
        el.img.classList.remove("hidden"); el.loader.classList.add("hidden");
        el.meta.textContent = (d.width_mm / 1000).toFixed(1) + " × " + (d.height_mm / 1000).toFixed(1) + " m · CMYK for print";
        if (typeof track === "function" && !preview.tracked) { preview.tracked = true; track("preview_generated"); }
      })
      .catch(function (e) {
        if (mine !== seq) return;
        el.loader.classList.add("hidden");
        el.meta.textContent = e.message || "Could not load the preview.";
      });
  }

  el.sizeGrid.addEventListener("click", function (e) {
    var b = e.target.closest(".size-btn"); if (!b) return;
    state.size = b.dataset.size; activate(el.sizeGrid, "size", state.size);
    el.w.value = ""; el.h.value = ""; el.hint.textContent = "100 to 3000 mm per side"; el.hint.style.color = "";
    schedule();
  });
  function pick(field, other, box, otherBox) {
    box.addEventListener("click", function (e) {
      var b = e.target.closest(".swatch"); if (!b) return;
      state[field] = b.dataset.color; activate(box, "color", state[field]);
      if (state.bg === state.text) {
        var fb = state.names.filter(function (n) { return n !== state[field]; })[0];
        if (fb) { state[other] = fb; activate(otherBox, "color", fb); }
      }
      schedule();
    });
  }
  pick("bg", "text", el.bg, el.tx); pick("text", "bg", el.tx, el.bg);
  el.fonts.addEventListener("click", function (e) {
    var b = e.target.closest(".font-btn"); if (!b) return;
    state.font = b.dataset.font; activate(el.fonts, "font", state.font); schedule();
  });
  el.add.addEventListener("click", function () { if (state.lines.length < state.maxLines) { state.lines.push(""); renderLines(); } });
  el.w.addEventListener("input", customChanged); el.h.addEventListener("input", customChanged);

  fetch("/api/templates").then(function (r) { return r.json(); }).then(function (t) {
    state.maxLines = t.max_lines || 6;
    renderSizes(t.sizes); renderColors(t.colors); renderFonts(t.fonts); renderLines();
  }).catch(function () { el.meta.textContent = "Could not load the options. Please reload the page."; });
})();
