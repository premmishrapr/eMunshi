/* eMunshi — Instant Browser-Side e-Filing PDF Engine
   100% Client-Side (pdf-lib + pdf.js):
   - Zero Server Upload for PDF merging/formatting (handles 18–50 MB files locally)
   - Hybrid AI Visual Auto-Bookmarking (text rules + Gemini 2.5 Flash Vision batches on scanned pages)
   - Fast Client-Side Auto-Deskew (projection-profile -10° to +10° in 0.5° steps) + manual -1°/+1° controls
   - Lazy Thumbnails (IntersectionObserver), Full Bookmarks Manager, Visual Reorder/Rotate/Delete
   - Rotation-aware Court Page Numbering ("Page 1 of N") & Unbranded Times-Roman Auto Index Page */

(function () {
  "use strict";
  if (typeof window === "undefined") return;

  const API_BASE =
    window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1"
      ? ""
      : "https://emunshi-api.onrender.com";

  const SMART_BATCH_SIZE = 9;
  const SMART_THUMB_WIDTH = 450;
  const SMART_API_TIMEOUT_MS = 35000;

  const LEGAL_RULES = [
    { re: /\b(index|list of documents|table of contents)\b/i, label: "Index" },
    { re: /\b(memo of parties|memorandum of parties)\b/i, label: "Memo of Parties" },
    { re: /\b(list of dates|synopsis|chronology)\b/i, label: "Synopsis / List of Dates" },
    { re: /\b(detailed accident report|\bdar\b)\b/i, label: "DAR (Detailed Accident Report)" },
    { re: /\b(first accident report|\bf\.?a\.?r\.?\b)\b/i, label: "FAR (First Accident Report)" },
    { re: /\b(first information report|\bf\.?i\.?r\.?\b)\b/i, label: "FIR" },
    { re: /\b(charge\s*sheet|final report|challan)\b/i, label: "Charge Sheet / Final Report" },
    { re: /\b(post\s*mortem\s*report|p\.?m\.?r\.?)\b/i, label: "Post Mortem Report" },
    { re: /\b(medico legal|\bm\.?l\.?c\.?\b|medical record|discharge summary)\b/i, label: "MLC / Medical Record" },
    { re: /\b(legal notice|demand notice|court notice|notice u\/s|postal receipt)\b/i, label: "Legal Notice / Court Notice" },
    { re: /\b(vakalatnama|power of attorney|memo of appearance)\b/i, label: "Vakalatnama" },
    { re: /\b(supporting affidavit|affidavit|verification)\b/i, label: "Affidavit" },
    { re: /\b(written statement|counter affidavit|reply to)\b/i, label: "Written Statement / Reply" },
    { re: /\b(rejoinder|replication)\b/i, label: "Rejoinder" },
    { re: /\b(anticipatory bail|regular bail|bail application)\b/i, label: "Bail Application" },
    { re: /\b(writ petition|plaint|suit for|petition under|criminal complaint|memorandum of appeal|revision petition)\b/i, label: "Plaint / Petition" },
    { re: /\b(order sheet|impugned order|final judgment|judgment|decree)\b/i, label: "Order Sheet / Judgment" },
    { re: /\b(aadhaar|aadhar|pan card|driving licen[cs]e|insurance policy|rc book|registration certificate|id proof)\b/i, label: "Insurance / RC / DL / ID Proof" },
    { re: /\b(annexure[\s\-]*[a-z0-9\-]+)\b/i, label: null },
  ];

  function escHtml(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatSize(bytes) {
    if (bytes < 1024 * 1024) return Math.max(1, Math.round(bytes / 1024)) + " KB";
    return (bytes / (1024 * 1024)).toFixed(2) + " MB";
  }

  function formatAngle(deg) {
    const val = Math.round((Number(deg) || 0) * 10) / 10;
    if (Math.abs(val) < 0.05) return "0°";
    return (val > 0 ? "+" : "") + (Number.isInteger(val) ? val.toFixed(0) : val.toFixed(1)) + "°";
  }

  function normalizeAnnexure(raw) {
    return String(raw || "")
      .replace(/\s+/g, " ")
      .trim()
      .replace(/^annexure/i, "Annexure")
      .replace(/\s([a-z])(?=-?\d|$)/i, (m, ch) => " " + ch.toUpperCase());
  }

  function guessTitle(fileName, pageText) {
    const combined = `${fileName || ""} ${(pageText || "").slice(0, 700)}`;
    for (const rule of LEGAL_RULES) {
      const m = combined.match(rule.re);
      if (m) return rule.label ? rule.label : normalizeAnnexure(m[1]);
    }
    const clean = String(fileName || "Document")
      .replace(/\.[^.]+$/, "")
      .replace(/[_\-]+/g, " ")
      .replace(/\s+/g, " ")
      .trim();
    return clean ? clean.charAt(0).toUpperCase() + clean.slice(1) : "Document";
  }

  function detectHeadingFromText(text) {
    if (!text) return null;
    const head = text.slice(0, 750);
    for (const rule of LEGAL_RULES) {
      const m = head.match(rule.re);
      if (m) return rule.label ? rule.label : normalizeAnnexure(m[1]);
    }
    return null;
  }

  function toWinAnsiSafe(text) {
    return String(text || "")
      .replace(/₹/g, "Rs. ")
      .replace(/[–—]/g, "-")
      .replace(/[‘’]/g, "'")
      .replace(/[“”]/g, '"')
      .replace(/…/g, "...")
      .replace(/[^\x20-\x7E\xA0-\xFF]/g, "")
      .replace(/\s+/g, " ")
      .trim();
  }

  function wrapPdfText(text, font, size, maxWidth) {
    const safe = toWinAnsiSafe(text);
    if (!safe) return [""];
    const words = safe.split(" ");
    const lines = [];
    let cur = words[0];
    for (let i = 1; i < words.length; i++) {
      const cand = cur + " " + words[i];
      if (font.widthOfTextAtSize(cand, size) <= maxWidth) {
        cur = cand;
      } else {
        lines.push(cur);
        cur = words[i];
      }
    }
    lines.push(cur);
    return lines;
  }

  // -------------------- Fast Projection-Profile Auto-Deskew --------------------
  // Tests angles from -10° to +10° in 0.5° steps on a small grayscale copy.
  // Returns the correction angle in degrees (canvas ctx.rotate(deg * PI / 180)).
  function detectDeskewAngleFromCanvas(srcCanvas) {
    const maxDim = 300;
    const scale = Math.min(1, maxDim / Math.max(srcCanvas.width || 1, srcCanvas.height || 1));
    const sw = Math.max(32, Math.round(srcCanvas.width * scale));
    const sh = Math.max(32, Math.round(srcCanvas.height * scale));

    const tmp = document.createElement("canvas");
    tmp.width = sw;
    tmp.height = sh;
    const tctx = tmp.getContext("2d", { willReadFrequently: true });
    tctx.fillStyle = "#FFFFFF";
    tctx.fillRect(0, 0, sw, sh);
    tctx.drawImage(srcCanvas, 0, 0, sw, sh);

    const data = tctx.getImageData(0, 0, sw, sh).data;
    // Crop outer 8% edges to ignore scanner shadows / borders
    const x0 = Math.floor(sw * 0.08);
    const x1 = Math.ceil(sw * 0.92);
    const y0 = Math.floor(sh * 0.08);
    const y1 = Math.ceil(sh * 0.92);

    // Estimate mean luminance inside inner region for threshold robustness
    let lumSum = 0;
    let lumCount = 0;
    for (let y = y0; y < y1; y += 2) {
      for (let x = x0; x < x1; x += 2) {
        const idx = (y * sw + x) * 4;
        lumSum += 0.299 * data[idx] + 0.587 * data[idx + 1] + 0.114 * data[idx + 2];
        lumCount++;
      }
    }
    const meanLum = lumCount ? lumSum / lumCount : 240;
    const thresh = Math.max(70, Math.min(200, meanLum * 0.78));

    // Collect dark ink pixel coordinates centered around origin
    const rawPts = [];
    const cx = sw * 0.5;
    const cy = sh * 0.5;
    for (let y = y0; y < y1; y++) {
      for (let x = x0; x < x1; x++) {
        const idx = (y * sw + x) * 4;
        const lum = 0.299 * data[idx] + 0.587 * data[idx + 1] + 0.114 * data[idx + 2];
        if (lum < thresh) {
          rawPts.push(x - cx, y - cy);
        }
      }
    }

    const totalInk = rawPts.length / 2;
    if (totalInk < 100) return 0; // Blank or too sparse

    // Downsample evenly to at most ~2500 points for <4ms execution
    const maxPts = 2500;
    const stride = Math.max(1, Math.floor(totalInk / maxPts));
    const xs = [];
    const ys = [];
    for (let i = 0; i < totalInk; i += stride) {
      xs.push(rawPts[i * 2]);
      ys.push(rawPts[i * 2 + 1]);
    }
    const nPts = xs.length;
    const bins = Math.ceil(Math.hypot(sw, sh)) + 4;
    const halfBins = bins >> 1;
    const hist = new Int32Array(bins);

    function scoreAngle(deg) {
      const rad = (deg * Math.PI) / 180;
      const s = Math.sin(rad);
      const c = Math.cos(rad);
      hist.fill(0);
      for (let i = 0; i < nPts; i++) {
        const yr = Math.round(xs[i] * s + ys[i] * c) + halfBins;
        if (yr >= 0 && yr < bins) hist[yr]++;
      }
      // Sum of squared row counts (energy of horizontal projection profile)
      let energy = 0;
      for (let b = 0; b < bins; b++) {
        const v = hist[b];
        if (v) energy += v * v;
      }
      return energy;
    }

    const baseline = scoreAngle(0);
    let bestAngle = 0;
    let bestScore = baseline;
    for (let deg = -10; deg <= 10; deg += 0.5) {
      if (deg === 0) continue;
      const sc = scoreAngle(deg);
      if (sc > bestScore) {
        bestScore = sc;
        bestAngle = deg;
      }
    }

    // Apply only when improvement over 0° is meaningful (avoids jitter on straight pages)
    if (bestAngle !== 0 && bestScore > baseline * 1.12) {
      return Math.round(bestAngle * 10) / 10;
    }
    return 0;
  }

  function renderRotatedWhiteCanvas(srcDrawable, srcW, srcH, angleDeg, maxDim) {
    const scale = Math.min(1, maxDim / Math.max(srcW || 1, srcH || 1));
    const dw = Math.max(1, Math.round(srcW * scale));
    const dh = Math.max(1, Math.round(srcH * scale));
    const norm = ((angleDeg % 360) + 360) % 360;
    const swap = Math.abs(norm - 90) < 45 || Math.abs(norm - 270) < 45;
    const cw = swap ? dh : dw;
    const ch = swap ? dw : dh;

    const canvas = document.createElement("canvas");
    canvas.width = cw;
    canvas.height = ch;
    const ctx = canvas.getContext("2d", { alpha: false });
    ctx.fillStyle = "#FFFFFF";
    ctx.fillRect(0, 0, cw, ch);
    ctx.translate(cw / 2, ch / 2);
    ctx.rotate((angleDeg * Math.PI) / 180);
    ctx.drawImage(srcDrawable, -dw / 2, -dh / 2, dw, dh);
    return canvas;
  }

  async function loadImageElement(src) {
    return new Promise((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = () => reject(new Error("Could not decode image file."));
      el.src = src;
    });
  }

  async function imageFileToInfo(file) {
    const url = URL.createObjectURL(file);
    try {
      const img = await loadImageElement(url);
      const canvas = renderRotatedWhiteCanvas(img, img.naturalWidth, img.naturalHeight, 0, 2400);
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.88));
      if (!blob) throw new Error("Canvas image encoding failed.");
      const bytes = new Uint8Array(await blob.arrayBuffer());

      // Compact thumbnail base64 for AI Vision scan
      const aiCanvas = renderRotatedWhiteCanvas(img, img.naturalWidth, img.naturalHeight, 0, SMART_THUMB_WIDTH);
      const aiBase64 = aiCanvas.toDataURL("image/jpeg", 0.62);

      // Compute auto-deskew angle on standalone camera photo
      const deskewAngle = detectDeskewAngleFromCanvas(aiCanvas);
      return { bytes, aiBase64, deskewAngle };
    } finally {
      URL.revokeObjectURL(url);
    }
  }

  async function fetchSmartBookmarksBatch(pagesBatch, lastLabel) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), SMART_API_TIMEOUT_MS);
    try {
      const res = await fetch(`${API_BASE}/api/smart-bookmarks`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pages: pagesBatch, lastLabel: lastLabel || null }),
        signal: controller.signal,
      });
      if (res.status === 429) {
        const ra = res.headers.get("Retry-After") || "30";
        return { bookmarks: [], ai_used: false, lastLabel, rateLimited: true, notice: `Rate limit reached; wait ${ra}s before continuing AI scan.` };
      }
      if (!res.ok) {
        return { bookmarks: [], ai_used: false, lastLabel, notice: `AI server returned HTTP ${res.status}.` };
      }
      return await res.json();
    } catch (err) {
      const msg = err && err.name === "AbortError"
        ? "AI server timed out (Render free tier may be waking up)."
        : "Could not reach AI Vision endpoint right now.";
      return { bookmarks: [], ai_used: false, lastLabel, notice: msg, networkError: true };
    } finally {
      clearTimeout(timer);
    }
  }

  function addBookmarksToPdf(pdfDoc, bookmarks) {
    if (!bookmarks || !bookmarks.length) return;
    const { PDFName, PDFHexString } = window.PDFLib;
    const context = pdfDoc.context;
    const pages = pdfDoc.getPages();
    const valid = bookmarks
      .filter((b) => b && b.title && b.title.trim() && b.pageIndex >= 0 && b.pageIndex < pages.length)
      .sort((a, b) => a.pageIndex - b.pageIndex);
    if (!valid.length) return;

    const outlineRef = context.nextRef();
    const itemRefs = valid.map(() => context.nextRef());

    valid.forEach((bm, idx) => {
      const pageRef = pages[bm.pageIndex].ref;
      const destArray = context.obj([pageRef, PDFName.of("Fit")]);
      const dict = {
        Title: PDFHexString.fromText(bm.title.trim()),
        Parent: outlineRef,
        Dest: destArray,
      };
      if (idx > 0) dict.Prev = itemRefs[idx - 1];
      if (idx < valid.length - 1) dict.Next = itemRefs[idx + 1];
      context.assign(itemRefs[idx], context.obj(dict));
    });

    context.assign(
      outlineRef,
      context.obj({
        Type: PDFName.of("Outlines"),
        First: itemRefs[0],
        Last: itemRefs[itemRefs.length - 1],
        Count: valid.length,
      })
    );
    pdfDoc.catalog.set(PDFName.of("Outlines"), outlineRef);
    pdfDoc.catalog.set(PDFName.of("PageMode"), PDFName.of("UseOutlines"));
  }

  function waitForPdfLibs(attemptsLeft) {
    if (window.PDFLib && window.pdfjsLib) {
      mountInstantDesk();
      return;
    }
    if (attemptsLeft <= 0) {
      console.error("eMunshi Instant Engine: pdf-lib or pdf.js failed to load.");
      const notice = document.getElementById("globalNotice");
      if (notice) {
        notice.textContent = "Browser PDF engine libraries could not load. Please check your internet connection and refresh.";
        notice.className = "notice error";
        notice.classList.remove("hidden");
      }
      return;
    }
    setTimeout(() => waitForPdfLibs(attemptsLeft - 1), 150);
  }

  function mountInstantDesk() {
    if (!window.PDFLib || !window.pdfjsLib) return;

    window.pdfjsLib.GlobalWorkerOptions.workerSrc =
      "https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js";

    let panel = document.getElementById("step1Section");
    if (!panel) {
      const targetHeading = Array.from(document.querySelectorAll("h1, h2, h3")).find((h) =>
        /prepare court-ready e-filing pdf/i.test(h.textContent || "")
      );
      if (!targetHeading) return;
      panel = targetHeading.closest("section, .tab-panel, .desk-panel, .card, main > div") || targetHeading.parentElement;
    }
    if (!panel || panel.dataset.instantMounted === "1") return;
    panel.dataset.instantMounted = "1";

    const stepper = document.getElementById("filingStepper");
    if (stepper) stepper.classList.add("instant-single-view");

    // State
    let filesList = []; // { id, name, size, lastModified, isPdf, bytes, thumbUrl, pageCount, pdfDoc, bookmarkTitle, pageBookmarks, pageDeskew, aiThumbBase64 }
    let pagesList = []; // { uid, file, pageIndexInFile, rotation, deskewAngle, isDigital, thumbUrl, bookmark, renderState }
    let customBookmarks = [];
    let pagesDirty = false;
    let dragFromIdx = null;
    let thumbObserver = null;
    let renderQueue = [];
    let activeRenders = 0;
    const MAX_CONCURRENT_RENDERS = 2;
    let editingPageUid = null;
    let isScanning = false;
    let scanEpoch = 0;

    panel.innerHTML = `
      <div class="em-instant">
        <div class="em-header">
          <span class="em-badge-fast">⚡ Instant Local Engine · AI Vision Bookmarks · Auto-Deskew</span>
          <h1 class="page-title">Prepare Court-Ready e-Filing PDF</h1>
          <p class="page-desc">
            Merge 18–50 MB PDFs and scans directly in your browser. Scanned court pages (DAR, FIR, MLC, Vakalatnama, Annexures) are auto-bookmarked and straightened cleanly before export.
          </p>
        </div>

        <div id="emDrop" class="em-drop" role="button" tabindex="0" aria-label="Select PDFs or images">
          <div class="em-drop-icon" aria-hidden="true">📄</div>
          <div class="em-drop-title">Tap to select PDFs / photos or drag &amp; drop here</div>
          <div class="em-drop-sub">Supports PDF, JPG, PNG &amp; WEBP · Handles large multi-file court bundles locally</div>
          <input id="emFileInput" type="file" multiple accept="application/pdf,image/jpeg,image/png,image/webp,.pdf,.jpg,.jpeg,.png,.webp" hidden />
          <div class="em-drop-btns">
            <button id="emSelectBtn" class="btn btn-primary" type="button">+ Select Files</button>
            <button id="emClearBtn" class="btn btn-secondary hidden" type="button">Clear All</button>
          </div>
        </div>

        <div id="emStatus" class="em-status hidden" role="status" aria-live="polite"></div>

        <!-- Smart Scan Progress Bar -->
        <div id="emProgressWrap" class="em-progress-wrap hidden" aria-live="polite">
          <div class="em-progress-label">
            <span id="emProgressText">Scanning pages…</span>
            <span id="emProgressPct">0%</span>
          </div>
          <div class="em-progress-track">
            <div id="emProgressFill" class="em-progress-fill"></div>
          </div>
        </div>

        <!-- Empty State / Loaded File List -->
        <div id="emFileEmpty" class="empty-state">
          <div class="empty-title">No files added yet</div>
          <div class="empty-sub">Upload your Index, Petition, Affidavit, FIR, DAR, MLC, Vakalatnama, or Annexures to begin.</div>
        </div>

        <div id="emFileListWrap" class="em-section hidden">
          <div class="em-section-head">
            <strong id="emFileCount">0 files selected</strong>
            <div class="em-head-actions">
              <button id="emDeepScanBtn" class="btn btn-secondary btn-sm" type="button">Auto-Detect All Bookmarks</button>
            </div>
          </div>
          <div id="emFileList" class="em-file-list"></div>
        </div>

        <!-- Formatting Options -->
        <div class="em-opts">
          <label class="toggle-card">
            <input id="emOptBookmarks" type="checkbox" checked />
            <div>
              <div class="toggle-title">Clickable PDF Bookmarks</div>
              <div class="toggle-sub">Embeds e-Filing 3.0 PDF Outline sidebar</div>
            </div>
          </label>
          <label class="toggle-card">
            <input id="emOptDeskew" type="checkbox" checked />
            <div>
              <div class="toggle-title">Auto-Straighten Tilted Scans</div>
              <div class="toggle-sub">Detects &amp; corrects ±10° tilt cleanly (white fill)</div>
            </div>
          </label>
          <label class="toggle-card">
            <input id="emOptPageNum" type="checkbox" />
            <div>
              <div class="toggle-title">Court Page Numbering</div>
              <div class="toggle-sub">Adds “Page 1 of N” cleanly at top-right</div>
            </div>
          </label>
          <label class="toggle-card">
            <input id="emOptIndex" type="checkbox" />
            <div>
              <div class="toggle-title">Auto-Generate Index Page</div>
              <div class="toggle-sub">Prepends clean unbranded A4 Court Index</div>
            </div>
          </label>
        </div>

        <div class="em-primary-actions">
          <button id="emPreviewBtn" class="btn btn-secondary btn-lg" type="button" disabled>1. Preview, Reorder &amp; Edit Bookmarks</button>
          <button id="emDownloadBtn" class="btn btn-primary btn-lg" type="button" disabled>⬇ Download Court-Ready PDF</button>
        </div>

        <!-- Bookmarks Manager -->
        <div id="emBookmarksWrap" class="em-section em-bm-panel hidden">
          <div class="em-section-head">
            <div>
              <h3 class="em-subtitle">Bookmarks Manager (e-Filing 3.0 Outline)</h3>
              <p class="field-hint">Auto-detected from filenames, text headings &amp; Gemini Vision on scanned pages. Add, edit, or remove anytime.</p>
            </div>
            <button id="emAddBmBtn" class="btn btn-secondary btn-sm" type="button">+ Add Bookmark</button>
          </div>
          <div id="emBmAddRow" class="em-bm-add-row hidden">
            <input id="emNewBmTitle" class="text-input text-sm" type="text" placeholder="Bookmark title (e.g., Annexure P-1)" />
            <input id="emNewBmPage" class="text-input text-sm em-num-input" type="number" min="1" value="1" placeholder="Page" />
            <button id="emSaveNewBm" class="btn btn-primary btn-sm" type="button">Add</button>
            <button id="emCancelNewBm" class="btn btn-ghost btn-sm" type="button">Cancel</button>
          </div>
          <div id="emBmList" class="em-bm-list"></div>
        </div>

        <!-- Visual Page Preview Grid (Lazy-Loaded via IntersectionObserver) -->
        <div id="emPreviewWrap" class="em-section hidden">
          <div class="divider"></div>
          <div class="em-section-head">
            <div>
              <h2 class="section-title">Visual Page Sequence (<span id="emTotalPages">0</span> Pages)</h2>
              <p class="field-hint">Drag or use ◀ ▶ to reorder · ↻ rotate · -1°/+1° straighten · 🔖 bookmark · × delete. Thumbnails load lazily.</p>
            </div>
            <button id="emDownloadBtn2" class="btn btn-primary" type="button">⬇ Download Final PDF</button>
          </div>
          <div id="emPageEmpty" class="empty-state hidden">
            <div class="empty-title">All pages removed</div>
            <div class="empty-sub">Upload files or click “Preview” again to rebuild pages.</div>
          </div>
          <div id="emPageGrid" class="em-grid"></div>
        </div>

        <div class="pricing-bar">
          <span data-i18n="pricingBar">Free Launch Beta — Zero Storage, Unlimited Trial</span>
        </div>
      </div>

      <!-- Inline Bookmark Edit Modal -->
      <div id="emBmModal" class="modal hidden" role="dialog" aria-modal="true" aria-labelledby="emBmModalTitle">
        <div class="modal-backdrop" id="emBmModalBackdrop"></div>
        <div class="modal-dialog em-modal-sm">
          <div class="modal-header">
            <h3 id="emBmModalTitle">Set Page Bookmark</h3>
            <button type="button" class="btn btn-ghost btn-sm" id="emBmModalClose" aria-label="Close">✕</button>
          </div>
          <div class="em-modal-body">
            <label class="field-label" for="emBmModalInput">Bookmark Title (leave blank to remove)</label>
            <input id="emBmModalInput" class="text-input" type="text" placeholder="e.g., Copy of FIR / Annexure P-1" />
          </div>
          <div class="modal-footer">
            <button type="button" class="btn btn-ghost btn-sm" id="emBmModalRemove">Remove Bookmark</button>
            <div class="modal-footer-btns">
              <button type="button" class="btn btn-secondary btn-sm" id="emBmModalCancel">Cancel</button>
              <button type="button" class="btn btn-primary btn-sm" id="emBmModalSave">Save Bookmark</button>
            </div>
          </div>
        </div>
      </div>
    `;

    const $ = (id) => panel.querySelector("#" + id);
    const drop = $("emDrop");
    const fileInput = $("emFileInput");
    const statusEl = $("emStatus");

    function setStatus(msg, type) {
      if (!msg) {
        statusEl.className = "em-status hidden";
        statusEl.textContent = "";
        return;
      }
      statusEl.className = "em-status " + (type || "info");
      statusEl.textContent = msg;
    }

    function setProgress(label, done, total) {
      const wrap = $("emProgressWrap");
      if (!label || total <= 0) {
        wrap.classList.add("hidden");
        return;
      }
      const pct = Math.max(0, Math.min(100, Math.round((done / total) * 100)));
      $("emProgressText").textContent = label;
      $("emProgressPct").textContent = pct + "%";
      $("emProgressFill").style.width = pct + "%";
      wrap.classList.remove("hidden");
    }

    function releaseFileResources(fileObj) {
      if (!fileObj) return;
      if (fileObj.thumbUrl && fileObj.thumbUrl.startsWith("blob:")) {
        try { URL.revokeObjectURL(fileObj.thumbUrl); } catch (_) {}
      }
      if (fileObj.pdfDoc && typeof fileObj.pdfDoc.destroy === "function") {
        try { fileObj.pdfDoc.destroy(); } catch (_) {}
      }
      fileObj.bytes = null;
      fileObj.pdfDoc = null;
      fileObj.aiThumbBase64 = null;
    }

    function disconnectObserver() {
      if (thumbObserver) {
        thumbObserver.disconnect();
        thumbObserver = null;
      }
      renderQueue = [];
    }

    function totalPagesCount() {
      return filesList.reduce((sum, f) => sum + f.pageCount, 0);
    }

    function syncPagesFromFiles() {
      const rebuilt = [];
      for (const f of filesList) {
        for (let p = 0; p < f.pageCount; p++) {
          let bm = "";
          if (f.pageBookmarks && f.pageBookmarks[p]) bm = f.pageBookmarks[p];
          else if (p === 0 && f.bookmarkTitle) bm = f.bookmarkTitle;
          const deskew = (f.pageDeskew && typeof f.pageDeskew[p] === "number") ? f.pageDeskew[p] : 0;
          rebuilt.push({
            uid: "pg_" + Math.random().toString(36).slice(2, 10),
            file: f,
            pageIndexInFile: p,
            rotation: 0,
            deskewAngle: deskew,
            isDigital: Boolean(f.pageIsDigital && f.pageIsDigital[p]),
            thumbUrl: f.isPdf ? null : f.thumbUrl,
            bookmark: bm,
            renderState: f.isPdf ? "idle" : "done",
          });
        }
      }
      pagesList = rebuilt;
      pagesDirty = false;
    }

    function getActiveBookmarks() {
      const list = [];
      if (pagesList.length && !pagesDirty) {
        pagesList.forEach((p, idx) => {
          if (p.bookmark && p.bookmark.trim()) {
            list.push({ title: p.bookmark.trim(), pageIndex: idx, source: "page", uid: p.uid });
          }
        });
      } else {
        let cursor = 0;
        filesList.forEach((f) => {
          let addedFirst = false;
          if (f.pageBookmarks) {
            Object.keys(f.pageBookmarks)
              .map(Number)
              .sort((a, b) => a - b)
              .forEach((pIdx) => {
                const t = (f.pageBookmarks[pIdx] || "").trim();
                if (t && pIdx >= 0 && pIdx < f.pageCount) {
                  if (pIdx === 0) addedFirst = true;
                  list.push({ title: t, pageIndex: cursor + pIdx, source: "file", fileId: f.id, filePage: pIdx });
                }
              });
          }
          if (!addedFirst && f.bookmarkTitle && f.bookmarkTitle.trim()) {
            list.push({ title: f.bookmarkTitle.trim(), pageIndex: cursor, source: "file", fileId: f.id, filePage: 0 });
          }
          cursor += f.pageCount;
        });
      }

      const maxPg = Math.max(1, pagesList.length && !pagesDirty ? pagesList.length : totalPagesCount());
      customBookmarks.forEach((cb, ci) => {
        const pgIdx = Math.max(0, Math.min(maxPg - 1, (Number(cb.pageNum) || 1) - 1));
        if (cb.title && cb.title.trim()) {
          list.push({ title: cb.title.trim(), pageIndex: pgIdx, source: "custom", customIdx: ci });
        }
      });

      list.sort((a, b) => a.pageIndex - b.pageIndex);
      return list;
    }

    function renderFileList() {
      const hasFiles = filesList.length > 0;
      $("emFileEmpty").classList.toggle("hidden", hasFiles);
      $("emFileListWrap").classList.toggle("hidden", !hasFiles);
      $("emBookmarksWrap").classList.toggle("hidden", !hasFiles);
      $("emClearBtn").classList.toggle("hidden", !hasFiles);
      $("emPreviewBtn").disabled = !hasFiles;
      $("emDownloadBtn").disabled = !hasFiles;

      const totalPgs = totalPagesCount();
      $("emFileCount").textContent = `${filesList.length} file(s) · ${totalPgs} total page(s)`;

      const list = $("emFileList");
      list.innerHTML = "";
      filesList.forEach((f, idx) => {
        const scannedNote = f.isPdf && f.pageBookmarks
          ? Object.keys(f.pageBookmarks).length
          : 0;
        const row = document.createElement("div");
        row.className = "em-file-row";
        row.innerHTML = `
          <div class="em-file-info">
            <div class="em-file-name">${idx + 1}. ${escHtml(f.name)}</div>
            <div class="em-file-meta">${formatSize(f.size)} · ${f.pageCount} page(s) · ${f.isPdf ? "PDF" : "Image → A4"}${scannedNote > 0 ? ` · ${scannedNote} bookmark(s)` : ""}</div>
          </div>
          <input class="text-input text-sm em-bm-input" type="text" value="${escHtml(f.bookmarkTitle)}" title="First-page bookmark title" placeholder="Bookmark title..." />
          <div class="em-row-btns">
            <button class="btn btn-secondary btn-xs" type="button" data-act="up" ${idx === 0 ? "disabled" : ""} title="Move Up" aria-label="Move file up">↑</button>
            <button class="btn btn-secondary btn-xs" type="button" data-act="down" ${idx === filesList.length - 1 ? "disabled" : ""} title="Move Down" aria-label="Move file down">↓</button>
            <button class="btn-del" type="button" data-act="del" title="Delete file" aria-label="Delete file">×</button>
          </div>
        `;

        row.querySelector(".em-bm-input").addEventListener("input", (e) => {
          f.bookmarkTitle = e.target.value;
          if (f.pageBookmarks) f.pageBookmarks[0] = e.target.value;
          if (!pagesDirty && pagesList.length) {
            const firstPg = pagesList.find((p) => p.file.id === f.id && p.pageIndexInFile === 0);
            if (firstPg) {
              firstPg.bookmark = f.bookmarkTitle;
              updateThumbBookmarkTag(firstPg.uid, firstPg.bookmark);
            }
          }
          renderBookmarksManager();
        });

        row.querySelector('[data-act="up"]').addEventListener("click", () => {
          if (idx === 0) return;
          [filesList[idx - 1], filesList[idx]] = [filesList[idx], filesList[idx - 1]];
          pagesDirty = true;
          renderFileList();
          if (!$("emPreviewWrap").classList.contains("hidden")) {
            syncPagesFromFiles();
            renderPageGrid();
          }
        });

        row.querySelector('[data-act="down"]').addEventListener("click", () => {
          if (idx >= filesList.length - 1) return;
          [filesList[idx + 1], filesList[idx]] = [filesList[idx], filesList[idx + 1]];
          pagesDirty = true;
          renderFileList();
          if (!$("emPreviewWrap").classList.contains("hidden")) {
            syncPagesFromFiles();
            renderPageGrid();
          }
        });

        row.querySelector('[data-act="del"]').addEventListener("click", () => {
          const [removed] = filesList.splice(idx, 1);
          releaseFileResources(removed);
          pagesDirty = true;
          if (!filesList.length) {
            scanEpoch++;
            setProgress("", 0, 0);
            pagesList = [];
            customBookmarks = [];
            disconnectObserver();
            $("emPreviewWrap").classList.add("hidden");
            setStatus("");
          } else if (!$("emPreviewWrap").classList.contains("hidden")) {
            pagesList = pagesList.filter((p) => p.file.id !== removed.id);
            pagesDirty = false;
            renderPageGrid();
          }
          renderFileList();
        });

        list.appendChild(row);
      });

      renderBookmarksManager();
    }

    function renderBookmarksManager() {
      const bmListEl = $("emBmList");
      const maxPg = Math.max(1, pagesList.length && !pagesDirty ? pagesList.length : totalPagesCount());
      $("emNewBmPage").max = String(maxPg);
      const bms = getActiveBookmarks();

      bmListEl.innerHTML = "";
      if (!bms.length) {
        bmListEl.innerHTML = `<div class="em-bm-empty">No bookmarks yet. Click “Auto-Detect All Bookmarks” or “+ Add Bookmark”.</div>`;
        return;
      }

      bms.forEach((bm) => {
        const row = document.createElement("div");
        row.className = "em-bm-row";
        row.innerHTML = `
          <span class="em-bm-icon" aria-hidden="true">🔖</span>
          <input class="text-input text-sm em-bm-edit-title" type="text" value="${escHtml(bm.title)}" aria-label="Bookmark title" />
          <input class="text-input text-sm em-num-input em-bm-edit-page" type="number" min="1" max="${maxPg}" value="${bm.pageIndex + 1}" ${bm.source === "custom" ? "" : 'readonly title="Reorder page to move this bookmark"'} aria-label="Bookmark page number" />
          <button class="btn-del btn-del-sm" type="button" title="Remove bookmark" aria-label="Remove bookmark">×</button>
        `;

        row.querySelector(".em-bm-edit-title").addEventListener("input", (e) => {
          const val = e.target.value;
          if (bm.source === "page") {
            const p = pagesList.find((x) => x.uid === bm.uid);
            if (p) {
              p.bookmark = val;
              if (p.file.pageBookmarks) p.file.pageBookmarks[p.pageIndexInFile] = val;
              if (p.pageIndexInFile === 0) p.file.bookmarkTitle = val;
            }
          } else if (bm.source === "file") {
            const f = filesList.find((x) => x.id === bm.fileId);
            if (f) {
              if (bm.filePage === 0) f.bookmarkTitle = val;
              if (f.pageBookmarks) f.pageBookmarks[bm.filePage] = val;
            }
          } else if (bm.source === "custom" && customBookmarks[bm.customIdx]) {
            customBookmarks[bm.customIdx].title = val;
          }
          updateThumbBookmarkTag(bm.uid, val);
        });

        const pgInput = row.querySelector(".em-bm-edit-page");
        if (bm.source === "custom") {
          pgInput.addEventListener("change", (e) => {
            customBookmarks[bm.customIdx].pageNum = Math.max(1, Math.min(maxPg, parseInt(e.target.value, 10) || 1));
            renderBookmarksManager();
          });
        }

        row.querySelector(".btn-del").addEventListener("click", () => {
          if (bm.source === "page") {
            const p = pagesList.find((x) => x.uid === bm.uid);
            if (p) {
              p.bookmark = "";
              if (p.pageIndexInFile === 0) p.file.bookmarkTitle = "";
              if (p.file.pageBookmarks) delete p.file.pageBookmarks[p.pageIndexInFile];
            }
            renderPageGrid();
          } else if (bm.source === "file") {
            const f = filesList.find((x) => x.id === bm.fileId);
            if (f) {
              if (bm.filePage === 0) f.bookmarkTitle = "";
              if (f.pageBookmarks) delete f.pageBookmarks[bm.filePage];
            }
            renderFileList();
          } else if (bm.source === "custom") {
            customBookmarks.splice(bm.customIdx, 1);
            renderBookmarksManager();
          }
        });

        bmListEl.appendChild(row);
      });
    }

    function updateThumbBookmarkTag(uid, newTitle) {
      if (!uid) return;
      const tag = panel.querySelector(`.em-bm-slot[data-uid="${uid}"]`);
      if (!tag) return;
      const clean = (newTitle || "").trim();
      if (clean) {
        tag.innerHTML = `<div class="em-bm-tag" title="${escHtml(clean)}">🔖 ${escHtml(clean)}</div>`;
      } else {
        const p = pagesList.find((x) => x.uid === uid);
        const sub = p ? `${p.file.name} (p.${p.pageIndexInFile + 1})` : "";
        tag.innerHTML = `<div class="em-page-sub" title="${escHtml(sub)}">${escHtml(sub)}</div>`;
      }
    }

    function updatePageAngleUI(item) {
      const card = panel.querySelector(`.em-page-card[data-uid="${item.uid}"]`);
      if (!card) return;
      const img = card.querySelector(`img[data-uid="${item.uid}"]`);
      if (img) img.style.transform = `rotate(${item.rotation + item.deskewAngle}deg)`;
      const badge = card.querySelector(".em-angle-badge");
      if (badge) {
        badge.textContent = formatAngle(item.deskewAngle);
        badge.classList.toggle("tilted", Math.abs(item.deskewAngle) >= 0.1);
      }
    }

    // ---------- Hybrid Smart Auto-Bookmarking + Auto-Deskew Scan ----------
    async function runSmartAutoBookmarks(targetFilesOnly) {
      if (isScanning || !filesList.length) return;
      const filesToScan = targetFilesOnly && targetFilesOnly.length ? targetFilesOnly : filesList;
      const totalScanPages = filesToScan.reduce((sum, f) => sum + f.pageCount, 0);
      if (totalScanPages <= 0) return;

      isScanning = true;
      const myEpoch = ++scanEpoch;
      const scanBtn = $("emDeepScanBtn");
      if (scanBtn) scanBtn.disabled = true;

      const doDeskew = Boolean($("emOptDeskew") && $("emOptDeskew").checked);
      let processed = 0;
      let foundCount = 0;
      let tiltedCount = 0;
      let lastLabel = "";
      let aiAvailable = true;
      let aiNotice = "";
      const scannedBatch = []; // { pageNumber, imageBase64, fileRef, filePageIdx }
      const globalPageMap = new Map(); // globalPageNum -> { fileRef, filePageIdx }

      const applyBookmark = (fileObj, pIdx, title) => {
        if (!fileObj.pageBookmarks) fileObj.pageBookmarks = {};
        fileObj.pageBookmarks[pIdx] = title;
        if (pIdx === 0) fileObj.bookmarkTitle = title;
        if (!pagesDirty && pagesList.length) {
          const matchPg = pagesList.find((x) => x.file.id === fileObj.id && x.pageIndexInFile === pIdx);
          if (matchPg) {
            matchPg.bookmark = title;
            updateThumbBookmarkTag(matchPg.uid, title);
          }
        }
        foundCount++;
      };

      const flushBatch = async (rangeLabel) => {
        if (!scannedBatch.length || !aiAvailable || myEpoch !== scanEpoch) {
          scannedBatch.length = 0;
          return;
        }
        const batchCopy = scannedBatch.splice(0, scannedBatch.length);
        setProgress(`AI scanning ${rangeLabel} of ${totalScanPages}…`, processed, totalScanPages);

        const reqPages = batchCopy.map((b) => ({
          pageNumber: b.pageNumber,
          imageBase64: b.imageBase64,
        }));
        const res = await fetchSmartBookmarksBatch(reqPages, lastLabel);
        if (myEpoch !== scanEpoch) return;

        if (res.lastLabel) lastLabel = res.lastLabel;
        if (Array.isArray(res.bookmarks)) {
          res.bookmarks.forEach((bm) => {
            const ref = globalPageMap.get(bm.pageNumber);
            if (ref && bm.title) {
              applyBookmark(ref.fileRef, ref.filePageIdx, bm.title);
            }
          });
        }
        if (res.notice) {
          aiNotice = res.notice;
          if (!res.ai_used) {
            // Stop sending remaining scanned batches if key missing / rate limited / server unreachable
            aiAvailable = false;
          }
        }
        renderBookmarksManager();
      };

      try {
        let globalPageNum = 0;
        let batchStart = 0;

        for (const f of filesToScan) {
          if (myEpoch !== scanEpoch) break;
          if (!f.pageBookmarks) f.pageBookmarks = {};
          if (!f.pageDeskew) f.pageDeskew = {};
          if (!f.pageIsDigital) f.pageIsDigital = {};

          if (f.isPdf && f.pdfDoc) {
            for (let p = 0; p < f.pageCount; p++) {
              if (myEpoch !== scanEpoch) break;
              globalPageNum++;
              processed++;
              setProgress(`Scanning page ${processed} of ${totalScanPages}…`, processed - 1, totalScanPages);

              let pageText = "";
              let pageObj = null;
              try {
                pageObj = await f.pdfDoc.getPage(p + 1);
                const tc = await pageObj.getTextContent();
                pageText = tc.items.map((it) => it.str).join(" ").replace(/\s+/g, " ").trim();
              } catch (_) {}

              const isDigital = pageText.length >= 40;
              f.pageIsDigital[p] = isDigital;

              if (isDigital) {
                // Fast local heading check on digital text PDF pages (0 API calls)
                const heading = detectHeadingFromText(pageText);
                if (heading && heading.toLowerCase() !== lastLabel.toLowerCase()) {
                  applyBookmark(f, p, heading);
                  lastLabel = heading;
                } else if (p === 0 && f.bookmarkTitle && !f.pageBookmarks[0]) {
                  lastLabel = f.bookmarkTitle;
                }
              } else if (pageObj) {
                // Scanned image page -> render compact ~450px JPEG once for BOTH AI Vision & Auto-Deskew
                try {
                  const baseVp = pageObj.getViewport({ scale: 1 });
                  const aiScale = Math.min(1.0, Math.max(0.25, SMART_THUMB_WIDTH / Math.max(1, baseVp.width)));
                  const vp = pageObj.getViewport({ scale: aiScale });
                  const canvas = document.createElement("canvas");
                  canvas.width = Math.max(1, Math.round(vp.width));
                  canvas.height = Math.max(1, Math.round(vp.height));
                  const ctx = canvas.getContext("2d", { alpha: false });
                  ctx.fillStyle = "#FFFFFF";
                  ctx.fillRect(0, 0, canvas.width, canvas.height);
                  await pageObj.render({ canvasContext: ctx, viewport: vp }).promise;

                  if (doDeskew) {
                    const angle = detectDeskewAngleFromCanvas(canvas);
                    if (Math.abs(angle) >= 0.5) {
                      f.pageDeskew[p] = angle;
                      tiltedCount++;
                      const matchPg = pagesList.find((x) => x.file.id === f.id && x.pageIndexInFile === p);
                      if (matchPg) {
                        matchPg.deskewAngle = angle;
                        updatePageAngleUI(matchPg);
                      }
                    }
                  }

                  if (aiAvailable) {
                    const b64 = canvas.toDataURL("image/jpeg", 0.62);
                    if (!scannedBatch.length) batchStart = globalPageNum;
                    globalPageMap.set(globalPageNum, { fileRef: f, filePageIdx: p });
                    scannedBatch.push({
                      pageNumber: globalPageNum,
                      imageBase64: b64,
                      fileRef: f,
                      filePageIdx: p,
                    });
                    if (scannedBatch.length >= SMART_BATCH_SIZE) {
                      await flushBatch(`pages ${batchStart}-${globalPageNum}`);
                    }
                  }
                } catch (_) {}
              }
            }
          } else {
            // Standalone image (camera photo)
            globalPageNum++;
            processed++;
            f.pageIsDigital[0] = false;
            if (doDeskew && typeof f.autoDeskewAngle === "number" && Math.abs(f.autoDeskewAngle) >= 0.5) {
              f.pageDeskew[0] = f.autoDeskewAngle;
              tiltedCount++;
              const matchPg = pagesList.find((x) => x.file.id === f.id && x.pageIndexInFile === 0);
              if (matchPg) {
                matchPg.deskewAngle = f.autoDeskewAngle;
                updatePageAngleUI(matchPg);
              }
            }
            if (aiAvailable && f.aiThumbBase64) {
              if (!scannedBatch.length) batchStart = globalPageNum;
              globalPageMap.set(globalPageNum, { fileRef: f, filePageIdx: 0 });
              scannedBatch.push({
                pageNumber: globalPageNum,
                imageBase64: f.aiThumbBase64,
                fileRef: f,
                filePageIdx: 0,
              });
              if (scannedBatch.length >= SMART_BATCH_SIZE) {
                await flushBatch(`pages ${batchStart}-${globalPageNum}`);
              }
            }
          }
        }

        if (scannedBatch.length > 0 && aiAvailable) {
          await flushBatch(`pages ${batchStart}-${globalPageNum}`);
        }

        if (myEpoch === scanEpoch) {
          setProgress(`Complete (${totalScanPages} pages scanned)`, totalScanPages, totalScanPages);
          setTimeout(() => {
            if (myEpoch === scanEpoch && !isScanning) setProgress("", 0, 0);
          }, 2200);
          renderFileList();
          if (!$("emPreviewWrap").classList.contains("hidden") && pagesDirty) {
            syncPagesFromFiles();
            renderPageGrid();
          }
          const parts = [];
          parts.push(`Detected ${foundCount} bookmark(s) across ${totalScanPages} page(s).`);
          if (tiltedCount > 0) parts.push(`Auto-straightened ${tiltedCount} tilted scan(s).`);
          if (aiNotice) parts.push(aiNotice);
          setStatus(parts.join(" "), aiNotice && foundCount === 0 ? "info" : "ok");
        }
      } finally {
        if (myEpoch === scanEpoch) {
          isScanning = false;
          if (scanBtn) scanBtn.disabled = filesList.length === 0;
        }
      }
    }

    // ---------- Lazy Thumbnail Queue (IntersectionObserver) ----------
    function enqueueThumbnailRender(item) {
      if (!item || !item.file.isPdf || item.thumbUrl || item.renderState === "queued" || item.renderState === "rendering") {
        return;
      }
      item.renderState = "queued";
      renderQueue.push(item);
      pumpRenderQueue();
    }

    function pumpRenderQueue() {
      while (activeRenders < MAX_CONCURRENT_RENDERS && renderQueue.length > 0) {
        const item = renderQueue.shift();
        if (!item || !item.file.pdfDoc || item.thumbUrl) continue;
        item.renderState = "rendering";
        activeRenders++;
        renderSingleThumbnail(item).finally(() => {
          activeRenders--;
          pumpRenderQueue();
        });
      }
    }

    async function renderSingleThumbnail(item) {
      try {
        const page = await item.file.pdfDoc.getPage(item.pageIndexInFile + 1);
        const baseVp = page.getViewport({ scale: 1 });
        const targetW = 240;
        const scale = Math.min(0.6, Math.max(0.18, targetW / Math.max(1, baseVp.width)));
        const vp = page.getViewport({ scale });
        const canvas = document.createElement("canvas");
        canvas.width = Math.max(1, Math.round(vp.width));
        canvas.height = Math.max(1, Math.round(vp.height));
        const ctx = canvas.getContext("2d", { alpha: false });
        ctx.fillStyle = "#FFFFFF";
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        await page.render({ canvasContext: ctx, viewport: vp }).promise;

        // If user toggled Auto-Straighten on and this scanned page wasn't analyzed yet
        if (
          $("emOptDeskew") &&
          $("emOptDeskew").checked &&
          !item.isDigital &&
          item.deskewAngle === 0 &&
          !(item.file.pageDeskew && item.file.pageDeskew[item.pageIndexInFile] !== undefined)
        ) {
          const angle = detectDeskewAngleFromCanvas(canvas);
          if (!item.file.pageDeskew) item.file.pageDeskew = {};
          item.file.pageDeskew[item.pageIndexInFile] = angle;
          item.deskewAngle = angle;
        }

        item.thumbUrl = canvas.toDataURL("image/jpeg", 0.72);
        item.renderState = "done";

        const imgEl = panel.querySelector(`img[data-uid="${item.uid}"]`);
        if (imgEl) {
          imgEl.src = item.thumbUrl;
          imgEl.classList.add("loaded");
          const skel = imgEl.parentElement && imgEl.parentElement.querySelector(".em-thumb-skel");
          if (skel) skel.remove();
        }
        updatePageAngleUI(item);
      } catch (_) {
        item.renderState = "error";
      }
    }

    function setupThumbnailObserver() {
      disconnectObserver();
      if (!("IntersectionObserver" in window)) {
        pagesList.forEach((p) => {
          if (p.file.isPdf && !p.thumbUrl) enqueueThumbnailRender(p);
        });
        return;
      }

      thumbObserver = new IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            if (!entry.isIntersecting) return;
            const uid = entry.target.dataset.uid;
            const item = pagesList.find((x) => x.uid === uid);
            if (item && item.file.isPdf && !item.thumbUrl) {
              enqueueThumbnailRender(item);
            }
            if (thumbObserver) thumbObserver.unobserve(entry.target);
          });
        },
        { root: null, rootMargin: "240px 0px", threshold: 0.01 }
      );

      panel.querySelectorAll(".em-thumb-wrap[data-uid]").forEach((el) => {
        const item = pagesList.find((x) => x.uid === el.dataset.uid);
        if (item && item.file.isPdf && !item.thumbUrl) {
          thumbObserver.observe(el);
        }
      });
    }

    function renderPageGrid() {
      const grid = $("emPageGrid");
      const emptyEl = $("emPageEmpty");
      $("emTotalPages").textContent = String(pagesList.length);
      grid.innerHTML = "";

      if (!pagesList.length) {
        emptyEl.classList.remove("hidden");
        disconnectObserver();
        renderBookmarksManager();
        return;
      }
      emptyEl.classList.add("hidden");

      pagesList.forEach((p, idx) => {
        const card = document.createElement("div");
        card.className = "em-page-card";
        card.draggable = true;
        card.dataset.idx = String(idx);
        card.dataset.uid = p.uid;

        const bmHtml = p.bookmark && p.bookmark.trim()
          ? `<div class="em-bm-tag" title="${escHtml(p.bookmark)}">🔖 ${escHtml(p.bookmark)}</div>`
          : `<div class="em-page-sub" title="${escHtml(p.file.name)} (p.${p.pageIndexInFile + 1})">${escHtml(p.file.name)} (p.${p.pageIndexInFile + 1})</div>`;
        const totalDeg = p.rotation + p.deskewAngle;
        const isTilted = Math.abs(p.deskewAngle) >= 0.1;

        card.innerHTML = `
          <div class="em-page-bar">
            <span>Page ${idx + 1}</span>
            <button class="btn-del btn-del-xs" type="button" data-act="del" title="Delete page" aria-label="Delete page ${idx + 1}">×</button>
          </div>
          <div class="em-thumb-wrap" data-uid="${p.uid}">
            ${p.thumbUrl ? "" : '<div class="em-thumb-skel skeleton"></div>'}
            <img data-uid="${p.uid}" src="${p.thumbUrl || ""}" class="${p.thumbUrl ? "loaded" : ""}" style="transform:rotate(${totalDeg}deg);" alt="Page ${idx + 1}" />
          </div>
          <div class="em-bm-slot" data-uid="${p.uid}" role="button" tabindex="0" title="Click to edit bookmark">${bmHtml}</div>
          <div class="em-page-actions">
            <button class="em-mini-btn" type="button" data-act="left" ${idx === 0 ? "disabled" : ""} title="Move left" aria-label="Move page left">◀</button>
            <button class="em-mini-btn" type="button" data-act="rot" title="Rotate 90°" aria-label="Rotate page 90 degrees">↻</button>
            <button class="em-mini-btn" type="button" data-act="bm" title="Add or edit bookmark" aria-label="Set bookmark">🔖</button>
            <button class="em-mini-btn" type="button" data-act="right" ${idx === pagesList.length - 1 ? "disabled" : ""} title="Move right" aria-label="Move page right">▶</button>
          </div>
          <div class="em-deskew-row">
            <button class="em-deskew-btn" type="button" data-act="tilt-left" title="Tilt -1° (counter-clockwise)">-1°</button>
            <span class="em-angle-badge${isTilted ? " tilted" : ""}" title="Click to reset tilt to 0°" style="cursor:pointer;">${formatAngle(p.deskewAngle)}</span>
            <button class="em-deskew-btn" type="button" data-act="tilt-right" title="Tilt +1° (clockwise)">+1°</button>
          </div>
        `;

        card.addEventListener("dragstart", (e) => {
          dragFromIdx = idx;
          card.classList.add("dragging");
          e.dataTransfer.effectAllowed = "move";
        });
        card.addEventListener("dragend", () => {
          card.classList.remove("dragging");
          grid.querySelectorAll(".em-page-card").forEach((c) => c.classList.remove("drag-over"));
        });
        card.addEventListener("dragover", (e) => {
          e.preventDefault();
          card.classList.add("drag-over");
        });
        card.addEventListener("dragleave", () => card.classList.remove("drag-over"));
        card.addEventListener("drop", (e) => {
          e.preventDefault();
          card.classList.remove("drag-over");
          if (dragFromIdx === null || dragFromIdx === idx) return;
          const [moved] = pagesList.splice(dragFromIdx, 1);
          pagesList.splice(idx, 0, moved);
          dragFromIdx = null;
          renderPageGrid();
        });

        card.querySelector('[data-act="left"]').addEventListener("click", () => {
          if (idx === 0) return;
          [pagesList[idx - 1], pagesList[idx]] = [pagesList[idx], pagesList[idx - 1]];
          renderPageGrid();
        });
        card.querySelector('[data-act="right"]').addEventListener("click", () => {
          if (idx >= pagesList.length - 1) return;
          [pagesList[idx + 1], pagesList[idx]] = [pagesList[idx], pagesList[idx + 1]];
          renderPageGrid();
        });
        card.querySelector('[data-act="rot"]').addEventListener("click", () => {
          p.rotation = (p.rotation + 90) % 360;
          updatePageAngleUI(p);
        });
        card.querySelector('[data-act="tilt-left"]').addEventListener("click", () => {
          p.deskewAngle = Math.max(-15, Math.round((p.deskewAngle - 1) * 10) / 10);
          if (!p.file.pageDeskew) p.file.pageDeskew = {};
          p.file.pageDeskew[p.pageIndexInFile] = p.deskewAngle;
          updatePageAngleUI(p);
        });
        card.querySelector('[data-act="tilt-right"]').addEventListener("click", () => {
          p.deskewAngle = Math.min(15, Math.round((p.deskewAngle + 1) * 10) / 10);
          if (!p.file.pageDeskew) p.file.pageDeskew = {};
          p.file.pageDeskew[p.pageIndexInFile] = p.deskewAngle;
          updatePageAngleUI(p);
        });
        card.querySelector(".em-angle-badge").addEventListener("click", () => {
          p.deskewAngle = 0;
          if (!p.file.pageDeskew) p.file.pageDeskew = {};
          p.file.pageDeskew[p.pageIndexInFile] = 0;
          updatePageAngleUI(p);
        });
        card.querySelector('[data-act="del"]').addEventListener("click", () => {
          pagesList.splice(idx, 1);
          renderPageGrid();
        });
        card.querySelector('[data-act="bm"]').addEventListener("click", () => openBmModal(p.uid));
        card.querySelector(".em-bm-slot").addEventListener("click", () => openBmModal(p.uid));

        grid.appendChild(card);
      });

      setupThumbnailObserver();
      renderBookmarksManager();
    }

    // ---------- Inline Bookmark Modal ----------
    function openBmModal(uid) {
      const p = pagesList.find((x) => x.uid === uid);
      if (!p) return;
      editingPageUid = uid;
      $("emBmModalTitle").textContent = `Bookmark for Page ${pagesList.indexOf(p) + 1}`;
      $("emBmModalInput").value = p.bookmark || "";
      $("emBmModal").classList.remove("hidden");
      setTimeout(() => $("emBmModalInput").focus(), 40);
    }

    function closeBmModal() {
      editingPageUid = null;
      $("emBmModal").classList.add("hidden");
    }

    $("emBmModalClose").addEventListener("click", closeBmModal);
    $("emBmModalCancel").addEventListener("click", closeBmModal);
    $("emBmModalBackdrop").addEventListener("click", closeBmModal);
    $("emBmModalRemove").addEventListener("click", () => {
      if (editingPageUid) {
        const p = pagesList.find((x) => x.uid === editingPageUid);
        if (p) {
          p.bookmark = "";
          if (p.pageIndexInFile === 0) p.file.bookmarkTitle = "";
          if (p.file.pageBookmarks) delete p.file.pageBookmarks[p.pageIndexInFile];
          updateThumbBookmarkTag(p.uid, "");
          renderBookmarksManager();
        }
      }
      closeBmModal();
    });
    $("emBmModalSave").addEventListener("click", () => {
      if (editingPageUid) {
        const p = pagesList.find((x) => x.uid === editingPageUid);
        const val = $("emBmModalInput").value.trim();
        if (p) {
          p.bookmark = val;
          if (!p.file.pageBookmarks) p.file.pageBookmarks = {};
          if (val) p.file.pageBookmarks[p.pageIndexInFile] = val;
          else delete p.file.pageBookmarks[p.pageIndexInFile];
          updateThumbBookmarkTag(p.uid, val);
          renderBookmarksManager();
        }
      }
      closeBmModal();
    });
    $("emBmModalInput").addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        $("emBmModalSave").click();
      }
    });

    // ---------- Add Bookmark Row ----------
    $("emAddBmBtn").addEventListener("click", () => {
      $("emBmAddRow").classList.toggle("hidden");
      if (!$("emBmAddRow").classList.contains("hidden")) $("emNewBmTitle").focus();
    });
    $("emCancelNewBm").addEventListener("click", () => {
      $("emBmAddRow").classList.add("hidden");
      $("emNewBmTitle").value = "";
    });
    $("emSaveNewBm").addEventListener("click", () => {
      const title = $("emNewBmTitle").value.trim();
      const pageNum = Math.max(1, parseInt($("emNewBmPage").value, 10) || 1);
      if (!title) return;
      customBookmarks.push({ title, pageNum });
      $("emNewBmTitle").value = "";
      $("emBmAddRow").classList.add("hidden");
      renderBookmarksManager();
    });

    // ---------- Upload & File Handlers ----------
    $("emSelectBtn").addEventListener("click", (e) => {
      e.stopPropagation();
      fileInput.click();
    });
    drop.addEventListener("click", () => fileInput.click());
    drop.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        fileInput.click();
      }
    });
    drop.addEventListener("dragover", (e) => {
      e.preventDefault();
      drop.classList.add("drag");
    });
    drop.addEventListener("dragleave", () => drop.classList.remove("drag"));
    drop.addEventListener("drop", (e) => {
      e.preventDefault();
      drop.classList.remove("drag");
      handleFiles(e.dataTransfer.files);
    });
    fileInput.addEventListener("change", () => {
      handleFiles(fileInput.files);
      fileInput.value = "";
    });

    $("emClearBtn").addEventListener("click", (e) => {
      e.stopPropagation();
      scanEpoch++;
      setProgress("", 0, 0);
      disconnectObserver();
      filesList.forEach(releaseFileResources);
      filesList = [];
      pagesList = [];
      customBookmarks = [];
      pagesDirty = false;
      $("emPreviewWrap").classList.add("hidden");
      renderFileList();
      setStatus("");
    });

    async function handleFiles(fileListObj) {
      const incoming = Array.from(fileListObj || []);
      if (!incoming.length) return;
      setStatus(`Reading ${incoming.length} file(s) locally…`, "info");

      const newlyAdded = [];
      let skippedDup = 0;
      const errors = [];

      for (const f of incoming) {
        if (filesList.some((x) => x.name === f.name && x.size === f.size && x.lastModified === f.lastModified)) {
          skippedDup++;
          continue;
        }
        try {
          const isPdf = f.type === "application/pdf" || /\.pdf$/i.test(f.name);
          const isImg = (f.type && f.type.startsWith("image/")) || /\.(jpe?g|png|webp)$/i.test(f.name);
          if (!isPdf && !isImg) {
            errors.push(`${f.name} (unsupported format)`);
            continue;
          }

          if (isPdf) {
            const rawBytes = new Uint8Array(await f.arrayBuffer());
            const pdfTask = window.pdfjsLib.getDocument({ data: rawBytes.slice(0) });
            const pdfDoc = await pdfTask.promise;
            let firstPageText = "";
            try {
              const p1 = await pdfDoc.getPage(1);
              const tc = await p1.getTextContent();
              firstPageText = tc.items.map((it) => it.str).join(" ");
            } catch (_) {}

            const fileObj = {
              id: "f_" + Math.random().toString(36).slice(2, 10),
              name: f.name,
              size: f.size,
              lastModified: f.lastModified,
              isPdf: true,
              bytes: rawBytes,
              thumbUrl: null,
              aiThumbBase64: null,
              autoDeskewAngle: 0,
              pageCount: pdfDoc.numPages,
              pdfDoc,
              bookmarkTitle: guessTitle(f.name, firstPageText),
              pageBookmarks: {},
              pageDeskew: {},
              pageIsDigital: {},
            };
            filesList.push(fileObj);
            newlyAdded.push(fileObj);
          } else {
            const info = await imageFileToInfo(f);
            const thumbUrl = URL.createObjectURL(f);
            const deskewAngle = $("emOptDeskew") && $("emOptDeskew").checked ? info.deskewAngle : 0;
            const fileObj = {
              id: "f_" + Math.random().toString(36).slice(2, 10),
              name: f.name,
              size: f.size,
              lastModified: f.lastModified,
              isPdf: false,
              bytes: info.bytes,
              thumbUrl,
              aiThumbBase64: info.aiBase64,
              autoDeskewAngle: info.deskewAngle,
              pageCount: 1,
              pdfDoc: null,
              bookmarkTitle: guessTitle(f.name, ""),
              pageBookmarks: {},
              pageDeskew: { 0: deskewAngle },
              pageIsDigital: { 0: false },
            };
            filesList.push(fileObj);
            newlyAdded.push(fileObj);
          }
        } catch (err) {
          console.error("Failed reading file:", f.name, err);
          errors.push(`${f.name} (${err.message || "could not read"})`);
        }
      }

      if (newlyAdded.length > 0) pagesDirty = true;
      renderFileList();
      if (newlyAdded.length > 0 && !$("emPreviewWrap").classList.contains("hidden")) {
        syncPagesFromFiles();
        renderPageGrid();
      }

      if (errors.length) {
        setStatus(`Added ${newlyAdded.length} file(s). Failed: ${errors.join("; ")}`, "err");
      } else if (skippedDup > 0 && newlyAdded.length === 0) {
        setStatus(`Skipped ${skippedDup} duplicate file(s).`, "info");
      } else if (newlyAdded.length > 0) {
        setStatus(`Added ${newlyAdded.length} file(s)${skippedDup ? ` (skipped ${skippedDup} duplicate)` : ""}. Running smart scan…`, "info");
        // Automatically detect bookmarks & deskew angles for newly uploaded files
        runSmartAutoBookmarks(newlyAdded);
      }
    }

    $("emDeepScanBtn").addEventListener("click", () => runSmartAutoBookmarks(null));

    $("emOptDeskew").addEventListener("change", (e) => {
      if (!e.target.checked) {
        // Clear auto-applied deskew angles cleanly on preview
        filesList.forEach((f) => { f.pageDeskew = {}; });
        pagesList.forEach((p) => {
          p.deskewAngle = 0;
          updatePageAngleUI(p);
        });
        setStatus("Auto-straighten disabled (manual -1°/+1° controls remain active).", "info");
      } else if (filesList.length > 0) {
        // Re-apply stored camera photo angles and trigger scan for scanned PDF pages
        filesList.forEach((f) => {
          if (!f.isPdf && f.autoDeskewAngle) {
            f.pageDeskew = { 0: f.autoDeskewAngle };
          }
        });
        if (pagesList.length) {
          pagesList.forEach((p) => {
            if (!p.file.isPdf && p.file.autoDeskewAngle) {
              p.deskewAngle = p.file.autoDeskewAngle;
              updatePageAngleUI(p);
            }
          });
        }
        runSmartAutoBookmarks(null);
      }
    });

    $("emPreviewBtn").addEventListener("click", () => {
      if (!filesList.length) return;
      if (!pagesList.length || pagesDirty) syncPagesFromFiles();
      $("emPreviewWrap").classList.remove("hidden");
      renderPageGrid();
      setStatus(`Preview ready (${pagesList.length} pages). Thumbnails load lazily as you scroll.`, "ok");
      $("emPreviewWrap").scrollIntoView({ behavior: "smooth", block: "start" });
    });

    // ---------- Export Final Court-Ready PDF (with White-Fill Deskew & e-Filing 3.0 Outlines) ----------
    async function exportFinalPdf() {
      if (!filesList.length) return;
      const dl1 = $("emDownloadBtn");
      const dl2 = $("emDownloadBtn2");
      dl1.disabled = true;
      if (dl2) dl2.disabled = true;
      setStatus("Assembling court-ready PDF locally in your browser…", "info");

      try {
        const { PDFDocument, StandardFonts, rgb, degrees } = window.PDFLib;
        if (!pagesList.length || pagesDirty) syncPagesFromFiles();
        if (!pagesList.length) {
          setStatus("No pages available to export.", "err");
          return;
        }

        const outPdf = await PDFDocument.create();
        const loadedSources = new Map();
        const bookmarks = [];

        for (let i = 0; i < pagesList.length; i++) {
          const item = pagesList[i];
          if (item.bookmark && item.bookmark.trim()) {
            bookmarks.push({ title: item.bookmark.trim(), pageIndex: i });
          }

          const hasDeskew = Math.abs(item.deskewAngle || 0) >= 0.1;

          if (item.file.isPdf && !hasDeskew) {
            // 100% lossless 1:1 vector preservation when no fractional deskew is needed
            let src = loadedSources.get(item.file.id);
            if (!src) {
              src = await PDFDocument.load(item.file.bytes, { ignoreEncryption: true });
              loadedSources.set(item.file.id, src);
            }
            const [copied] = await outPdf.copyPages(src, [item.pageIndexInFile]);
            if (item.rotation) {
              const cur = copied.getRotation().angle || 0;
              copied.setRotation(degrees((cur + item.rotation) % 360));
            }
            outPdf.addPage(copied);
          } else if (item.file.isPdf && hasDeskew) {
            // Fractional deskew on scanned PDF page: render with solid white fill (zero black corners)
            const pgObj = await item.file.pdfDoc.getPage(item.pageIndexInFile + 1);
            const baseVp = pgObj.getViewport({ scale: 1 });
            const printScale = Math.min(2.2, Math.max(1.2, 2000 / Math.max(1, baseVp.width, baseVp.height)));
            const vp = pgObj.getViewport({ scale: printScale });

            const rawCanvas = document.createElement("canvas");
            rawCanvas.width = Math.max(1, Math.round(vp.width));
            rawCanvas.height = Math.max(1, Math.round(vp.height));
            const rctx = rawCanvas.getContext("2d", { alpha: false });
            rctx.fillStyle = "#FFFFFF";
            rctx.fillRect(0, 0, rawCanvas.width, rawCanvas.height);
            await pgObj.render({ canvasContext: rctx, viewport: vp }).promise;

            const straightened = renderRotatedWhiteCanvas(
              rawCanvas,
              rawCanvas.width,
              rawCanvas.height,
              item.rotation + item.deskewAngle,
              2200
            );
            const blob = await new Promise((resolve) => straightened.toBlob(resolve, "image/jpeg", 0.88));
            const jpgBytes = new Uint8Array(await blob.arrayBuffer());
            const img = await outPdf.embedJpg(jpgBytes);
            const isLandscape = img.width > img.height;
            const pgW = isLandscape ? 841.89 : 595.28;
            const pgH = isLandscape ? 595.28 : 841.89;
            const page = outPdf.addPage([pgW, pgH]);
            page.drawRectangle({ x: 0, y: 0, width: pgW, height: pgH, color: rgb(1, 1, 1) });
            const sc = Math.min(pgW / img.width, pgH / img.height);
            const w = img.width * sc;
            const h = img.height * sc;
            page.drawImage(img, { x: (pgW - w) / 2, y: (pgH - h) / 2, width: w, height: h });
          } else {
            // Standalone image page (with optional deskew + 90° rotation + white fill)
            const imgUrl = URL.createObjectURL(new Blob([item.file.bytes], { type: "image/jpeg" }));
            let finalJpgBytes = item.file.bytes;
            let applyPdfRot = item.rotation;
            try {
              if (hasDeskew || item.rotation) {
                const imgEl = await loadImageElement(imgUrl);
                const straightened = renderRotatedWhiteCanvas(
                  imgEl,
                  imgEl.naturalWidth,
                  imgEl.naturalHeight,
                  item.rotation + item.deskewAngle,
                  2200
                );
                const blob = await new Promise((resolve) => straightened.toBlob(resolve, "image/jpeg", 0.88));
                finalJpgBytes = new Uint8Array(await blob.arrayBuffer());
                applyPdfRot = 0;
              }
            } finally {
              URL.revokeObjectURL(imgUrl);
            }

            const page = outPdf.addPage([595.28, 841.89]); // A4
            page.drawRectangle({ x: 0, y: 0, width: 595.28, height: 841.89, color: rgb(1, 1, 1) });
            const img = await outPdf.embedJpg(finalJpgBytes);
            const leftMargin = 48;
            const otherMargin = 28;
            const maxW = 595.28 - leftMargin - otherMargin;
            const maxH = 841.89 - otherMargin * 2;
            const scale = Math.min(maxW / img.width, maxH / img.height);
            const w = img.width * scale;
            const h = img.height * scale;
            page.drawImage(img, {
              x: leftMargin + (maxW - w) / 2,
              y: otherMargin + (maxH - h) / 2,
              width: w,
              height: h,
            });
            if (applyPdfRot) page.setRotation(degrees(applyPdfRot));
          }
        }

        // Merge custom bookmarks
        const contentPageCount = outPdf.getPageCount();
        customBookmarks.forEach((cb) => {
          if (cb.title && cb.title.trim()) {
            const pgIdx = Math.max(0, Math.min(contentPageCount - 1, (Number(cb.pageNum) || 1) - 1));
            bookmarks.push({ title: cb.title.trim(), pageIndex: pgIdx });
          }
        });
        bookmarks.sort((a, b) => a.pageIndex - b.pageIndex);

        const fontBold = await outPdf.embedFont(StandardFonts.TimesRomanBold);
        const fontReg = await outPdf.embedFont(StandardFonts.TimesRoman);

        // Optional Auto-Generated Unbranded Court Index Page(s) — exact two-pass page math
        if ($("emOptIndex").checked && bookmarks.length > 0) {
          const ml = 50;
          const mr = 46;
          const colSr = ml;
          const colPart = ml + 42;
          const colPg = ml + 412;
          const colEnd = 595.28 - mr;
          const indexPages = [];

          const createIdxPage = (isFirst) => {
            const pg = outPdf.insertPage(indexPages.length, [595.28, 841.89]);
            indexPages.push(pg);
            const heading = isFirst ? "INDEX" : "INDEX (CONTD.)";
            const hw = fontBold.widthOfTextAtSize(heading, 14);
            pg.drawText(heading, { x: (595.28 - hw) / 2, y: 786, size: 14, font: fontBold, color: rgb(0, 0, 0) });
            pg.drawLine({ start: { x: (595.28 - hw) / 2, y: 783 }, end: { x: (595.28 + hw) / 2, y: 783 }, thickness: 1 });
            pg.drawLine({ start: { x: colSr, y: 766 }, end: { x: colEnd, y: 766 }, thickness: 1.1 });
            pg.drawLine({ start: { x: colSr, y: 763 }, end: { x: colEnd, y: 763 }, thickness: 0.5 });

            pg.drawRectangle({ x: colSr, y: 724, width: colEnd - colSr, height: 26, color: rgb(0.95, 0.95, 0.95), borderColor: rgb(0.1, 0.1, 0.1), borderWidth: 0.8 });
            pg.drawLine({ start: { x: colPart, y: 724 }, end: { x: colPart, y: 750 }, thickness: 0.6 });
            pg.drawLine({ start: { x: colPg, y: 724 }, end: { x: colPg, y: 750 }, thickness: 0.6 });
            pg.drawText("S.No.", { x: colSr + 7, y: 733, size: 11, font: fontBold });
            pg.drawText("PARTICULARS / DOCUMENT", { x: colPart + 8, y: 733, size: 11, font: fontBold });
            pg.drawText("PAGE NO.", { x: colPg + 8, y: 733, size: 11, font: fontBold });
            return { pg, y: 724 };
          };

          const drawIdxFooter = (pg) => {
            pg.drawLine({ start: { x: colSr, y: 82 }, end: { x: colEnd, y: 82 }, thickness: 0.5, color: rgb(0.6, 0.6, 0.6) });
            pg.drawText("Date: ___________________", { x: colSr, y: 60, size: 11, font: fontReg, color: rgb(0.1, 0.1, 0.1) });
            const sig = "Advocate for Petitioner / Applicant";
            const sw = fontReg.widthOfTextAtSize(sig, 11);
            pg.drawText(sig, { x: colEnd - sw, y: 60, size: 11, font: fontReg, color: rgb(0, 0, 0) });
          };

          const rawRows = bookmarks.map((b, k) => {
            const wrapped = wrapPdfText(b.title, fontReg, 11, colPg - colPart - 16).slice(0, 3);
            const rowH = Math.max(24, wrapped.length * 14 + 10);
            return { wrapped, rowH, pageIndex: b.pageIndex, idx: k + 1 };
          });
          let simPages = 1;
          let simY = 724;
          rawRows.forEach((rm) => {
            if (simY - rm.rowH < 98) {
              simPages++;
              simY = 724;
            }
            simY -= rm.rowH;
          });
          const finalTotalPages = contentPageCount + simPages;

          let stateIdx = createIdxPage(true);
          rawRows.forEach((rm, k) => {
            if (stateIdx.y - rm.rowH < 98) {
              drawIdxFooter(stateIdx.pg);
              stateIdx = createIdxPage(false);
            }
            const startPg = rm.pageIndex + 1 + simPages;
            const nextPg = rawRows[k + 1] ? rawRows[k + 1].pageIndex + simPages : finalTotalPages;
            const endPg = Math.max(startPg, nextPg);
            const yBot = stateIdx.y - rm.rowH;
            stateIdx.pg.drawRectangle({ x: colSr, y: yBot, width: colEnd - colSr, height: rm.rowH, borderColor: rgb(0.2, 0.2, 0.2), borderWidth: 0.5 });
            stateIdx.pg.drawLine({ start: { x: colPart, y: yBot }, end: { x: colPart, y: stateIdx.y }, thickness: 0.5 });
            stateIdx.pg.drawLine({ start: { x: colPg, y: yBot }, end: { x: colPg, y: stateIdx.y }, thickness: 0.5 });
            stateIdx.pg.drawText(`${rm.idx}.`, { x: colSr + 10, y: stateIdx.y - 16, size: 11, font: fontReg });
            rm.wrapped.forEach((line, li) => {
              stateIdx.pg.drawText(line, { x: colPart + 8, y: stateIdx.y - 16 - li * 14, size: 11, font: fontReg });
            });
            const rangeText = startPg === endPg ? `${startPg}` : `${startPg} - ${endPg}`;
            stateIdx.pg.drawText(rangeText, { x: colPg + 8, y: stateIdx.y - 16, size: 11, font: fontReg });
            stateIdx.y = yBot;
          });
          drawIdxFooter(stateIdx.pg);

          bookmarks.forEach((b) => { b.pageIndex += indexPages.length; });
          bookmarks.unshift({ title: "Index", pageIndex: 0 });
        }

        // Optional Court Page Numbering ("Page 1 of N") at visual top-right (rotation-aware)
        if ($("emOptPageNum").checked) {
          const allPages = outPdf.getPages();
          const total = allPages.length;
          allPages.forEach((pg, i) => {
            const box = pg.getMediaBox();
            const rot = (((pg.getRotation().angle || 0) % 360) + 360) % 360;
            const label = `Page ${i + 1} of ${total}`;
            const fs = 9.5;
            const tw = fontBold.widthOfTextAtSize(label, fs);
            if (rot === 90) {
              const tx = box.x + 24;
              const ty = box.y + box.height - tw - 26;
              pg.drawRectangle({ x: tx - 11, y: ty - 5, width: 14, height: tw + 10, color: rgb(1, 1, 1) });
              pg.drawText(label, { x: tx, y: ty, size: fs, font: fontBold, color: rgb(0.08, 0.08, 0.08), rotate: degrees(90) });
            } else if (rot === 180) {
              const tx = box.x + tw + 26;
              const ty = box.y + 24;
              pg.drawRectangle({ x: tx - tw - 5, y: ty - 11, width: tw + 10, height: 14, color: rgb(1, 1, 1) });
              pg.drawText(label, { x: tx, y: ty, size: fs, font: fontBold, color: rgb(0.08, 0.08, 0.08), rotate: degrees(180) });
            } else if (rot === 270) {
              const tx = box.x + box.width - 24;
              const ty = box.y + tw + 26;
              pg.drawRectangle({ x: tx - 3, y: ty - tw - 5, width: 14, height: tw + 10, color: rgb(1, 1, 1) });
              pg.drawText(label, { x: tx, y: ty, size: fs, font: fontBold, color: rgb(0.08, 0.08, 0.08), rotate: degrees(270) });
            } else {
              const tx = box.x + box.width - tw - 26;
              const ty = box.y + box.height - 24;
              pg.drawRectangle({ x: tx - 5, y: ty - 3, width: tw + 10, height: 14, color: rgb(1, 1, 1) });
              pg.drawText(label, { x: tx, y: ty, size: fs, font: fontBold, color: rgb(0.08, 0.08, 0.08) });
            }
          });
        }

        // Embed Clickable PDF Bookmarks (e-Filing 3.0 Outlines)
        if ($("emOptBookmarks").checked && bookmarks.length > 0) {
          addBookmarksToPdf(outPdf, bookmarks);
        }

        // Zero app watermarks / clean metadata
        outPdf.setTitle("");
        outPdf.setAuthor("");
        outPdf.setSubject("");
        outPdf.setCreator("");
        outPdf.setProducer("");

        const finalBytes = await outPdf.save();
        const blob = new Blob([finalBytes], { type: "application/pdf" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "court_ready_filing.pdf";
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 5000);

        setStatus(
          `Downloaded court_ready_filing.pdf (${formatSize(finalBytes.length)} · ${outPdf.getPageCount()} pages · ${bookmarks.length} bookmarks). Processed locally on your device.`,
          "ok"
        );
      } catch (err) {
        console.error(err);
        setStatus("Could not build PDF: " + (err.message || "Unexpected error"), "err");
      } finally {
        dl1.disabled = filesList.length === 0;
        if (dl2) dl2.disabled = filesList.length === 0;
      }
    }

    $("emDownloadBtn").addEventListener("click", exportFinalPdf);
    $("emDownloadBtn2").addEventListener("click", exportFinalPdf);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => waitForPdfLibs(40));
  } else {
    waitForPdfLibs(40);
  }
})();
