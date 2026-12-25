/* eMunshi — Frontend Application Logic (Vanilla JS)
   Bilingual English / हिंदी UI, Drag-and-Drop Reordering,
   Permanent Redaction Canvas Tool, AI Defect Audit, Bookmarks,
   Typed Copy (.docx) Export, and Instant Zero-Retention Confirmation. */

(function () {
  "use strict";

  // Production Deployment API Base (Render backend + Firebase Hosting frontend)
  const API_BASE =
    window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1"
      ? ""
      : "https://emunshi-api.onrender.com";

  const DIARY_STORAGE_KEY = "emunshi_internship_diary_v1";

  const I18N = {
    en: {
      brandSub: "Indian Court e-Filing & Document Desk",
      tabFiling: "e-Filing Desk",
      tabJudgments: "⚖️ Judgment Finder",
      tabIntern: "🎓 Intern & Student Desk",
      internHeading: "Intern & Student Desk",
      internDesc: "Six practical, zero-watermark tools built for Indian law students and court interns. Uploaded files are permanently deleted immediately after processing.",
      jdgHeading: "Judgment Finder & Case Law Compilation",
      jdgDesc: "Search verified Indian Supreme Court & High Court judgments by case facts or exact citation using Gemini Search Grounding and our curated landmark library.",
      jdgModeFacts: "By Case Facts",
      jdgModeName: "By Judgment Name / Citation",
      jdgSearchBtn: "Search Case Law",
      jdgTryLabel: "Try:",
      jdgDisclaimer: "Verify full judgment text from the official court record before citing in court.",
      privacyBanner: "🔒 Zero-Retention Privacy: Files are permanently deleted from the server the instant your download completes.",
      step1Title: "Upload & Configure",
      step2Title: "Review & Edit",
      step3Title: "Download & Verify",
      uploadHeading: "Prepare Court-Ready e-Filing PDF",
      uploadDesc: "Upload raw mobile camera photos or scanned PDFs. eMunshi straightens, removes shadows, sequences pages, audits registry defects, and formats them strictly to Indian court standards.",
      dropTitle: "Tap to capture / upload scans or drag files here",
      dropHint: "Supports JPG, PNG, WEBP & PDF · Multiple files allowed",
      selectFiles: "Select Files",
      clearFiles: "Clear",
      courtPresetLabel: "Court Preset (1-Click)",
      scanModeLabel: "Scan Output Mode",
      modeBW: "Court Standard B&W",
      modeColor: "Enhanced Color",
      scanModeHint: "Use Enhanced Color to preserve blue ink signatures & court stamps.",
      optAutoRotateTitle: "Auto-Rotate & Deskew",
      optAutoRotateSub: "Fix sideways/upside-down & tilted camera scans",
      optRemoveBlanksTitle: "Blank Page Auto-Removal",
      optRemoveBlanksSub: "Automatically skip empty back-side scans",
      optAutoSequenceTitle: "AI Index Reader & Sequencer",
      optAutoSequenceSub: "Detect Index page & reorder jumbled pages",
      optOcrTitle: "Searchable OCR (Hindi + English)",
      optOcrSub: "Optional eng+hin text layer (skips safely if unavailable)",
      processBtn: "Process & Preview (Free)",
      pricingBar: "Free Launch Beta — Zero Storage, Unlimited Trial",
      statPages: "Cleaned Pages",
      statBlanks: "Blanks Removed",
      statRotated: "Auto-Rotated",
      pagesHeading: "Cleaned Pages (Drag to Reorder)",
      pagesSub: "Click “Redact” to permanently black out Aadhaar, phone numbers, or names. Add Annexure tags as needed.",
      exportDocxBtn: "Export Typed Copy (.docx)",
      auditHeading: "Pre-Filing Registry Defect Audit",
      formattingHeading: "Pagination & Index",
      stampPageNums: "Stamp Court Page Numbers",
      pagePosLabel: "Number Position",
      posTopRight: "Top-Right (Standard)",
      posBottomCenter: "Bottom-Center",
      skipIndexLabel: "Skip Index page (start Page 1 after it)",
      reverseIndexLabel: "Auto-Generate Court Index Page (Reverse Mode)",
      caseTitleLabel: "Case Title / Court Heading",
      bookmarksHeading: "PDF Bookmarks (TOC)",
      addBookmark: "+ Add",
      generateBtn: "Generate Final Court PDF",
      startOverBtn: "Start Over & Wipe Session",
      deletedBadge: "Zero-Retention Confirmed: Temporary server files permanently deleted.",
      doneHeading: "Your Court-Ready Filing is Ready",
      whatsappBtn: "Share 1-Time Link on WhatsApp",
      newFilingBtn: "Prepare Another Filing",
      redactTitle: "Permanent Redaction Tool",
      redactHint: "Drag on the page to draw solid black boxes. Flattened permanently into the PDF image.",
      undoBox: "Undo Last",
      clearBoxes: "Clear All",
      saveRedact: "Apply Redactions",
      footerNote: "Built for Advocates & Court Clerks · Strict Zero-Retention Architecture",
    },
    hi: {
      brandSub: "भारतीय न्यायालय ई-फाइलिंग एवं दस्तावेज़ डेस्क",
      tabFiling: "ई-फाइलिंग डेस्क",
      tabJudgments: "⚖️ निर्णय खोजक",
      tabIntern: "🎓 इंटर्न व छात्र डेस्क",
      internHeading: "इंटर्न एवं कानून छात्र डेस्क",
      internDesc: "भारतीय विधि छात्रों और कोर्ट इंटर्न के लिए 6 व्यावहारिक, वॉटरमार्क-मुक्त उपकरण। अपलोड फाइलें तुरंत स्थायी रूप से हटाई जाती हैं।",
      jdgHeading: "निर्णय खोजक एवं केस लॉ संकलन",
      jdgDesc: "केस के तथ्यों या सीधे नाम/साइटेशन से सत्यापित भारतीय निर्णय खोजें। सारांश केवल प्राप्त अंशों पर आधारित हैं।",
      jdgModeFacts: "केस के तथ्यों से",
      jdgModeName: "निर्णय के नाम / साइटेशन से",
      jdgSearchBtn: "निर्णय खोजें",
      jdgTryLabel: "उदाहरण:",
      jdgDisclaimer: "न्यायालय में उद्धृत करने से पहले आधिकारिक स्रोत लिंक से पूर्ण निर्णय पाठ अवश्य सत्यापित करें।",
      privacyBanner: "🔒 ज़ीरो-रिटेंशन गोपनीयता: डाउनलोड पूरा होते ही आपकी फाइलें सर्वर से स्थायी रूप से मिटा दी जाती हैं।",
      step1Title: "अपलोड व सेटिंग",
      step2Title: "समीक्षा व संपादन",
      step3Title: "डाउनलोड व पुष्टि",
      uploadHeading: "कोर्ट-रेडी ई-फाइलिंग PDF तैयार करें",
      uploadDesc: "मोबाइल कैमरे की फोटो या स्कैन PDF अपलोड करें। eMunshi पन्नों को सीधा करता है, छाया हटाता है, क्रम ठीक करता है, डिफेक्ट ऑडिट करता है और भारतीय न्यायालय मानकों के अनुरूप तैयार करता है।",
      dropTitle: "स्कैन अपलोड करने के लिए टैप करें या फाइलें यहाँ खींचें",
      dropHint: "JPG, PNG, WEBP और PDF समर्थित · एक से अधिक फाइलें जोड़ें",
      selectFiles: "फाइलें चुनें",
      clearFiles: "हटाएँ",
      courtPresetLabel: "न्यायालय प्रीसेट (1-क्लिक)",
      scanModeLabel: "स्कैन आउटपुट मोड",
      modeBW: "कोर्ट मानक B&W",
      modeColor: "एन्हांस्ड कलर",
      scanModeHint: "नीली स्याही के हस्ताक्षर और स्टाम्प सुरक्षित रखने के लिए कलर चुनें।",
      optAutoRotateTitle: "ऑटो-रोटेट और डेस्क्यू",
      optAutoRotateSub: "तिरछे या उल्टे स्कैन अपने-आप सीधे करें",
      optRemoveBlanksTitle: "खाली पन्ने ऑटो-रिमूवल",
      optRemoveBlanksSub: "पीछे के खाली पन्नों को अपने-आप हटाएँ",
      optAutoSequenceTitle: "AI इंडेक्स रीडर व सीक्वेंसर",
      optAutoSequenceSub: "इंडेक्स पहचानें और बिखरे पन्ने क्रम में लगाएँ",
      optOcrTitle: "खोजने योग्य OCR (हिंदी + अंग्रेज़ी)",
      optOcrSub: "वैकल्पिक eng+hin टेक्स्ट लेयर",
      processBtn: "प्रोसेस और प्रीव्यू करें (निःशुल्क)",
      pricingBar: "निःशुल्क लॉन्च बीटा — ज़ीरो स्टोरेज, असीमित ट्रायल",
      statPages: "तैयार पन्ने",
      statBlanks: "हटाए खाली पन्ने",
      statRotated: "ऑटो-रोटेट",
      pagesHeading: "तैयार पन्ने (क्रम बदलने के लिए खींचें)",
      pagesSub: "आधार/फ़ोन नंबर/नाम स्थायी रूप से छिपाने के लिए “Redact” दबाएँ। आवश्यकतानुसार Annexure टैग जोड़ें।",
      exportDocxBtn: "टाइप्ड कॉपी डाउनलोड (.docx)",
      auditHeading: "प्री-फाइलिंग रजिस्ट्री डिफेक्ट ऑडिट",
      formattingHeading: "पेजिनेशन व इंडेक्स",
      stampPageNums: "पेज नंबर लगाएँ",
      pagePosLabel: "नंबर का स्थान",
      posTopRight: "ऊपर-दाएँ (मानक)",
      posBottomCenter: "नीचे-मध्य",
      skipIndexLabel: "इंडेक्स पेज छोड़ें (बाद से पेज 1 शुरू करें)",
      reverseIndexLabel: "ऑटो-जेनरेट कोर्ट इंडेक्स पेज (रिवर्स मोड)",
      caseTitleLabel: "केस शीर्षक / न्यायालय नाम",
      bookmarksHeading: "PDF बुकमार्क (TOC)",
      addBookmark: "+ जोड़ें",
      generateBtn: "अंतिम कोर्ट PDF बनाएँ",
      startOverBtn: "नया शुरू करें व सत्र मिटाएँ",
      deletedBadge: "ज़ीरो-रिटेंशन सत्यापित: अस्थायी सर्वर फाइलें स्थायी रूप से हटा दी गईं।",
      doneHeading: "आपकी कोर्ट-रेडी फाइलिंग तैयार है",
      whatsappBtn: "WhatsApp पर 1-टाइम लिंक साझा करें",
      newFilingBtn: "नई फाइलिंग तैयार करें",
      redactTitle: "स्थायी रिडक्शन टूल",
      redactHint: "काले बॉक्स बनाने के लिए पन्ने पर खींचें। ये PDF इमेज में स्थायी रूप से लॉक हो जाएँगे।",
      undoBox: "पिछला हटाएँ",
      clearBoxes: "सभी हटाएँ",
      saveRedact: "रिडक्शन लागू करें",
      footerNote: "अधिवक्ताओं व कोर्ट क्लर्कों के लिए · सख्त ज़ीरो-रिटेंशन सुरक्षा",
    },
  };

  const state = {
    lang: "en",
    files: [],
    presets: {},
    colorMode: "bw",
    jobId: null,
    pages: [],
    bookmarks: [],
    autoIndexRows: [],
    indexPageId: null,
    annexureStamps: {},
    redactions: {}, // { page_id: [{x,y,w,h}] }
    enableOcr: false,
    dragSrcIndex: null,
    activeRedactPageId: null,
    tempRedactBoxes: [],
    redactImg: null,
    jdgMode: "facts",
    jdgResults: [],
    lastBrief: null,
    lastDates: [],
    diaryEntries: [],
    lawLoadedOnce: false,
    lastLawQuery: null,
  };

  const API_TIMEOUT_MS = 30000;

  const $ = (id) => document.getElementById(id);

  function debounce(fn, waitMs = 300) {
    let timer = null;
    const debounced = (...args) => {
      if (timer) clearTimeout(timer);
      timer = setTimeout(() => {
        timer = null;
        fn(...args);
      }, waitMs);
    };
    debounced.cancel = () => {
      if (timer) {
        clearTimeout(timer);
        timer = null;
      }
    };
    return debounced;
  }

  async function apiFetch(url, options = {}, timeoutMs = API_TIMEOUT_MS) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const res = await fetch(url, { ...options, signal: controller.signal });
      if (res.status === 429) {
        const retryAfter = res.headers.get("Retry-After") || "60";
        let detail = `Too many requests. Please wait ${retryAfter} seconds and retry.`;
        try {
          const j = await res.json();
          if (j && j.detail) detail = j.detail;
        } catch (_) {}
        const err = new Error(detail);
        err.isRateLimit = true;
        err.status = 429;
        throw err;
      }
      return res;
    } catch (err) {
      if (err && err.name === "AbortError") {
        const tErr = new Error(
          "The server took too long to respond (Render free tier may be waking up). Please click Retry."
        );
        tErr.isTimeout = true;
        throw tErr;
      }
      if (err && err.isRateLimit) throw err;
      if (err instanceof TypeError) {
        const nErr = new Error(
          "Unable to reach the server right now (it may be waking up or offline). Please click Retry."
        );
        nErr.isNetwork = true;
        throw nErr;
      }
      throw err;
    } finally {
      clearTimeout(timer);
    }
  }

  function showNotice(msg, type = "info", onRetry = null) {
    const el = $("globalNotice");
    if (!el) return;
    if (!msg) {
      el.classList.add("hidden");
      el.innerHTML = "";
      return;
    }
    el.className = `notice ${type}`;
    el.innerHTML = "";
    const row = document.createElement("div");
    row.className = "notice-row";
    const span = document.createElement("span");
    span.textContent = msg;
    row.appendChild(span);
    if (typeof onRetry === "function") {
      const rBtn = document.createElement("button");
      rBtn.type = "button";
      rBtn.className = "btn btn-secondary btn-xs retry-btn";
      rBtn.textContent = "Retry";
      rBtn.addEventListener("click", () => {
        showNotice("");
        onRetry();
      });
      row.appendChild(rBtn);
    }
    el.appendChild(row);
    el.classList.remove("hidden");
  }

  function renderJudgmentSkeletons(count = 3) {
    const el = $("jdgResultsList");
    if (!el) return;
    el.innerHTML = Array.from({ length: count })
      .map(
        () => `
        <div class="skeleton-card" aria-hidden="true">
          <div class="skeleton skel-line lg w-60"></div>
          <div class="skeleton skel-line w-40"></div>
          <div class="skeleton skel-line"></div>
          <div class="skeleton skel-line w-85"></div>
        </div>`
      )
      .join("");
  }

  function renderTableSkeletons(tbody, cols, rows = 4) {
    if (!tbody) return;
    tbody.innerHTML = Array.from({ length: rows })
      .map(
        () =>
          `<tr>${Array.from({ length: cols })
            .map(() => `<td><div class="skeleton skel-line"></div></td>`)
            .join("")}</tr>`
      )
      .join("");
  }

  function showInlineNoticeWithRetry(el, msg, onRetry) {
    if (!el) return;
    el.innerHTML = "";
    const row = document.createElement("div");
    row.className = "notice-row";
    const span = document.createElement("span");
    span.textContent = msg;
    row.appendChild(span);
    if (typeof onRetry === "function") {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn-secondary btn-xs retry-btn";
      btn.textContent = "Retry";
      btn.addEventListener("click", onRetry);
      row.appendChild(btn);
    }
    el.appendChild(row);
    el.classList.remove("hidden");
  }

  function applyLanguage(lang) {
    state.lang = lang;
    document.querySelectorAll(".lang-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.lang === lang);
    });
    const dict = I18N[lang] || I18N.en;
    document.querySelectorAll("[data-i18n]").forEach((node) => {
      const key = node.dataset.i18n;
      if (dict[key]) node.innerHTML = dict[key];
    });
    updatePresetNote();
  }

  function setActiveStep(step) {
    $("step1Section").classList.toggle("hidden", step !== 1);
    $("step2Section").classList.toggle("hidden", step !== 2);
    $("step3Section").classList.toggle("hidden", step !== 3);

    $("navStep1").className = "step-item" + (step === 1 ? " active" : step > 1 ? " done" : "");
    $("navStep2").className = "step-item" + (step === 2 ? " active" : step > 2 ? " done" : "");
    $("navStep3").className = "step-item" + (step === 3 ? " active" : "");
    $("navStep2").disabled = !state.jobId || step === 3;
    $("navStep3").disabled = step !== 3;
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function updatePresetNote() {
    const sel = $("presetSelect");
    const note = $("presetNote");
    const pos = $("paginationPosSelect");
    if (!sel) return;
    const p = state.presets[sel.value];
    if (!p) return;
    if (note) note.textContent = state.lang === "hi" ? p.note_hi : p.note_en;
    if (pos) pos.value = p.pagination_pos || "top-right";
  }

  async function loadHealthAndPresets() {
    const dot = $("aiStatusDot");
    const txt = $("aiStatusText");
    try {
      const res = await apiFetch(`${API_BASE}/api/health`, {}, 15000);
      if (!res.ok) return;
      const data = await res.json();
      const select = $("presetSelect");
      (data.presets || []).forEach((p) => {
        state.presets[p.id] = p;
      });
      if (select) {
        select.innerHTML = "";
        (data.presets || []).forEach((p) => {
          const opt = document.createElement("option");
          opt.value = p.id;
          opt.textContent = p.label_en;
          select.appendChild(opt);
        });
        updatePresetNote();
      }

      if (dot && txt) {
        dot.classList.remove("ok", "fallback");
        if (data.ai && data.ai.configured) {
          dot.classList.add("ok");
          txt.textContent = "Gemini 2.5 Active";
        } else {
          dot.classList.add("fallback");
          txt.textContent = "Local Desk Ready";
        }
      }
    } catch (_) {
      if (dot && txt) {
        dot.classList.remove("ok");
        dot.classList.add("fallback");
        txt.textContent = "Local Mode Ready";
      }
    }
  }

  function renderSelectedFiles() {
    const wrap = $("selectedFilesWrap");
    const list = $("selectedFilesList");
    const btnClear = $("btnClearFiles");
    const btnProcess = $("btnProcess");

    if (!state.files.length) {
      wrap.classList.add("hidden");
      btnClear.hidden = true;
      btnProcess.disabled = true;
      return;
    }

    wrap.classList.remove("hidden");
    btnClear.hidden = false;
    btnProcess.disabled = false;
    $("selectedFilesCount").textContent = `${state.files.length} file(s) selected`;
    list.innerHTML = "";
    state.files.forEach((file) => {
      const li = document.createElement("li");
      const sizeKb = Math.max(1, Math.round(file.size / 1024));
      const sizeStr = sizeKb > 1024 ? `${(sizeKb / 1024).toFixed(1)} MB` : `${sizeKb} KB`;
      li.innerHTML = `<span>${escapeHtml(file.name)}</span><span>${sizeStr}</span>`;
      list.appendChild(li);
    });
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function addFiles(fileList) {
    const allowed = [".jpg", ".jpeg", ".png", ".webp", ".pdf"];
    Array.from(fileList || []).forEach((f) => {
      const lower = f.name.toLowerCase();
      if (allowed.some((ext) => lower.endsWith(ext))) {
        state.files.push(f);
      }
    });
    renderSelectedFiles();
    showNotice("");
  }

  // ---------- Step 1: Process & Preview ----------
  async function runProcess() {
    if (!state.files.length) return;
    showNotice("");
    const btn = $("btnProcess");
    const spin = $("processSpinner");
    btn.disabled = true;
    spin.classList.remove("hidden");

    const form = new FormData();
    state.files.forEach((f) => form.append("files", f));
    form.append("preset_id", $("presetSelect").value);
    form.append("color_mode", state.colorMode);
    form.append("auto_rotate", $("optAutoRotate").checked ? "true" : "false");
    form.append("remove_blanks", $("optRemoveBlanks").checked ? "true" : "false");
    form.append("auto_sequence", $("optAutoSequence").checked ? "true" : "false");
    state.enableOcr = $("optEnableOcr").checked;
    form.append("enable_ocr", state.enableOcr ? "true" : "false");

    try {
      const res = await apiFetch(`${API_BASE}/api/process`, { method: "POST", body: form });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "Failed to process files.");
      }

      state.jobId = data.job_id;
      state.pages = data.pages || [];
      state.bookmarks = (data.ai && data.ai.bookmarks) ? data.ai.bookmarks : [];
      state.autoIndexRows = (data.ai && data.ai.auto_index_rows) ? data.ai.auto_index_rows : [];
      state.indexPageId = (data.ai && data.ai.index_page_id) || null;
      state.annexureStamps = {};
      state.redactions = {};

      // Populate stats
      $("statPages").textContent = String(data.stats.total_pages);
      $("statBlanks").textContent = String(data.stats.removed_blanks);
      $("statRotated").textContent = String(data.stats.rotated_pages);
      $("statPreset").textContent = `${data.preset.dpi} DPI`;
      $("statLimit").textContent = `${data.preset.max_mb} MB Max`;

      // OCR notice
      const ocrBar = $("ocrNoticeBar");
      if (data.ocr_notice && state.enableOcr) {
        ocrBar.textContent = data.ocr_notice;
        ocrBar.classList.remove("hidden");
      } else {
        ocrBar.classList.add("hidden");
      }

      // AI Audit Summary
      const badge = $("aiBadge");
      if (data.ai && data.ai.ai_used) {
        badge.textContent = "Gemini 2.5";
        badge.classList.add("ai");
      } else {
        badge.textContent = "Local";
        badge.classList.remove("ai");
      }
      $("aiSummaryText").textContent = (data.ai && data.ai.summary) || "";

      // Keep Auto-Index and Pagination OFF by default (user opts in explicitly)
      const autoIdxToggle = $("optGenerateIndex");
      autoIdxToggle.checked = false;
      $("caseTitleWrap").classList.add("hidden");
      $("optPagination").checked = false;

      renderAuditList((data.ai && data.ai.defect_warnings) || [], (data.ai && data.ai.missing_annexures) || []);
      renderPagesGrid();
      renderBookmarks();
      setActiveStep(2);
    } catch (err) {
      showNotice(err.message || "Error processing uploaded documents.", "error");
    } finally {
      btn.disabled = false;
      spin.classList.add("hidden");
    }
  }

  function renderAuditList(warnings, missingAnnexures) {
    const ul = $("auditList");
    ul.innerHTML = "";

    if (missingAnnexures && missingAnnexures.length) {
      const li = document.createElement("li");
      li.className = "audit-item error";
      li.textContent = `Missing Annexures cited in Index: ${missingAnnexures.join(", ")}`;
      ul.appendChild(li);
    }

    if (!warnings.length && (!missingAnnexures || !missingAnnexures.length)) {
      const li = document.createElement("li");
      li.className = "audit-item ok";
      li.textContent = "No major registry defects flagged. Ready for final generation.";
      ul.appendChild(li);
      return;
    }

    warnings.forEach((w) => {
      const li = document.createElement("li");
      const sev = w.severity === "error" ? "error" : w.severity === "warning" ? "warning" : "";
      li.className = `audit-item ${sev}`;
      li.textContent = w.message;
      ul.appendChild(li);
    });
  }

  function renderPagesGrid() {
    const grid = $("pagesGrid");
    grid.innerHTML = "";

    state.pages.forEach((p, idx) => {
      const card = document.createElement("div");
      card.className = "page-card";
      card.draggable = true;
      card.dataset.index = String(idx);

      const redactCount = (state.redactions[p.page_id] || []).length;
      const flags = [];
      if (p.is_digital_pdf) flags.push(`<span class="flag-chip">1:1 PDF</span>`);
      if (p.page_id === state.indexPageId) flags.push(`<span class="flag-chip">INDEX</span>`);
      if (p.rotation_applied) flags.push(`<span class="flag-chip">↻ ${p.rotation_applied}°</span>`);
      if (p.is_dim) flags.push(`<span class="flag-chip warn">DIM</span>`);
      if (p.is_blurry) flags.push(`<span class="flag-chip warn">BLUR</span>`);
      if (redactCount > 0) flags.push(`<span class="flag-chip redact">${redactCount} REDACTED</span>`);

      const annexVal = state.annexureStamps[p.page_id] || "";

      card.innerHTML = `
        <div class="page-thumb-wrap">
          <img src="${p.thumbnail}" alt="Page ${idx + 1}" />
          <span class="page-num-tag">#${idx + 1}</span>
          <div class="page-flags">${flags.join("")}</div>
        </div>
        <div class="page-meta-name" title="${escapeHtml(p.source_name)}">${escapeHtml(p.source_name)}</div>
        <div class="page-controls">
          <input type="text" class="annex-input" placeholder="Annexure (e.g. P-1)" value="${escapeHtml(annexVal)}" data-pid="${p.page_id}" />
          <div class="page-btn-row">
            <button type="button" class="btn btn-secondary btn-xs btn-redact" data-pid="${p.page_id}">Redact</button>
            <button type="button" class="btn btn-ghost btn-xs btn-remove-page" data-idx="${idx}" title="Remove page">✕</button>
          </div>
        </div>
      `;

      // Drag and drop handlers
      card.addEventListener("dragstart", (e) => {
        state.dragSrcIndex = idx;
        card.classList.add("dragging");
        e.dataTransfer.effectAllowed = "move";
      });
      card.addEventListener("dragend", () => {
        card.classList.remove("dragging");
        document.querySelectorAll(".page-card").forEach((c) => c.classList.remove("drag-over"));
      });
      card.addEventListener("dragover", (e) => {
        e.preventDefault();
        card.classList.add("drag-over");
      });
      card.addEventListener("dragleave", () => {
        card.classList.remove("drag-over");
      });
      card.addEventListener("drop", (e) => {
        e.preventDefault();
        card.classList.remove("drag-over");
        if (state.dragSrcIndex === null || state.dragSrcIndex === idx) return;
        const moved = state.pages.splice(state.dragSrcIndex, 1)[0];
        state.pages.splice(idx, 0, moved);
        state.dragSrcIndex = null;
        renderPagesGrid();
      });

      grid.appendChild(card);
    });

    grid.querySelectorAll(".annex-input").forEach((inp) => {
      inp.addEventListener("input", () => {
        const val = inp.value.trim();
        if (val) state.annexureStamps[inp.dataset.pid] = val;
        else delete state.annexureStamps[inp.dataset.pid];
      });
    });

    grid.querySelectorAll(".btn-redact").forEach((btn) => {
      btn.addEventListener("click", () => openRedactionModal(btn.dataset.pid));
    });

    grid.querySelectorAll(".btn-remove-page").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (state.pages.length <= 1) {
          showNotice("At least one page must remain in the filing bundle.", "info");
          return;
        }
        const i = Number(btn.dataset.idx);
        state.pages.splice(i, 1);
        $("statPages").textContent = String(state.pages.length);
        renderPagesGrid();
      });
    });
  }

  function renderBookmarks() {
    const wrap = $("bookmarksList");
    wrap.innerHTML = "";
    if (!state.bookmarks.length) {
      wrap.innerHTML = `<div class="field-hint">No bookmarks added yet.</div>`;
      return;
    }

    state.bookmarks.forEach((bm, idx) => {
      const row = document.createElement("div");
      row.className = "bm-row";
      row.innerHTML = `
        <input type="text" value="${escapeHtml(bm.title)}" data-idx="${idx}" class="bm-title" placeholder="Section title" />
        <input type="number" min="1" max="${Math.max(1, state.pages.length)}" value="${bm.page_index + 1}" data-idx="${idx}" class="bm-page" title="Page number" />
        <button type="button" class="btn btn-ghost btn-xs bm-del" data-idx="${idx}">✕</button>
      `;
      wrap.appendChild(row);
    });

    wrap.querySelectorAll(".bm-title").forEach((inp) => {
      inp.addEventListener("input", () => {
        state.bookmarks[Number(inp.dataset.idx)].title = inp.value;
      });
    });
    wrap.querySelectorAll(".bm-page").forEach((inp) => {
      inp.addEventListener("input", () => {
        const pg = Math.max(1, Math.min(state.pages.length, Number(inp.value) || 1));
        state.bookmarks[Number(inp.dataset.idx)].page_index = pg - 1;
      });
    });
    wrap.querySelectorAll(".bm-del").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.bookmarks.splice(Number(btn.dataset.idx), 1);
        renderBookmarks();
      });
    });
  }

  // ---------- Redaction Canvas Tool ----------
  function openRedactionModal(pageId) {
    const page = state.pages.find((p) => p.page_id === pageId);
    if (!page) return;
    state.activeRedactPageId = pageId;
    state.tempRedactBoxes = [...(state.redactions[pageId] || [])];

    const img = new Image();
    img.onload = () => {
      state.redactImg = img;
      const canvas = $("redactCanvas");
      const maxW = 660;
      const scale = Math.min(1, maxW / img.width);
      canvas.width = Math.round(img.width * scale);
      canvas.height = Math.round(img.height * scale);
      drawRedactCanvas();
      $("redactionModal").classList.remove("hidden");
    };
    img.src = page.preview_image || page.thumbnail;
  }

  function drawRedactCanvas(previewBox = null) {
    const canvas = $("redactCanvas");
    const ctx = canvas.getContext("2d");
    if (!state.redactImg) return;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(state.redactImg, 0, 0, canvas.width, canvas.height);

    ctx.fillStyle = "#000000";
    state.tempRedactBoxes.forEach((b) => {
      ctx.fillRect(b.x * canvas.width, b.y * canvas.height, b.w * canvas.width, b.h * canvas.height);
    });
    if (previewBox) {
      ctx.fillStyle = "rgba(15, 23, 42, 0.72)";
      ctx.fillRect(
        previewBox.x * canvas.width,
        previewBox.y * canvas.height,
        previewBox.w * canvas.width,
        previewBox.h * canvas.height
      );
    }
    $("redactCountLabel").textContent = `${state.tempRedactBoxes.length} box(es) drawn`;
  }

  function bindRedactCanvasEvents() {
    const canvas = $("redactCanvas");
    let startPt = null;

    const getNorm = (clientX, clientY) => {
      const rect = canvas.getBoundingClientRect();
      return {
        x: Math.max(0, Math.min(1, (clientX - rect.left) / rect.width)),
        y: Math.max(0, Math.min(1, (clientY - rect.top) / rect.height)),
      };
    };

    const startDraw = (cx, cy) => {
      startPt = getNorm(cx, cy);
    };
    const moveDraw = (cx, cy) => {
      if (!startPt) return;
      const cur = getNorm(cx, cy);
      drawRedactCanvas({
        x: Math.min(startPt.x, cur.x),
        y: Math.min(startPt.y, cur.y),
        w: Math.abs(cur.x - startPt.x),
        h: Math.abs(cur.y - startPt.y),
      });
    };
    const endDraw = (cx, cy) => {
      if (!startPt) return;
      const cur = getNorm(cx, cy);
      const box = {
        x: Math.min(startPt.x, cur.x),
        y: Math.min(startPt.y, cur.y),
        w: Math.abs(cur.x - startPt.x),
        h: Math.abs(cur.y - startPt.y),
      };
      if (box.w > 0.01 && box.h > 0.01) {
        state.tempRedactBoxes.push(box);
      }
      startPt = null;
      drawRedactCanvas();
    };

    canvas.addEventListener("mousedown", (e) => startDraw(e.clientX, e.clientY));
    window.addEventListener("mousemove", (e) => moveDraw(e.clientX, e.clientY));
    window.addEventListener("mouseup", (e) => endDraw(e.clientX, e.clientY));

    canvas.addEventListener("touchstart", (e) => {
      e.preventDefault();
      const t = e.touches[0];
      startDraw(t.clientX, t.clientY);
    }, { passive: false });
    canvas.addEventListener("touchmove", (e) => {
      e.preventDefault();
      const t = e.touches[0];
      moveDraw(t.clientX, t.clientY);
    }, { passive: false });
    canvas.addEventListener("touchend", (e) => {
      const t = e.changedTouches[0];
      endDraw(t.clientX, t.clientY);
    });
  }

  // ---------- Export Typed Copy (.docx) ----------
  async function exportTypedCopyDocx() {
    if (!state.jobId) return;
    showNotice("Generating True Typed Copy (.docx)…", "info");
    try {
      const res = await apiFetch(`${API_BASE}/api/export-docx`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          job_id: state.jobId,
          page_ids: state.pages.map((p) => p.page_id),
          only_dim_pages: false,
        }),
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || "Failed to export .docx");
      }
      const blob = await res.blob();
      triggerDownload(blob, "eMunshi_True_Typed_Copy.docx");
      showNotice("True Typed Copy (.docx) downloaded.", "info");
    } catch (err) {
      showNotice(err.message, "error");
    }
  }

  // ---------- Step 3: Generate Final Court PDF / ZIP ----------
  async function generateFinalPdf() {
    if (!state.jobId) return;
    showNotice("");
    const btn = $("btnGenerate");
    const spin = $("generateSpinner");
    btn.disabled = true;
    spin.classList.remove("hidden");

    const annexFormatted = {};
    Object.entries(state.annexureStamps).forEach(([pid, val]) => {
      const clean = val.trim();
      if (!clean) return;
      annexFormatted[pid] = /^annexure/i.test(clean) ? clean.toUpperCase() : `ANNEXURE ${clean.toUpperCase()}`;
    });

    const payload = {
      job_id: state.jobId,
      preset_id: $("presetSelect").value,
      color_mode: state.colorMode,
      page_order: state.pages.map((p) => p.page_id),
      bookmarks: state.bookmarks.map((b) => ({
        title: b.title,
        page_index: b.page_index,
        level: b.level || 1,
      })),
      enable_pagination: $("optPagination").checked,
      pagination_pos: $("paginationPosSelect").value,
      skip_index_pagination: $("optSkipIndex").checked,
      index_page_id: state.indexPageId,
      generate_auto_index: $("optGenerateIndex").checked,
      case_title: $("caseTitleInput").value.trim() || "BEFORE THE HON'BLE COURT",
      auto_index_rows: state.autoIndexRows,
      annexure_stamps: annexFormatted,
      redactions: state.redactions,
      enable_ocr: state.enableOcr,
    };

    try {
      const res = await apiFetch(`${API_BASE}/api/generate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || "Final PDF generation failed.");
      }

      const deletedFlag = res.headers.get("X-Zero-Retention-Deleted");
      const deletedTs = res.headers.get("X-Deletion-Timestamp");
      const volCount = Number(res.headers.get("X-Volume-Count") || "1");
      const sizeMb = res.headers.get("X-File-Size-MB") || "";

      const disposition = res.headers.get("Content-Disposition") || "";
      const match = disposition.match(/filename="?([^"]+)"?/i);
      const filename = match ? match[1] : volCount > 1 ? "eMunshi_Court_Filing_Volumes.zip" : "eMunshi_Court_Filing.pdf";

      const blob = await res.blob();
      triggerDownload(blob, filename);

      // Update Instant Deletion Confirmation badge
      if (deletedFlag === "true") {
        const tsText = deletedTs ? ` (${new Date(deletedTs).toLocaleTimeString()})` : "";
        $("deletionBadgeText").textContent =
          state.lang === "hi"
            ? `ज़ीरो-रिटेंशन सत्यापित: अस्थायी सर्वर फाइलें स्थायी रूप से मिटा दी गईं${tsText}।`
            : `Zero-Retention Confirmed: Temporary server files permanently deleted${tsText}.`;
      }

      $("doneMeta").textContent =
        volCount > 1
          ? `${filename} (${volCount} split volumes · ${sizeMb} MB total) downloaded successfully.`
          : `${filename} (${sizeMb ? sizeMb + " MB · " : ""}A4 Court-Ready PDF) downloaded successfully.`;

      state.jobId = null;
      setActiveStep(3);
    } catch (err) {
      showNotice(err.message || "Error generating final PDF.", "error");
    } finally {
      btn.disabled = false;
      spin.classList.add("hidden");
    }
  }

  function triggerDownload(blob, filename) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 4000);
  }

  async function wipeAndReset() {
    if (state.jobId) {
      try {
        await apiFetch(`${API_BASE}/api/job/${state.jobId}`, { method: "DELETE" }, 10000);
      } catch (_) {}
    }
    state.jobId = null;
    state.files = [];
    state.pages = [];
    state.bookmarks = [];
    state.annexureStamps = {};
    state.redactions = {};
    $("fileInput").value = "";
    renderSelectedFiles();
    showNotice("");
    setActiveStep(1);
  }

  function switchMainTab(tab) {
    const isJdg = tab === "judgments";
    const isInt = tab === "intern";
    const isFile = !isJdg && !isInt;
    $("tabFilingDesk").classList.toggle("active", isFile);
    $("tabJudgmentFinder").classList.toggle("active", isJdg);
    $("tabInternDesk").classList.toggle("active", isInt);
    $("filingStepper").classList.toggle("hidden", !isFile);
    $("judgmentsSection").classList.toggle("hidden", !isJdg);
    $("internSection").classList.toggle("hidden", !isInt);
    if (!isFile) {
      $("step1Section").classList.add("hidden");
      $("step2Section").classList.add("hidden");
      $("step3Section").classList.add("hidden");
      if (isInt && !state.lawLoadedOnce) {
        state.lawLoadedOnce = true;
        runLawConvert();
      }
    } else {
      setActiveStep(state.jobId ? 2 : 1);
    }
    showNotice("");
  }

  function setJudgmentMode(mode) {
    state.jdgMode = mode === "name" ? "name" : "facts";
    $("jdgModeFacts").classList.toggle("active", state.jdgMode === "facts");
    $("jdgModeName").classList.toggle("active", state.jdgMode === "name");
    $("jdgQueryInput").placeholder =
      state.jdgMode === "name"
        ? "e.g., Arnesh Kumar v. State of Bihar"
        : "e.g., cheque bounce security cheque defence 138 NI Act";
  }

  async function runJudgmentSearch(e) {
    if (e && typeof e.preventDefault === "function") e.preventDefault();
    const query = $("jdgQueryInput").value.trim();
    const noticeBar = $("jdgNoticeBar");
    const metaBar = $("jdgMetaBar");
    const listEl = $("jdgResultsList");
    if (!query) {
      listEl.innerHTML = `<div class="empty-state"><div class="empty-title">Search Indian Case Law</div><div class="empty-sub">Enter brief case facts (e.g., “138 NI Act security cheque”) or a citation / party name above.</div></div>`;
      noticeBar.classList.add("hidden");
      metaBar.classList.add("hidden");
      return;
    }

    const btn = $("btnSearchJudgments");
    const spin = $("jdgSpinner");

    btn.disabled = true;
    spin.classList.remove("hidden");
    noticeBar.classList.add("hidden");
    metaBar.classList.add("hidden");
    renderJudgmentSkeletons(3);

    try {
      const res = await apiFetch(`${API_BASE}/api/judgments/search`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query, mode: state.jdgMode }),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "Search failed.");
      }

      state.jdgResults = data.results || [];
      if (data.engine === "gemini_grounded") {
        metaBar.innerHTML = `Engine: <code>Gemini 2.5 Flash + Google Search Grounding</code>`;
        metaBar.classList.remove("hidden");
      } else if (data.engine === "local_library") {
        metaBar.innerHTML = `Engine: <code>Curated Landmark Library</code>`;
        metaBar.classList.remove("hidden");
      }

      if (data.notice) {
        noticeBar.textContent = data.notice;
        noticeBar.classList.remove("hidden");
      }

      renderJudgmentResults(state.jdgResults);
    } catch (err) {
      listEl.innerHTML = "";
      showInlineNoticeWithRetry(
        noticeBar,
        err.message || "Could not complete judgment search.",
        () => runJudgmentSearch()
      );
    } finally {
      btn.disabled = false;
      spin.classList.add("hidden");
    }
  }

  function renderJudgmentResults(results) {
    const listEl = $("jdgResultsList");
    listEl.innerHTML = "";
    if (!results.length) {
      listEl.innerHTML = `<div class="empty-state"><div class="empty-title">No matching judgments found</div><div class="empty-sub">Try broader keywords like “438 CrPC”, “138 NI Act”, “498A”, or switch between Case Facts and Judgment Name mode.</div></div>`;
      return;
    }

    results.forEach((item, idx) => {
      const card = document.createElement("article");
      card.className = "jdg-card";
      const courtLine = [item.court, item.year].filter(Boolean).join(" · ");
      const citationBadge = item.citation
        ? `<span class="jdg-citation-pill">${escapeHtml(item.citation)}</span>`
        : "";
      const pts = Array.isArray(item.key_points) && item.key_points.length
        ? `<ul class="jdg-points">${item.key_points.map((pt) => `<li>${escapeHtml(pt)}</li>`).join("")}</ul>`
        : "";
      card.innerHTML = `
        <h3 class="jdg-card-title">${escapeHtml(item.title)}</h3>
        <div class="jdg-card-court">${escapeHtml(courtLine || "Supreme Court of India")}${citationBadge}</div>
        <p class="jdg-card-summary">${escapeHtml(item.ratio || "")}</p>
        ${pts}
        <div class="jdg-card-actions">
          <button type="button" class="btn btn-primary btn-sm btn-jdg-pdf" data-idx="${idx}">Download Clean A4 PDF</button>
        </div>
      `;
      listEl.appendChild(card);
    });

    listEl.querySelectorAll(".btn-jdg-pdf").forEach((btn) => {
      btn.addEventListener("click", () => downloadJudgmentPdf(Number(btn.dataset.idx), btn));
    });
  }

  async function downloadJudgmentPdf(idx, btn) {
    const item = state.jdgResults[idx];
    if (!item) return;
    const origText = btn.textContent;
    btn.disabled = true;
    btn.textContent = "Preparing PDF…";
    try {
      const res = await apiFetch(`${API_BASE}/api/judgments/pdf`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: item.title || "",
          court: item.court || "",
          year: item.year || "",
          citation: item.citation || "",
          ratio: item.ratio || "",
          key_points: Array.isArray(item.key_points) ? item.key_points : [],
        }),
      });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || "Failed to generate judgment PDF.");
      }
      const disp = res.headers.get("Content-Disposition") || "";
      const match = disp.match(/filename="?([^"]+)"?/i);
      const filename = match ? match[1] : "judgment.pdf";
      const blob = await res.blob();
      triggerDownload(blob, filename);
      showNotice(`Clean A4 judgment PDF downloaded (${filename}). Temporary server copy permanently deleted.`, "info");
    } catch (err) {
      showNotice(err.message || "Error exporting judgment PDF.", "error");
    } finally {
      btn.disabled = false;
      btn.textContent = origText;
    }
  }

  // ---------- Intern & Student Desk (6 Tools) ----------
  function switchInternSubtab(name) {
    document.querySelectorAll(".subtab-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.subtab === name);
    });
    const map = {
      brief: "subBrief",
      law: "subLaw",
      dates: "subDates",
      drafts: "subDrafts",
      memorial: "subMemorial",
      diary: "subDiary",
    };
    Object.entries(map).forEach(([k, id]) => {
      $(id).classList.toggle("hidden", k !== name);
    });
  }

  async function runCaseBrief() {
    const btn = $("btnGenBrief");
    const file = $("cbFile").files[0];
    const text = $("cbText").value.trim();
    const el = $("cbResult");
    if (!file && !text) {
      showNotice("Please upload a judgment PDF/TXT or paste text.", "info");
      return;
    }
    btn.disabled = true;
    btn.textContent = "Generating…";
    el.innerHTML = `
      <div class="skeleton skel-line lg w-60" style="margin-bottom:12px;"></div>
      <div class="skeleton skel-line" style="margin-bottom:8px;"></div>
      <div class="skeleton skel-line w-85" style="margin-bottom:8px;"></div>
      <div class="skeleton skel-line w-40" style="margin-bottom:8px;"></div>
      <div class="skeleton skel-line"></div>
    `;
    el.classList.remove("hidden");
    try {
      const form = new FormData();
      if (file) form.append("file", file);
      form.append("text", text);
      const res = await apiFetch(`${API_BASE}/api/intern/case-brief`, { method: "POST", body: form });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Case brief failed.");
      state.lastBrief = data.brief;
      const b = data.brief;
      el.innerHTML = `
        <div class="row-between">
          <strong style="font-family:var(--font-serif);font-size:15px;">${escapeHtml(b.title_citation || "Case Brief")}</strong>
          <div class="inline-actions" style="margin:0;">
            <button type="button" class="btn btn-secondary btn-sm" id="btnCbDocx">Export .docx</button>
            <button type="button" class="btn btn-primary btn-sm" id="btnCbPdf">Export A4 PDF</button>
          </div>
        </div>
        <h4>1. Facts</h4><p>${escapeHtml(b.facts || "—")}</p>
        <h4>2. Issues</h4><p>${escapeHtml(b.issues || "—")}</p>
        <h4>3. Arguments (Petitioner)</h4><p>${escapeHtml(b.arguments_petitioner || "—")}</p>
        <h4>4. Arguments (Respondent)</h4><p>${escapeHtml(b.arguments_respondent || "—")}</p>
        <h4>5. Ratio Decidendi</h4><p>${escapeHtml(b.ratio || "—")}</p>
        <h4>6. Held</h4><p>${escapeHtml(b.held || "—")}</p>
      `;
      el.classList.remove("hidden");
      $("btnCbDocx").addEventListener("click", () => exportCaseBrief("docx"));
      $("btnCbPdf").addEventListener("click", () => exportCaseBrief("pdf"));
      showNotice("");
    } catch (err) {
      el.classList.add("hidden");
      showNotice(err.message, "error", () => runCaseBrief());
    } finally {
      btn.disabled = false;
      btn.textContent = "Generate Case Brief";
    }
  }

  async function exportCaseBrief(format) {
    if (!state.lastBrief) return;
    try {
      const res = await apiFetch(`${API_BASE}/api/intern/case-brief/export`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ format, brief: state.lastBrief }),
      });
      if (!res.ok) throw new Error("Export failed.");
      const blob = await res.blob();
      triggerDownload(blob, `Case_Brief.${format}`);
    } catch (err) {
      showNotice(err.message, "error", () => exportCaseBrief(format));
    }
  }

  async function runLawConvert(e, force = false) {
    if (e && typeof e.preventDefault === "function") e.preventDefault();
    const query = $("lawQuery").value.trim();
    if (!force && state.lastLawQuery === query) return;
    state.lastLawQuery = query;
    const notice = $("lawNotice");
    const tbody = $("lawTableBody");
    notice.classList.add("hidden");
    renderTableSkeletons(tbody, 4, 4);
    try {
      const res = await apiFetch(`${API_BASE}/api/intern/law-convert`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Conversion lookup failed.");
      tbody.innerHTML = "";
      const rows = data.results || [];
      if (!rows.length) {
        tbody.innerHTML = `<tr><td colspan="4" style="text-align:center;color:var(--text-soft);padding:18px;">No matching section found. Try e.g. “420 IPC”, “438 CrPC”, “65B IEA”, or “318 BNS”.</td></tr>`;
      } else {
        rows.forEach((r) => {
          const tr = document.createElement("tr");
          tr.innerHTML = `<td><strong>${escapeHtml(r.old)}</strong></td><td><strong>${escapeHtml(r.new)}</strong></td><td>${escapeHtml(r.topic)}</td><td>${escapeHtml(r.change)}</td>`;
          tbody.appendChild(tr);
        });
      }
      if (data.notice) {
        notice.textContent = data.notice;
        notice.classList.remove("hidden");
      }
    } catch (err) {
      state.lastLawQuery = null;
      tbody.innerHTML = "";
      showInlineNoticeWithRetry(notice, err.message, () => runLawConvert(null, true));
    }
  }

  async function runListOfDates() {
    const btn = $("btnGenDates");
    const file = $("lodFile").files[0];
    const text = $("lodText").value.trim();
    const wrap = $("lodResultWrap");
    const tbody = $("lodTableBody");
    if (!file && !text) {
      showNotice("Please upload a PDF/document or paste text with dates.", "info");
      return;
    }
    btn.disabled = true;
    btn.textContent = "Extracting…";
    wrap.classList.remove("hidden");
    renderTableSkeletons(tbody, 2, 4);
    try {
      const form = new FormData();
      if (file) form.append("file", file);
      form.append("text", text);
      const res = await apiFetch(`${API_BASE}/api/intern/list-of-dates`, { method: "POST", body: form });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Extraction failed.");
      state.lastDates = data.events || [];
      tbody.innerHTML = "";
      if (!state.lastDates.length) {
        tbody.innerHTML = `<tr><td colspan="2" style="text-align:center;color:var(--text-soft);padding:18px;">No dates detected in the uploaded text.</td></tr>`;
      } else {
        state.lastDates.forEach((ev) => {
          const tr = document.createElement("tr");
          tr.innerHTML = `<td><strong>${escapeHtml(ev.date)}</strong></td><td>${escapeHtml(ev.event)}</td>`;
          tbody.appendChild(tr);
        });
      }
      $("btnLodDocx").classList.toggle("hidden", !state.lastDates.length);
      $("btnLodPdf").classList.toggle("hidden", !state.lastDates.length);
      showNotice(state.lastDates.length ? "" : "No dates detected in the text.", "info");
    } catch (err) {
      wrap.classList.add("hidden");
      showNotice(err.message, "error", () => runListOfDates());
    } finally {
      btn.disabled = false;
      btn.textContent = "Extract List of Dates";
    }
  }

  async function exportListOfDates(format) {
    if (!state.lastDates.length) return;
    try {
      const res = await apiFetch(`${API_BASE}/api/intern/list-of-dates/export`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ format, title: $("lodTitle").value.trim(), events: state.lastDates }),
      });
      if (!res.ok) throw new Error("Export failed.");
      const blob = await res.blob();
      triggerDownload(blob, `List_of_Dates.${format}`);
    } catch (err) {
      showNotice(err.message, "error", () => exportListOfDates(format));
    }
  }

  async function downloadInternDraft() {
    const btn = $("btnDownloadDraft");
    btn.disabled = true;
    try {
      const payload = {
        draft_type: $("drfType").value,
        court_name: $("drfCourt").value.trim(),
        case_no: $("drfCaseNo").value.trim(),
        parties: $("drfParties").value.trim(),
        date_str: $("drfDate").value.trim(),
        details: $("drfDetails").value.trim(),
        advocate_name: $("drfAdvocate").value.trim(),
      };
      const res = await apiFetch(`${API_BASE}/api/intern/draft-docx`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) throw new Error("Draft generation failed.");
      const blob = await res.blob();
      triggerDownload(blob, `${payload.draft_type}_draft.docx`);
    } catch (err) {
      showNotice(err.message, "error", () => downloadInternDraft());
    } finally {
      btn.disabled = false;
    }
  }

  async function formatMemorial() {
    const btn = $("btnFormatMemorial");
    const file = $("memFile").files[0];
    const text = $("memText").value.trim();
    if (!file && !text) {
      showNotice("Please upload a draft file or paste raw text.", "info");
      return;
    }
    btn.disabled = true;
    btn.textContent = "Formatting…";
    try {
      const form = new FormData();
      if (file) form.append("file", file);
      form.append("text", text);
      form.append("title", $("memTitle").value.trim() || "Moot Memorial");
      const res = await apiFetch(`${API_BASE}/api/intern/memorial-docx`, { method: "POST", body: form });
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || "Formatting failed.");
      }
      const blob = await res.blob();
      triggerDownload(blob, "Formatted_Memorial.docx");
    } catch (err) {
      showNotice(err.message, "error", () => formatMemorial());
    } finally {
      btn.disabled = false;
      btn.textContent = "Format & Download .docx";
    }
  }

  function loadDiary() {
    try {
      const raw = localStorage.getItem(DIARY_STORAGE_KEY);
      state.diaryEntries = raw ? JSON.parse(raw) : [];
    } catch (_) {
      state.diaryEntries = [];
    }
    renderDiaryTable();
  }

  function saveDiary() {
    try {
      localStorage.setItem(DIARY_STORAGE_KEY, JSON.stringify(state.diaryEntries));
    } catch (_) {}
  }

  function renderDiaryTable() {
    const tbody = $("dryTableBody");
    tbody.innerHTML = "";
    if (!state.diaryEntries.length) {
      tbody.innerHTML = `<tr><td colspan="5" style="color:var(--text-soft);text-align:center;">No entries logged yet. Add your first daily observation above.</td></tr>`;
      return;
    }
    state.diaryEntries.forEach((ent, i) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td><strong>${escapeHtml(ent.date)}</strong></td>
        <td>${escapeHtml(ent.court)}</td>
        <td>${escapeHtml(ent.case_title)}</td>
        <td>${escapeHtml(ent.learning)}</td>
        <td><button type="button" class="btn btn-ghost btn-xs dry-del" data-i="${i}">✕</button></td>
      `;
      tbody.appendChild(tr);
    });
    tbody.querySelectorAll(".dry-del").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.diaryEntries.splice(Number(btn.dataset.i), 1);
        saveDiary();
        renderDiaryTable();
      });
    });
  }

  function addDiaryEntry() {
    const date = $("dryDate").value.trim() || new Date().toLocaleDateString("en-IN");
    const court = $("dryCourt").value.trim();
    const case_title = $("dryCase").value.trim();
    const learning = $("dryLearn").value.trim();
    if (!court && !case_title && !learning) {
      showNotice("Enter at least a court, case, or observation.", "info");
      return;
    }
    state.diaryEntries.push({ date, court, case_title, learning });
    saveDiary();
    renderDiaryTable();
    $("dryCourt").value = "";
    $("dryCase").value = "";
    $("dryLearn").value = "";
    showNotice("");
  }

  async function exportDiaryPdf() {
    if (!state.diaryEntries.length) {
      showNotice("Add at least one diary entry before exporting.", "info");
      return;
    }
    try {
      const res = await apiFetch(`${API_BASE}/api/intern/diary-pdf`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          student_name: $("dryStudent").value.trim(),
          college: $("dryCollege").value.trim(),
          chamber_name: $("dryChamber").value.trim(),
          period: $("dryPeriod").value.trim(),
          entries: state.diaryEntries,
        }),
      });
      if (!res.ok) throw new Error("Diary PDF export failed.");
      const blob = await res.blob();
      triggerDownload(blob, "Internship_Diary.pdf");
    } catch (err) {
      showNotice(err.message, "error", () => exportDiaryPdf());
    }
  }

  // ---------- Event Wiring ----------
  function goHome(e) {
    if (e) e.preventDefault();
    switchMainTab("filing");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function init() {
    loadHealthAndPresets();
    bindRedactCanvasEvents();
    loadDiary();

    // Top-left Home logo button
    const homeBtn = $("home-btn");
    if (homeBtn) homeBtn.addEventListener("click", goHome);

    // Primary desk tabs
    $("tabFilingDesk").addEventListener("click", () => switchMainTab("filing"));
    $("tabJudgmentFinder").addEventListener("click", () => switchMainTab("judgments"));
    $("tabInternDesk").addEventListener("click", () => switchMainTab("intern"));

    // Friendly empty state on Judgment Finder before first search
    const jdgList = $("jdgResultsList");
    if (jdgList && !jdgList.children.length) {
      jdgList.innerHTML = `<div class="empty-state"><div class="empty-title">Search Indian Case Law</div><div class="empty-sub">Enter brief case facts or a judgment name/citation above, or tap a quick example chip.</div></div>`;
    }

    // Intern Desk sub-tabs & actions (with 300ms debounced IPC/BNS search)
    document.querySelectorAll(".subtab-btn").forEach((b) => {
      b.addEventListener("click", () => {
        switchInternSubtab(b.dataset.subtab);
        if (b.dataset.subtab === "law" && !state.lawLoadedOnce) {
          state.lawLoadedOnce = true;
          runLawConvert(null, true);
        }
      });
    });
    const debouncedLawConvert = debounce(() => runLawConvert(null, false), 300);
    $("btnGenBrief").addEventListener("click", runCaseBrief);
    $("lawConvertForm").addEventListener("submit", (e) => {
      debouncedLawConvert.cancel();
      runLawConvert(e, true);
    });
    $("lawQuery").addEventListener("input", () => debouncedLawConvert());
    document.querySelectorAll(".law-chip").forEach((c) => {
      c.addEventListener("click", () => {
        debouncedLawConvert.cancel();
        $("lawQuery").value = c.dataset.q || "";
        runLawConvert(null, true);
      });
    });
    $("btnGenDates").addEventListener("click", runListOfDates);
    $("btnLodDocx").addEventListener("click", () => exportListOfDates("docx"));
    $("btnLodPdf").addEventListener("click", () => exportListOfDates("pdf"));
    $("btnDownloadDraft").addEventListener("click", downloadInternDraft);
    $("btnFormatMemorial").addEventListener("click", formatMemorial);
    $("btnAddDiaryEntry").addEventListener("click", addDiaryEntry);
    $("btnExportDiaryPdf").addEventListener("click", exportDiaryPdf);
    $("btnClearDiary").addEventListener("click", () => {
      state.diaryEntries = [];
      saveDiary();
      renderDiaryTable();
    });

    // Judgment Finder events (with 300ms debounce on input)
    const debouncedJdgSearch = debounce(() => {
      const q = $("jdgQueryInput").value.trim();
      if (q.length >= 3) runJudgmentSearch();
    }, 300);
    $("jdgModeFacts").addEventListener("click", () => setJudgmentMode("facts"));
    $("jdgModeName").addEventListener("click", () => setJudgmentMode("name"));
    $("jdgSearchForm").addEventListener("submit", (e) => {
      debouncedJdgSearch.cancel();
      runJudgmentSearch(e);
    });
    $("jdgQueryInput").addEventListener("input", () => debouncedJdgSearch());
    document.querySelectorAll("#jdgExamples .chip-btn").forEach((chip) => {
      chip.addEventListener("click", () => {
        debouncedJdgSearch.cancel();
        setJudgmentMode(chip.dataset.mode || "facts");
        $("jdgQueryInput").value = chip.dataset.q || "";
        runJudgmentSearch();
      });
    });

    // Language toggle
    document.querySelectorAll(".lang-btn").forEach((btn) => {
      btn.addEventListener("click", () => applyLanguage(btn.dataset.lang));
    });

    // Color mode segmented buttons
    document.querySelectorAll(".seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.colorMode = btn.dataset.colormode;
      });
    });

    const presetSel = $("presetSelect");
    if (presetSel) presetSel.addEventListener("change", updatePresetNote);

    // Legacy Step 1 dropzone bindings (safely guarded when instant-desk.js replaces #step1Section)
    const dropzone = $("dropzone");
    const fileInput = $("fileInput");
    const btnPick = $("btnPickFiles");
    const btnClear = $("btnClearFiles");
    if (btnPick && fileInput) {
      btnPick.addEventListener("click", (e) => {
        e.stopPropagation();
        fileInput.click();
      });
    }
    if (btnClear && fileInput) {
      btnClear.addEventListener("click", (e) => {
        e.stopPropagation();
        state.files = [];
        fileInput.value = "";
        renderSelectedFiles();
      });
    }
    if (dropzone && fileInput) {
      dropzone.addEventListener("click", () => fileInput.click());
      fileInput.addEventListener("change", () => addFiles(fileInput.files));
      dropzone.addEventListener("dragover", (e) => {
        e.preventDefault();
        dropzone.classList.add("dragover");
      });
      dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
      dropzone.addEventListener("drop", (e) => {
        e.preventDefault();
        dropzone.classList.remove("dragover");
        addFiles(e.dataTransfer.files);
      });
    }

    const btnProcess = $("btnProcess");
    if (btnProcess) btnProcess.addEventListener("click", runProcess);
    $("btnExportDocx").addEventListener("click", exportTypedCopyDocx);
    $("btnGenerate").addEventListener("click", generateFinalPdf);
    $("btnStartOver").addEventListener("click", wipeAndReset);
    $("btnNewFiling").addEventListener("click", wipeAndReset);

    $("optGenerateIndex").addEventListener("change", (e) => {
      $("caseTitleWrap").classList.toggle("hidden", !e.target.checked);
    });

    $("btnAddBookmark").addEventListener("click", () => {
      state.bookmarks.push({ title: "New Section", page_index: 0, level: 1 });
      renderBookmarks();
    });

    $("btnWhatsAppShare").addEventListener("click", () => {
      showNotice("Phase 2 Preview: Encrypted 1-time WhatsApp link sharing will be enabled alongside Razorpay billing.", "info");
    });

    // Redaction modal buttons
    const closeModal = () => $("redactionModal").classList.add("hidden");
    $("btnCloseRedact").addEventListener("click", closeModal);
    $("redactionBackdrop").addEventListener("click", closeModal);
    $("btnUndoRedact").addEventListener("click", () => {
      state.tempRedactBoxes.pop();
      drawRedactCanvas();
    });
    $("btnClearRedact").addEventListener("click", () => {
      state.tempRedactBoxes = [];
      drawRedactCanvas();
    });
    $("btnSaveRedact").addEventListener("click", () => {
      if (state.activeRedactPageId) {
        if (state.tempRedactBoxes.length) {
          state.redactions[state.activeRedactPageId] = [...state.tempRedactBoxes];
        } else {
          delete state.redactions[state.activeRedactPageId];
        }
        renderPagesGrid();
      }
      closeModal();
    });

    // Stepper navigation
    $("navStep1").addEventListener("click", () => {
      if (state.jobId) setActiveStep(1);
    });
    $("navStep2").addEventListener("click", () => {
      if (state.jobId) setActiveStep(2);
    });
  }

  document.addEventListener("DOMContentLoaded", init);
})();
