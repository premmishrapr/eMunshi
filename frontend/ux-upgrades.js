/* eMunshi — UX Upgrades, Global Keyboard Shortcuts, Command Palette,
   Chamber Stamp Presets (localStorage), Before/After Slider, Zoom Preview,
   Tab Pill Glide, Offline Resilience & Email-Only Feedback Button.
   100% client-side, zero backend, lightweight 150-250ms transitions. */

(function () {
  "use strict";
  if (typeof window === "undefined") return;

  const CHAMBER_STORAGE_KEY = "emunshi_chamber_presets_v1";
  const FEEDBACK_EMAIL = "premkumarmishra.legal@gmail.com";
  const FEEDBACK_MAILTO = `mailto:${FEEDBACK_EMAIL}?subject=eMunshi%20Feedback`;

  function escHtml(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function isEditableTarget(el) {
    if (!el) return false;
    const tag = (el.tagName || "").toUpperCase();
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable;
  }

  // -------------------- 1. Undo / Generic Toast Helper --------------------
  function showActionToast(msg, opts) {
    const stack = document.getElementById("toastStack");
    if (!stack || !msg) return;
    const cfg = opts || {};
    const durationMs = Number(cfg.durationMs) || 5000;
    const toast = document.createElement("div");
    toast.className = `toast ${cfg.type || "info"} ux-toast-enter`;
    toast.setAttribute("role", cfg.type === "error" ? "alert" : "status");

    const textEl = document.createElement("span");
    textEl.className = "toast-text";
    textEl.textContent = msg;
    toast.appendChild(textEl);

    const actions = document.createElement("div");
    actions.className = "toast-actions";
    let timer = null;
    if (cfg.actionLabel && typeof cfg.onAction === "function") {
      const aBtn = document.createElement("button");
      aBtn.type = "button";
      aBtn.className = "btn btn-secondary btn-xs ux-toast-action";
      aBtn.textContent = cfg.actionLabel;
      aBtn.addEventListener("click", () => {
        if (timer) clearTimeout(timer);
        toast.remove();
        cfg.onAction();
      });
      actions.appendChild(aBtn);
    }
    const xBtn = document.createElement("button");
    xBtn.type = "button";
    xBtn.className = "toast-close";
    xBtn.setAttribute("aria-label", "Dismiss");
    xBtn.textContent = "×";
    xBtn.addEventListener("click", () => {
      if (timer) clearTimeout(timer);
      toast.remove();
    });
    actions.appendChild(xBtn);
    toast.appendChild(actions);
    stack.appendChild(toast);

    while (stack.children.length > 3) stack.firstElementChild.remove();
    timer = setTimeout(() => toast.remove(), durationMs);
  }
  window.eMunshiToast = showActionToast;

  // -------------------- 2. Chamber Stamp / Watermark Presets (localStorage) --------------------
  function loadChamberPreset() {
    try {
      const raw = localStorage.getItem(CHAMBER_STORAGE_KEY);
      if (!raw) return { enabled: false, enrolmentNo: "", chamberAddress: "", stampText: "TRUE COPY / SELF-ATTESTED" };
      const obj = JSON.parse(raw);
      return {
        enabled: Boolean(obj.enabled),
        enrolmentNo: String(obj.enrolmentNo || "").slice(0, 48),
        chamberAddress: String(obj.chamberAddress || "").slice(0, 140),
        stampText: String(obj.stampText || "TRUE COPY / SELF-ATTESTED").slice(0, 80),
      };
    } catch (_) {
      return { enabled: false, enrolmentNo: "", chamberAddress: "", stampText: "TRUE COPY / SELF-ATTESTED" };
    }
  }

  function saveChamberPreset(preset) {
    try {
      localStorage.setItem(CHAMBER_STORAGE_KEY, JSON.stringify({
        enabled: Boolean(preset.enabled),
        enrolmentNo: String(preset.enrolmentNo || "").slice(0, 48),
        chamberAddress: String(preset.chamberAddress || "").slice(0, 140),
        stampText: String(preset.stampText || "").slice(0, 80),
      }));
    } catch (_) {}
  }

  window.eMunshiChamber = {
    get: loadChamberPreset,
    save: saveChamberPreset,
  };

  // -------------------- 3. Smooth Gliding Tab Pill --------------------
  function initTabPillGlide() {
    const bar = document.querySelector(".main-tabs");
    if (!bar || bar.querySelector(".tab-glide-pill")) return;
    bar.style.position = "relative";
    const pill = document.createElement("span");
    pill.className = "tab-glide-pill";
    pill.setAttribute("aria-hidden", "true");
    bar.insertBefore(pill, bar.firstChild);

    function positionPill() {
      const active = bar.querySelector(".main-tab.active");
      if (!active) { pill.style.opacity = "0"; return; }
      const br = bar.getBoundingClientRect();
      const ar = active.getBoundingClientRect();
      if (ar.width === 0) { pill.style.opacity = "0"; return; }
      const x = ar.left - br.left + bar.scrollLeft;
      pill.style.opacity = "1";
      pill.style.width = `${ar.width}px`;
      pill.style.transform = `translateX(${x}px)`;
    }

    bar.addEventListener("click", () => requestAnimationFrame(positionPill));
    bar.addEventListener("scroll", positionPill, { passive: true });
    window.addEventListener("resize", positionPill, { passive: true });
    window.addEventListener("emunshi:tabchange", () => requestAnimationFrame(positionPill));
    window.addEventListener("emunshi:langchange", () => setTimeout(positionPill, 40));
    setTimeout(positionPill, 60);
  }

  // -------------------- 4. Offline / Online Resilience Banner --------------------
  function initOfflineBanner() {
    const main = document.querySelector("main.main-content");
    if (!main || document.getElementById("uxOfflineBanner")) return;
    const banner = document.createElement("div");
    banner.id = "uxOfflineBanner";
    banner.className = "ux-offline-banner hidden";
    banner.setAttribute("role", "status");
    banner.innerHTML = "<span>⚠ You appear to be offline. Local PDF merge, reorder, rotate &amp; download continue working — AI/search features resume automatically once back online.</span>";
    main.insertBefore(banner, main.firstChild);

    const sync = () => banner.classList.toggle("hidden", navigator.onLine !== false);
    window.addEventListener("offline", () => {
      sync();
      showActionToast("Offline mode active — your files & edits stay safe in this tab.", { type: "info", durationMs: 4500 });
    });
    window.addEventListener("online", () => {
      sync();
      showActionToast("Back online ✓", { type: "ok", durationMs: 2600 });
    });
    sync();
  }

  // -------------------- 5. Floating Email-Only Feedback Button --------------------
  function initFeedbackButton() {
    if (document.getElementById("uxFeedbackFab")) return;
    const wrap = document.createElement("div");
    wrap.className = "ux-feedback-wrap";
    wrap.innerHTML = `
      <a id="uxFeedbackFab" class="ux-feedback-fab" href="${FEEDBACK_MAILTO}" title="Do NOT attach confidential court PDFs">
        <span aria-hidden="true">✉</span>
        <span>Feedback / Report Bug</span>
      </a>
      <div class="ux-feedback-note" aria-hidden="true">Do not attach confidential court PDFs</div>
    `;
    document.body.appendChild(wrap);
  }

  // -------------------- 6. Modals: Command Palette, Shortcuts Cheat-Sheet, Zoom Preview, Before/After --------------------
  function injectModals() {
    if (document.getElementById("uxCmdModal")) return;
    const host = document.createElement("div");
    host.id = "uxModalsHost";
    host.innerHTML = `
      <!-- Quick Search / Command Palette (Ctrl/Cmd+K or /) -->
      <div id="uxCmdModal" class="modal hidden" role="dialog" aria-modal="true" aria-label="Quick Command Palette">
        <div class="modal-backdrop" data-ux-close="uxCmdModal"></div>
        <div class="modal-dialog ux-cmd-dialog">
          <div class="ux-cmd-input-row">
            <span aria-hidden="true">⌘</span>
            <input id="uxCmdInput" class="ux-cmd-input" type="text" placeholder="Jump to tab, preset, action, or shortcut…" autocomplete="off" />
            <button type="button" class="btn btn-ghost btn-xs" data-ux-close="uxCmdModal">Esc</button>
          </div>
          <div id="uxCmdList" class="ux-cmd-list" role="listbox"></div>
        </div>
      </div>

      <!-- Keyboard Shortcuts Cheat-Sheet (?) -->
      <div id="uxHelpModal" class="modal hidden" role="dialog" aria-modal="true" aria-labelledby="uxHelpTitle">
        <div class="modal-backdrop" data-ux-close="uxHelpModal"></div>
        <div class="modal-dialog em-modal-sm">
          <div class="modal-header">
            <h3 id="uxHelpTitle">Keyboard Shortcuts</h3>
            <button type="button" class="btn btn-ghost btn-sm" data-ux-close="uxHelpModal" aria-label="Close">✕</button>
          </div>
          <div class="ux-sc-body">
            <div class="ux-sc-row"><span>Quick Command Palette</span><kbd>Ctrl/Cmd + K</kbd> or <kbd>/</kbd></div>
            <div class="ux-sc-row"><span>Switch Main Tabs</span><kbd>Alt + 1..4</kbd></div>
            <div class="ux-sc-row"><span>Upload PDFs / Images</span><kbd>Ctrl/Cmd + U</kbd></div>
            <div class="ux-sc-row"><span>Generate / Process PDF</span><kbd>Ctrl/Cmd + Enter</kbd></div>
            <div class="ux-sc-row"><span>Download Final PDF</span><kbd>Ctrl/Cmd + S</kbd></div>
            <div class="ux-sc-row"><span>Undo / Redo</span><kbd>Ctrl/Cmd + Z</kbd> / <kbd>Y</kbd></div>
            <div class="ux-sc-row"><span>Navigate Pages</span><kbd>Arrow Keys</kbd></div>
            <div class="ux-sc-row"><span>Reorder Selected Page</span><kbd>Shift + Arrows</kbd></div>
            <div class="ux-sc-row"><span>Rotate 90° Right / Left</span><kbd>R</kbd> / <kbd>Shift + R</kbd></div>
            <div class="ux-sc-row"><span>Quick Zoomed Preview</span><kbd>Space</kbd></div>
            <div class="ux-sc-row"><span>Remove Page / File (5s Undo)</span><kbd>Delete</kbd></div>
            <div class="ux-sc-row"><span>Close / Cancel Active</span><kbd>Esc</kbd></div>
            <div class="ux-sc-row"><span>Shortcuts Cheat-Sheet</span><kbd>?</kbd></div>
          </div>
        </div>
      </div>

      <!-- Quick Zoomed Page Preview (Space) -->
      <div id="uxZoomModal" class="modal hidden" role="dialog" aria-modal="true" aria-label="Zoomed Page Preview">
        <div class="modal-backdrop" data-ux-close="uxZoomModal"></div>
        <div class="modal-dialog em-modal-lg ux-zoom-dialog">
          <div class="modal-header">
            <h3 id="uxZoomTitle">Page Preview</h3>
            <button type="button" class="btn btn-ghost btn-sm" data-ux-close="uxZoomModal" aria-label="Close">✕</button>
          </div>
          <div class="ux-zoom-body">
            <img id="uxZoomImg" src="" alt="Zoomed page preview" loading="lazy" />
          </div>
          <div class="modal-footer">
            <span class="field-hint">Tip: R / Shift+R to rotate · Shift+Arrows to reorder · Esc to close</span>
            <button type="button" class="btn btn-secondary btn-sm" data-ux-close="uxZoomModal">Close</button>
          </div>
        </div>
      </div>

      <!-- Before / After Deskew & Compression Preview Slider -->
      <div id="uxCompareModal" class="modal hidden" role="dialog" aria-modal="true" aria-labelledby="uxCompareTitle">
        <div class="modal-backdrop" data-ux-close="uxCompareModal"></div>
        <div class="modal-dialog em-modal-lg">
          <div class="modal-header">
            <div>
              <h3 id="uxCompareTitle">Before / After Quality Preview</h3>
              <p class="field-hint" id="uxCompareSub">Drag the slider to compare Original vs Deskewed / Compressed output.</p>
            </div>
            <button type="button" class="btn btn-ghost btn-sm" data-ux-close="uxCompareModal" aria-label="Close">✕</button>
          </div>
          <div class="ux-compare-body">
            <div class="ux-compare-stage" id="uxCompareStage">
              <img id="uxCmpAfter" class="ux-cmp-img" src="" alt="Processed output" />
              <div class="ux-cmp-before-clip" id="uxCmpClip">
                <img id="uxCmpBefore" class="ux-cmp-img" src="" alt="Original scan" />
              </div>
              <div class="ux-cmp-divider" id="uxCmpDivider"></div>
              <span class="ux-cmp-tag left">Original</span>
              <span class="ux-cmp-tag right">After</span>
            </div>
            <input id="uxCmpRange" class="ux-cmp-range" type="range" min="0" max="100" value="50" aria-label="Compare before and after slider" />
          </div>
        </div>
      </div>
    `;
    document.body.appendChild(host);

    host.querySelectorAll("[data-ux-close]").forEach((el) => {
      el.addEventListener("click", () => closeModal(el.dataset.uxClose));
    });

    const range = document.getElementById("uxCmpRange");
    const clip = document.getElementById("uxCmpClip");
    const div = document.getElementById("uxCmpDivider");
    if (range && clip && div) {
      range.addEventListener("input", () => {
        const pct = Math.max(0, Math.min(100, Number(range.value) || 50));
        clip.style.clipPath = `inset(0 ${100 - pct}% 0 0)`;
        div.style.left = `${pct}%`;
      });
    }
  }

  function closeModal(id) {
    const el = document.getElementById(id);
    if (el) el.classList.add("hidden");
  }

  function closeAllModals() {
    let closed = false;
    document.querySelectorAll(".modal:not(.hidden)").forEach((m) => {
      m.classList.add("hidden");
      closed = true;
    });
    document.querySelectorAll(".origin-popover:not(.hidden)").forEach((p) => {
      p.classList.add("hidden");
      closed = true;
    });
    return closed;
  }

  window.eMunshiOpenZoom = (imgSrc, titleText) => {
    const modal = document.getElementById("uxZoomModal");
    const img = document.getElementById("uxZoomImg");
    const title = document.getElementById("uxZoomTitle");
    if (!modal || !img || !imgSrc) return;
    img.src = imgSrc;
    if (title) title.textContent = titleText || "Page Preview";
    modal.classList.remove("hidden");
  };

  window.eMunshiOpenCompare = (beforeSrc, afterSrc, subtitle) => {
    const modal = document.getElementById("uxCompareModal");
    const bImg = document.getElementById("uxCmpBefore");
    const aImg = document.getElementById("uxCmpAfter");
    const sub = document.getElementById("uxCompareSub");
    const range = document.getElementById("uxCmpRange");
    const clip = document.getElementById("uxCmpClip");
    const div = document.getElementById("uxCmpDivider");
    if (!modal || !bImg || !aImg) return;
    bImg.src = beforeSrc;
    aImg.src = afterSrc;
    if (sub && subtitle) sub.textContent = subtitle;
    if (range) range.value = "50";
    if (clip) clip.style.clipPath = "inset(0 50% 0 0)";
    if (div) div.style.left = "50%";
    modal.classList.remove("hidden");
  };

  // -------------------- 7. Command Palette --------------------
  function getCommands() {
    const clickId = (id) => () => { const el = document.getElementById(id); if (el) el.click(); };
    const api = window.eMunshiDeskApi || {};
    return [
      { label: "Go to e-Filing Desk", kbd: "Alt+1", run: clickId("tabFilingDesk") },
      { label: "Go to e-Filing Ready Kit", kbd: "Alt+2", run: clickId("tabFilingKit") },
      { label: "Go to Judgment Finder", kbd: "Alt+3", run: clickId("tabJudgmentFinder") },
      { label: "Go to Intern & Student Desk", kbd: "Alt+4", run: clickId("tabInternDesk") },
      { label: "Upload PDFs / Images", kbd: "Ctrl+U", run: () => api.triggerUpload && api.triggerUpload() },
      { label: "Generate / Download Court-Ready PDF", kbd: "Ctrl+Enter", run: () => api.triggerDownload && api.triggerDownload() },
      { label: "Open Visual Page Preview & Reorder", kbd: "", run: clickId("emPreviewBtn") },
      { label: "Fix All Rotations (Mixed Scans)", kbd: "", run: clickId("emFixAllRotBtn") },
      { label: "Scan Blanks & Duplicates", kbd: "", run: clickId("emCleanDupBlankBtn") },
      { label: "Before / After Deskew & Compression Slider", kbd: "", run: clickId("emCompareBtn") },
      { label: "Custom Chamber Stamp / Watermark Presets", kbd: "", run: clickId("emChamberStampBtn") },
      { label: "Copy Index as Plain Text", kbd: "", run: clickId("emCopyIndexTextBtn") },
      { label: "File on e-Courts (Auto-Fill Review)", kbd: "", run: clickId("emAutoFillBtn") },
      { label: "Preset: Delhi District Courts (e-Filing 3.0)", kbd: "", run: () => api.applyCourtPreset && api.applyCourtPreset("district") },
      { label: "Preset: Delhi High Court (25 MB)", kbd: "", run: () => api.applyCourtPreset && api.applyCourtPreset("high_court") },
      { label: "Preset: Supreme Court (20 MB)", kbd: "", run: () => api.applyCourtPreset && api.applyCourtPreset("supreme_court") },
      { label: "Preset: NCLT / Consumer Forum (25 MB)", kbd: "", run: () => api.applyCourtPreset && api.applyCourtPreset("nclt") },
      { label: "Undo Last Action", kbd: "Ctrl+Z", run: () => api.undo && api.undo() },
      { label: "Redo Action", kbd: "Ctrl+Y", run: () => api.redo && api.redo() },
      { label: "Show Keyboard Shortcuts", kbd: "?", run: () => document.getElementById("uxHelpModal").classList.remove("hidden") },
    ];
  }

  function openCommandPalette() {
    const modal = document.getElementById("uxCmdModal");
    const input = document.getElementById("uxCmdInput");
    const list = document.getElementById("uxCmdList");
    if (!modal || !input || !list) return;
    modal.classList.remove("hidden");
    input.value = "";

    const render = () => {
      const q = input.value.trim().toLowerCase();
      const hits = getCommands().filter((c) => !q || c.label.toLowerCase().includes(q));
      if (!hits.length) {
        list.innerHTML = `<div class="ux-cmd-empty">No matching command. Try “upload”, “preset”, “rotate”, or “judgment”.</div>`;
        return;
      }
      list.innerHTML = hits.map((c, i) => `
        <button type="button" class="ux-cmd-item${i === 0 ? " active" : ""}" data-cmd-idx="${i}">
          <span>${escHtml(c.label)}</span>
          ${c.kbd ? `<kbd>${escHtml(c.kbd)}</kbd>` : ""}
        </button>
      `).join("");
      list.querySelectorAll(".ux-cmd-item").forEach((btn, i) => {
        btn.addEventListener("click", () => {
          closeModal("uxCmdModal");
          hits[i].run();
        });
      });
    };
    input.oninput = render;
    input.onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        const first = list.querySelector(".ux-cmd-item");
        if (first) first.click();
      }
    };
    render();
    setTimeout(() => input.focus(), 25);
  }

  // -------------------- 8. Global Keyboard Shortcut Manager --------------------
  function initKeyboardShortcuts() {
    document.addEventListener("keydown", (e) => {
      const key = e.key || "";
      const low = key.toLowerCase();
      const mod = e.ctrlKey || e.metaKey;
      const typing = isEditableTarget(document.activeElement);
      const api = window.eMunshiDeskApi || {};

      // Esc ALWAYS works: close modals/popovers first, else cancel active upload/search
      if (key === "Escape") {
        if (closeAllModals()) { e.preventDefault(); return; }
        if (api.cancelActive && api.cancelActive()) { e.preventDefault(); return; }
        return;
      }

      // Ctrl/Cmd combos
      if (mod && low === "k") {
        e.preventDefault();
        openCommandPalette();
        return;
      }
      if (mod && low === "u") {
        e.preventDefault();
        if (api.triggerUpload) api.triggerUpload();
        return;
      }
      if (mod && key === "Enter") {
        e.preventDefault();
        if (api.triggerDownload) api.triggerDownload();
        return;
      }
      if (mod && low === "s") {
        e.preventDefault();
        if (api.triggerDownload) api.triggerDownload();
        return;
      }
      if (mod && low === "z" && !typing) {
        e.preventDefault();
        if (e.shiftKey) { if (api.redo) api.redo(); }
        else { if (api.undo) api.undo(); }
        return;
      }
      if (mod && low === "y" && !typing) {
        e.preventDefault();
        if (api.redo) api.redo();
        return;
      }

      // Alt + 1..4: Switch main tabs
      if (e.altKey && !mod && ["1", "2", "3", "4"].includes(key)) {
        e.preventDefault();
        const ids = ["tabFilingDesk", "tabFilingKit", "tabJudgmentFinder", "tabInternDesk"];
        const btn = document.getElementById(ids[Number(key) - 1]);
        if (btn) btn.click();
        return;
      }

      // Single-key shortcuts strictly disabled when typing in inputs/textareas/selects
      if (typing || mod || e.altKey) return;

      if (key === "/") {
        e.preventDefault();
        openCommandPalette();
        return;
      }
      if (key === "?") {
        e.preventDefault();
        const h = document.getElementById("uxHelpModal");
        if (h) h.classList.remove("hidden");
        return;
      }
      if (key === "Delete" || key === "Backspace") {
        if (api.deleteSelected && api.deleteSelected()) {
          e.preventDefault();
        }
        return;
      }
      if (["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(key)) {
        if (e.shiftKey) {
          if (api.reorderSelected && api.reorderSelected(key === "ArrowLeft" || key === "ArrowUp" ? -1 : 1)) {
            e.preventDefault();
          }
        } else if (api.navigatePage && api.navigatePage(key === "ArrowLeft" || key === "ArrowUp" ? -1 : 1)) {
          e.preventDefault();
        }
        return;
      }
      if (low === "r") {
        if (api.rotateSelected && api.rotateSelected(e.shiftKey ? -90 : 90)) {
          e.preventDefault();
        }
        return;
      }
      if (key === " " && api.hasSelectedPage && api.hasSelectedPage()) {
        e.preventDefault();
        if (api.zoomSelected) api.zoomSelected();
      }
    });
  }

  function boot() {
    initTabPillGlide();
    initOfflineBanner();
    initFeedbackButton();
    injectModals();
    initKeyboardShortcuts();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
