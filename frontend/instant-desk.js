/* eMunshi — Instant Browser-Side e-Filing PDF Engine
   100% Client-Side (pdf-lib + pdf.js): Zero Upload, Lazy Thumbnails (IntersectionObserver),
   File Management (Delete / Reorder / Duplicate Prevention), Smart Auto-Bookmarking,
   Full Bookmark Manager (Add / Edit / Remove), Visual Page Reorder/Rotate/Delete,
   Court Page Numbering (Page 1 of N), and Auto-Generated Unbranded Index Page. */

(function () {
  "use strict";
  if (typeof window === "undefined") return;

  const LEGAL_RULES = [
    { re: /\b(index|list of documents|table of contents)\b/i, label: "Index" },
    { re: /\b(memo of parties|memorandum of parties)\b/i, label: "Memo of Parties" },
    { re: /\b(list of dates|synopsis|chronology)\b/i, label: "Synopsis & List of Dates" },
    { re: /\b(detailed accident report|\bdar\b)\b/i, label: "Detailed Accident Report (DAR)" },
    { re: /\b(vakalatnama|power of attorney|memo of appearance)\b/i, label: "Vakalatnama" },
    { re: /\b(supporting affidavit|affidavit|verification)\b/i, label: "Affidavit" },
    { re: /\b(written statement|counter affidavit|reply to)\b/i, label: "Written Statement / Reply" },
    { re: /\b(rejoinder|replication)\b/i, label: "Rejoinder" },
    { re: /\b(anticipatory bail|regular bail|bail application)\b/i, label: "Bail Application" },
    { re: /\b(writ petition|plaint|suit for|petition under|criminal complaint|memorandum of appeal|revision petition)\b/i, label: "Main Petition / Plaint" },
    { re: /\b(first information report|\bf\.?i\.?r\.?\b)\b/i, label: "Copy of FIR" },
    { re: /\b(charge\s*sheet|final report|challan)\b/i, label: "Charge Sheet" },
    { re: /\b(medico legal|\bm\.?l\.?c\.?\b|post\s*mortem|medical record|discharge summary)\b/i, label: "Medical / MLC Record" },
    { re: /\b(order sheet|impugned order|final judgment|judgment|decree)\b/i, label: "Order / Judgment" },
    { re: /\b(legal notice|demand notice|notice u\/s|postal receipt)\b/i, label: "Legal Notice & Receipts" },
    { re: /\b(aadhaar|aadhar|pan card|driving licen[cs]e|insurance policy|rc book|registration certificate|id proof)\b/i, label: "ID / Supporting Document" },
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
      if (m) {
        return rule.label ? rule.label : normalizeAnnexure(m[1]);
      }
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
    const head = text.slice(0, 700);
    for (const rule of LEGAL_RULES) {
      const m = head.match(rule.re);
      if (m) {
        return rule.label ? rule.label : normalizeAnnexure(m[1]);
      }
    }
    return null;
  }

  // Standard WinAnsi fonts (TimesRoman / Helvetica) throw on non-Latin chars like ₹ or Devanagari.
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

  async function imageToJpegBytes(file) {
    const url = URL.createObjectURL(file);
    try {
      const img = await new Promise((resolve, reject) => {
        const el = new Image();
        el.onload = () => resolve(el);
        el.onerror = () => reject(new Error("Could not decode image file."));
        el.src = url;
      });
      const canvas = document.createElement("canvas");
      const maxDim = 2400; // Caps giant 12MP+ phone photos cleanly while staying razor-sharp for A4
      const scale = Math.min(1, maxDim / Math.max(img.naturalWidth || 1, img.naturalHeight || 1));
      canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
      canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = "#FFFFFF";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.88));
      if (!blob) throw new Error("Canvas image encoding failed.");
      return new Uint8Array(await blob.arrayBuffer());
    } finally {
      URL.revokeObjectURL(url);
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
      console.error("eMunshi Instant Engine: pdf-lib or pdf.js failed to load from CDN.");
      const target = document.getElementById("step1Section");
      if (target) {
        const notice = document.getElementById("globalNotice");
        if (notice) {
          notice.textContent = "Browser PDF engine libraries could not load. Please check your internet connection and refresh the page.";
          notice.className = "notice error";
          notice.classList.remove("hidden");
        }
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

    // Remove stepper step-2/3 disabled ambiguity cleanly: instant desk is self-contained inside Step 1 panel
    const stepper = document.getElementById("filingStepper");
    if (stepper) stepper.classList.add("instant-single-view");

    // Local state
    let filesList = []; // { id, name, size, lastModified, isPdf, bytes, thumbUrl, pageCount, pdfDoc, bookmarkTitle, pageBookmarks }
    let pagesList = []; // { uid, file, pageIndexInFile, rotation, thumbUrl, bookmark, renderState }
    let customBookmarks = []; // User-added manual bookmarks not tied to a single uploaded file preview yet: { title, pageNum }
    let pagesDirty = false;
    let dragFromIdx = null;
    let thumbObserver = null;
    let renderQueue = [];
    let activeRenders = 0;
    const MAX_CONCURRENT_RENDERS = 2;
    let editingPageUid = null;

    panel.innerHTML = `
      <div class="em-instant">
        <div class="em-header">
          <span class="em-badge-fast">⚡ Instant Local Engine · Zero Server Upload · 100% Free</span>
          <h1 class="page-title">Prepare Court-Ready e-Filing PDF</h1>
          <p class="page-desc">
            Merge 18–50 MB PDFs and scans directly in your browser in seconds. Files never leave your device — no timeouts, no upload crashes.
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

        <!-- File List Empty State / Loaded List -->
        <div id="emFileEmpty" class="empty-state">
          <div class="empty-title">No files added yet</div>
          <div class="empty-sub">Upload your Index, Petition, Affidavit, FIR, DAR, Vakalatnama, or Annexures to begin.</div>
        </div>

        <div id="emFileListWrap" class="em-section hidden">
          <div class="em-section-head">
            <strong id="emFileCount">0 files selected</strong>
            <div class="em-head-actions">
              <button id="emDeepScanBtn" class="btn btn-secondary btn-sm" type="button">Smart Scan Inside PDFs</button>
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
              <p class="field-hint">Auto-detected from filenames &amp; PDF headings. Add, edit, or delete any bookmark before downloading.</p>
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
              <p class="field-hint">Drag cards or use ◀ ▶ to reorder · ↻ rotate · 🔖 bookmark · × delete page. Thumbnails load lazily as you scroll.</p>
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

      <!-- Inline Bookmark Edit Modal (replaces native prompt) -->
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
          else if (p === 0) bm = f.bookmarkTitle || "";
          rebuilt.push({
            uid: "pg_" + Math.random().toString(36).slice(2, 10),
            file: f,
            pageIndexInFile: p,
            rotation: 0,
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
        const row = document.createElement("div");
        row.className = "em-file-row";
        row.innerHTML = `
          <div class="em-file-info">
            <div class="em-file-name">${idx + 1}. ${escHtml(f.name)}</div>
            <div class="em-file-meta">${formatSize(f.size)} · ${f.pageCount} page(s) · ${f.isPdf ? "PDF (1:1 lossless)" : "Image → A4"}</div>
          </div>
          <input class="text-input text-sm em-bm-input" type="text" value="${escHtml(f.bookmarkTitle)}" title="Bookmark Title" placeholder="Bookmark title..." />
          <div class="em-row-btns">
            <button class="btn btn-secondary btn-xs" type="button" data-act="up" ${idx === 0 ? "disabled" : ""} title="Move Up" aria-label="Move file up">↑</button>
            <button class="btn btn-secondary btn-xs" type="button" data-act="down" ${idx === filesList.length - 1 ? "disabled" : ""} title="Move Down" aria-label="Move file down">↓</button>
            <button class="btn-del" type="button" data-act="del" title="Delete file" aria-label="Delete file">×</button>
          </div>
        `;

        row.querySelector(".em-bm-input").addEventListener("input", (e) => {
          f.bookmarkTitle = e.target.value;
          if (!pagesDirty && pagesList.length) {
            const firstPg = pagesList.find((p) => p.file.id === f.id && p.pageIndexInFile === 0);
            if (firstPg && (!f.pageBookmarks || !f.pageBookmarks[0])) {
              firstPg.bookmark = f.bookmarkTitle;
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
        bmListEl.innerHTML = `<div class="em-bm-empty">No bookmarks yet. Click “+ Add Bookmark” or edit a file's title above.</div>`;
        return;
      }

      bms.forEach((bm) => {
        const row = document.createElement("div");
        row.className = "em-bm-row";
        row.innerHTML = `
          <span class="em-bm-icon" aria-hidden="true">🔖</span>
          <input class="text-input text-sm em-bm-edit-title" type="text" value="${escHtml(bm.title)}" aria-label="Bookmark title" />
          <input class="text-input text-sm em-num-input em-bm-edit-page" type="number" min="1" max="${maxPg}" value="${bm.pageIndex + 1}" ${bm.source === "custom" ? "" : "readonly title=\"Reorder page to move this bookmark\""} aria-label="Bookmark page number" />
          <button class="btn-del btn-del-sm" type="button" title="Remove bookmark" aria-label="Remove bookmark">×</button>
        `;

        row.querySelector(".em-bm-edit-title").addEventListener("input", (e) => {
          const val = e.target.value;
          if (bm.source === "page") {
            const p = pagesList.find((x) => x.uid === bm.uid);
            if (p) p.bookmark = val;
          } else if (bm.source === "file") {
            const f = filesList.find((x) => x.id === bm.fileId);
            if (f) {
              if (bm.filePage === 0) f.bookmarkTitle = val;
              if (f.pageBookmarks && f.pageBookmarks[bm.filePage] !== undefined) {
                f.pageBookmarks[bm.filePage] = val;
              }
            }
          } else if (bm.source === "custom" && customBookmarks[bm.customIdx]) {
            customBookmarks[bm.customIdx].title = val;
          }
          updateThumbBookmarkTag(bm.uid, val);
        });

        const pgInput = row.querySelector(".em-bm-edit-page");
        if (bm.source === "custom") {
          pgInput.addEventListener("change", (e) => {
            const clamped = Math.max(1, Math.min(maxPg, parseInt(e.target.value, 10) || 1));
            customBookmarks[bm.customIdx].pageNum = clamped;
            renderBookmarksManager();
          });
        }

        row.querySelector(".btn-del").addEventListener("click", () => {
          if (bm.source === "page") {
            const p = pagesList.find((x) => x.uid === bm.uid);
            if (p) {
              p.bookmark = "";
              if (p.pageIndexInFile === 0) p.file.bookmarkTitle = "";
              if (p.file.pageBookmarks && p.file.pageBookmarks[p.pageIndexInFile]) {
                delete p.file.pageBookmarks[p.pageIndexInFile];
              }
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
        item.thumbUrl = canvas.toDataURL("image/jpeg", 0.72);
        item.renderState = "done";

        const imgEl = panel.querySelector(`img[data-uid="${item.uid}"]`);
        if (imgEl) {
          imgEl.src = item.thumbUrl;
          imgEl.classList.add("loaded");
          const skel = imgEl.parentElement && imgEl.parentElement.querySelector(".em-thumb-skel");
          if (skel) skel.remove();
        }
      } catch (_) {
        item.renderState = "error";
      }
    }

    function setupThumbnailObserver() {
      disconnectObserver();
      if (!("IntersectionObserver" in window)) {
        // Legacy fallback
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

        const bmHtml = p.bookmark && p.bookmark.trim()
          ? `<div class="em-bm-tag" title="${escHtml(p.bookmark)}">🔖 ${escHtml(p.bookmark)}</div>`
          : `<div class="em-page-sub" title="${escHtml(p.file.name)} (p.${p.pageIndexInFile + 1})">${escHtml(p.file.name)} (p.${p.pageIndexInFile + 1})</div>`;

        card.innerHTML = `
          <div class="em-page-bar">
            <span>Page ${idx + 1}</span>
            <button class="btn-del btn-del-xs" type="button" data-act="del" title="Delete page" aria-label="Delete page ${idx + 1}">×</button>
          </div>
          <div class="em-thumb-wrap" data-uid="${p.uid}">
            ${p.thumbUrl ? "" : `<div class="em-thumb-skel skeleton"></div>`}
            <img data-uid="${p.uid}" src="${p.thumbUrl || ""}" class="${p.thumbUrl ? "loaded" : ""}" style="transform:rotate(${p.rotation}deg);" alt="Page ${idx + 1}" />
          </div>
          <div class="em-bm-slot" data-uid="${p.uid}" role="button" tabindex="0" title="Click to edit bookmark">${bmHtml}</div>
          <div class="em-page-actions">
            <button class="em-mini-btn" type="button" data-act="left" ${idx === 0 ? "disabled" : ""} title="Move left" aria-label="Move page left">◀</button>
            <button class="em-mini-btn" type="button" data-act="rot" title="Rotate 90°" aria-label="Rotate page 90 degrees">↻</button>
            <button class="em-mini-btn" type="button" data-act="bm" title="Add or edit bookmark" aria-label="Set bookmark">🔖</button>
            <button class="em-mini-btn" type="button" data-act="right" ${idx === pagesList.length - 1 ? "disabled" : ""} title="Move right" aria-label="Move page right">▶</button>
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
          const img = card.querySelector(`img[data-uid="${p.uid}"]`);
          if (img) img.style.transform = `rotate(${p.rotation}deg)`;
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
      if (!$("emBmAddRow").classList.contains("hidden")) {
        $("emNewBmTitle").focus();
      }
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
      setStatus(`Reading ${incoming.length} file(s) locally & detecting legal headings…`, "info");

      let added = 0;
      let skippedDup = 0;
      let errors = [];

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

            filesList.push({
              id: "f_" + Math.random().toString(36).slice(2, 10),
              name: f.name,
              size: f.size,
              lastModified: f.lastModified,
              isPdf: true,
              bytes: rawBytes,
              thumbUrl: null,
              pageCount: pdfDoc.numPages,
              pdfDoc,
              bookmarkTitle: guessTitle(f.name, firstPageText),
              pageBookmarks: {},
            });
            added++;
          } else {
            const jpgBytes = await imageToJpegBytes(f);
            const thumbUrl = URL.createObjectURL(f);
            filesList.push({
              id: "f_" + Math.random().toString(36).slice(2, 10),
              name: f.name,
              size: f.size,
              lastModified: f.lastModified,
              isPdf: false,
              bytes: jpgBytes,
              thumbUrl,
              pageCount: 1,
              pdfDoc: null,
              bookmarkTitle: guessTitle(f.name, ""),
              pageBookmarks: {},
            });
            added++;
          }
        } catch (err) {
          console.error("Failed reading file:", f.name, err);
          errors.push(`${f.name} (${err.message || "could not read"})`);
        }
      }

      if (added > 0) pagesDirty = true;
      renderFileList();
      if (added > 0 && !$("emPreviewWrap").classList.contains("hidden")) {
        syncPagesFromFiles();
        renderPageGrid();
      }

      const notes = [];
      if (added > 0) notes.push(`Added ${added} file(s).`);
      if (skippedDup > 0) notes.push(`Skipped ${skippedDup} duplicate(s).`);
      if (errors.length) {
        setStatus(`${notes.join(" ")} Failed: ${errors.join("; ")}`, "err");
      } else if (added > 0 || skippedDup > 0) {
        setStatus(`${notes.join(" ")} Click Preview to reorder lazily, or Download immediately.`, "ok");
      }
    }

    // Smart deep-scan inside multi-page PDFs to detect internal section headings
    $("emDeepScanBtn").addEventListener("click", async () => {
      if (!filesList.length) return;
      const btn = $("emDeepScanBtn");
      btn.disabled = true;
      setStatus("Scanning inside PDFs for headings (Index, Memo of Parties, DAR, FIR, Plaint, Affidavit, Annexures)…", "info");
      let found = 0;

      for (const f of filesList) {
        if (!f.isPdf || !f.pdfDoc) continue;
        f.pageBookmarks = {};
        let lastLabel = "";
        const maxScan = Math.min(f.pageCount, 200);
        for (let p = 1; p <= maxScan; p++) {
          try {
            const page = await f.pdfDoc.getPage(p);
            const tc = await page.getTextContent();
            const txt = tc.items.map((i) => i.str).join(" ");
            const heading = detectHeadingFromText(txt);
            if (heading && heading !== lastLabel) {
              f.pageBookmarks[p - 1] = heading;
              lastLabel = heading;
              found++;
            }
          } catch (_) {}
        }
      }

      pagesDirty = true;
      if (!$("emPreviewWrap").classList.contains("hidden")) {
        syncPagesFromFiles();
        renderPageGrid();
      } else {
        renderBookmarksManager();
      }
      btn.disabled = false;
      setStatus(`Smart Scan complete: ${found} section bookmark(s) detected across your PDFs.`, "ok");
    });

    // Preview button
    $("emPreviewBtn").addEventListener("click", () => {
      if (!filesList.length) return;
      if (!pagesList.length || pagesDirty) {
        syncPagesFromFiles();
      }
      $("emPreviewWrap").classList.remove("hidden");
      renderPageGrid();
      setStatus(`Preview ready (${pagesList.length} pages). Thumbnails load lazily as you scroll.`, "ok");
      $("emPreviewWrap").scrollIntoView({ behavior: "smooth", block: "start" });
    });

    // ---------- Export Final Court-Ready PDF ----------
    async function exportFinalPdf() {
      if (!filesList.length) return;
      const dl1 = $("emDownloadBtn");
      const dl2 = $("emDownloadBtn2");
      dl1.disabled = true;
      if (dl2) dl2.disabled = true;
      setStatus("Assembling court-ready PDF locally in your browser…", "info");

      try {
        const { PDFDocument, StandardFonts, rgb, degrees } = window.PDFLib;
        if (!pagesList.length || pagesDirty) {
          syncPagesFromFiles();
        }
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

          if (item.file.isPdf) {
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
          } else {
            const page = outPdf.addPage([595.28, 841.89]); // A4
            const img = await outPdf.embedJpg(item.file.bytes);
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
            if (item.rotation) {
              page.setRotation(degrees(item.rotation));
            }
          }
        }

        // Merge any user-added custom bookmarks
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

        // Optional Auto-Generated Unbranded Court Index Page(s)
        let indexPagesInserted = 0;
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

          // Two-pass layout for 100% exact page count even with wrapped multi-line bookmark titles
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
            const nextPg = rawRows[k + 1]
              ? rawRows[k + 1].pageIndex + simPages
              : finalTotalPages;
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

          indexPagesInserted = indexPages.length;
          bookmarks.forEach((b) => { b.pageIndex += indexPagesInserted; });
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

        // Embed Clickable PDF Bookmarks
        if ($("emOptBookmarks").checked && bookmarks.length > 0) {
          addBookmarksToPdf(outPdf, bookmarks);
        }

        // Strictly unbranded metadata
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
          `Downloaded court_ready_filing.pdf (${formatSize(finalBytes.length)} · ${outPdf.getPageCount()} pages · ${bookmarks.length} bookmarks). Processed 100% locally on your device.`,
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
