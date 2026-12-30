/* eMunshi — Instant Browser-Side e-Filing PDF Engine (v5)
   100% Client-Side (pdf-lib + pdf.js):
   - Zero upload for merging, deskewing, redacting, annexure stamping & volume splitting
   - Court Presets (District 20 MB / High Court 25 MB / Supreme Court 20 MB / NCLT 25 MB) + Auto Volume Split
   - Hybrid AI Visual Auto-Bookmarking (heading-anchored text rules + Gemini 2.5 Flash Vision batches + Resume)
   - Fast Auto-Deskew (-10° to +10° in 0.5° steps, separated from AI scan) + -1°/+1° controls
   - Permanent Client-Side Redaction Tool (flattened black boxes on exported pixels)
   - Optional Annexure Stamp (ANNEXURE P-1), Skip Index Page numbering & Unicode/Hindi Index rendering
   - Lazy Thumbnails (IntersectionObserver) & Full EN / हिंदी Localization */

(function () {
  "use strict";
  if (typeof window === "undefined") return;

  function resolveApiBase() {
    const host = (window.location.hostname || "").toLowerCase();
    if (host === "localhost" || host === "127.0.0.1") {
      return "";
    }
    if (host === "emunshi-in.web.app" || host.endsWith(".web.app") || host.endsWith(".firebaseapp.com")) {
      return "https://emunshi-api.onrender.com";
    }
    return "https://emunshi-api.onrender.com";
  }

  const API_BASE = resolveApiBase();

  const SMART_BATCH_SIZE = 9;
  const SMART_THUMB_WIDTH = 450;
  const SMART_API_TIMEOUT_MS = 90000;

  const PRESETS = {
    district: {
      labelEn: "Delhi District Courts (e-Filing 3.0) — 20 MB",
      labelHi: "दिल्ली जिला न्यायालय (ई-फाइलिंग 3.0) — 20 MB",
      maxMb: 20, prefix: "P", margins: '0.9" left · 0.65" top/bot', compLevel: "Balanced", bmRule: "Index + Pleadings + Annexures",
    },
    high_court: {
      labelEn: "Delhi High Court — 25 MB",
      labelHi: "दिल्ली उच्च न्यायालय — 25 MB",
      maxMb: 25, prefix: "P", margins: '1.0" left · 0.75" top/bot', compLevel: "High Readability", bmRule: "Full e-Filing Outline Mandatory",
    },
    supreme_court: {
      labelEn: "Supreme Court — 20 MB",
      labelHi: "सर्वोच्च न्यायालय — 20 MB",
      maxMb: 20, prefix: "P", margins: '1.05" left · 0.80" top/bot', compLevel: "High Readability", bmRule: "Paperbook Index + Bookmarks",
    },
    nclt: {
      labelEn: "NCLT / Consumer Forum — 25 MB",
      labelHi: "NCLT / उपभोक्ता फोरम — 25 MB",
      maxMb: 25, prefix: "A", margins: '0.9" left · 0.65" top/bot', compLevel: "Balanced", bmRule: "Annexures A-1 / C-1 Outline",
    },
  };

  // Mirrors backend/court_taxonomy.py CASE_TYPE_PROFILES for instant local bundle checklist feedback
  const CASE_PROFILES = {
    sec_138_ni: { label: "Sec 138 NI Act", prefix: "P", items: [
      { label: "Complaint u/s 138 NI Act", kw: ["138", "ni act", "complaint"] },
      { label: "Dishonoured Cheque", kw: ["cheque", "check"] },
      { label: "Bank Return Memo", kw: ["return memo", "memo", "funds insufficient"] },
      { label: "Legal Demand Notice", kw: ["demand notice", "legal notice", "notice"] },
      { label: "Speed Post Receipt / Tracking", kw: ["speed post", "postal", "tracking", "india post"] },
      { label: "Evidence Affidavit", kw: ["affidavit", "evidence"] },
    ]},
    bail_application: { label: "Regular Bail", prefix: "P", items: [
      { label: "Bail Application", kw: ["bail"] },
      { label: "Memo of Parties", kw: ["memo of parties", "parties"] },
      { label: "Copy of FIR", kw: ["fir", "first information"] },
      { label: "Custody Certificate", kw: ["custody", "nominal roll"] },
      { label: "MLC / Medical Record", kw: ["mlc", "medical", "hospital"] },
      { label: "Vakalatnama", kw: ["vakalat"] },
    ]},
    civil_suit: { label: "Civil Suit", prefix: "P", items: [
      { label: "Plaint", kw: ["plaint", "suit"] },
      { label: "Memo of Parties", kw: ["memo of parties", "parties"] },
      { label: "Supporting Affidavit", kw: ["affidavit", "verification"] },
      { label: "List of Documents", kw: ["list of documents"] },
      { label: "Vakalatnama", kw: ["vakalat"] },
    ]},
    commercial_suit: { label: "Commercial Suit", prefix: "P", items: [
      { label: "Commercial Plaint", kw: ["plaint", "commercial"] },
      { label: "Statement of Truth", kw: ["statement of truth"] },
      { label: "Memo of Parties", kw: ["memo of parties", "parties"] },
      { label: "Tax Invoice / Agreement", kw: ["invoice", "agreement", "contract"] },
      { label: "Vakalatnama", kw: ["vakalat"] },
    ]},
    high_court_writ: { label: "High Court Writ", prefix: "P", items: [
      { label: "Urgency Application", kw: ["urgent", "urgency"] },
      { label: "Synopsis & List of Dates", kw: ["synopsis", "list of dates"] },
      { label: "Memo of Parties", kw: ["memo of parties", "parties"] },
      { label: "Writ Petition", kw: ["writ", "petition"] },
      { label: "Supporting Affidavit", kw: ["affidavit"] },
      { label: "Vakalatnama", kw: ["vakalat"] },
    ]},
    consumer_complaint: { label: "Consumer / e-Jagriti", prefix: "A", items: [
      { label: "Consumer Complaint", kw: ["consumer", "complaint"] },
      { label: "Memo of Parties", kw: ["memo of parties", "parties"] },
      { label: "Supporting Affidavit", kw: ["affidavit"] },
      { label: "Invoice / Payment Receipt", kw: ["invoice", "receipt", "agreement"] },
      { label: "Legal Notice", kw: ["notice"] },
    ]},
    family_matter: { label: "Family Matter", prefix: "P", items: [
      { label: "Family / Matrimonial Petition", kw: ["divorce", "maintenance", "dv", "domestic violence", "petition"] },
      { label: "Memo of Parties", kw: ["memo of parties", "parties"] },
      { label: "Income & Assets Affidavit", kw: ["income", "assets"] },
      { label: "Marriage Certificate / ID Proof", kw: ["marriage", "aadhaar", "pan"] },
      { label: "Vakalatnama", kw: ["vakalat"] },
    ]},
    pgc_rti: { label: "PGC / RTI", prefix: "A", items: [
      { label: "Formal Complaint / Representation", kw: ["complaint", "representation"] },
      { label: "Letter of Authorization", kw: ["authorization", "authorisation", "authority"] },
      { label: "Grievance / RTI Record", kw: ["grievance", "rti", "atr", "action taken"] },
    ]},
    arbitration: { label: "Arbitration", prefix: "C", items: [
      { label: "Statement of Claim", kw: ["claim", "arbitration"] },
      { label: "Arbitration Agreement", kw: ["agreement", "contract"] },
      { label: "Invocation Notice", kw: ["notice", "invocation"] },
      { label: "Affidavit / Statement of Truth", kw: ["affidavit", "statement of truth"] },
    ]},
  };

  const TEXTS = {
    en: {
      badge: "⚡ Instant Local Engine · AI Vision · Deskew · Redact",
      title: "Prepare Court-Ready e-Filing PDF",
      desc: "Merge 18–50 MB PDFs & scans locally in seconds. Auto-bookmark scanned court pages, straighten tilted scans, redact Aadhaar/phones, stamp annexures, and split volumes under court MB limits.",
      presetLbl: "Court Preset:",
      dropTitle: "Tap to select PDFs / photos or drag & drop here",
      dropSub: "Supports PDF, JPG, PNG & WEBP · Zero server upload for PDF assembly",
      selectBtn: "+ Select Files",
      clearBtn: "Clear All",
      emptyTitle: "No files added yet",
      emptySub: "Upload your Index, Petition, Affidavit, FIR, DAR, MLC, Vakalatnama, or Annexures to begin.",
      scanBtn: "Auto-Detect All Bookmarks",
      resumeBtn: "Resume AI Scan",
      optAutoSortTitle: "Auto-Sort & Index like a Court Clerk (move Index to Page 1, remove duplicates & sync clickable bookmarks)",
      optAutoSortSub: "Runs zero-retention sorting for Page-1 Index, duplicate removal, strict Index-only bookmarks & clickable links. Uncheck for plain local merge.",
      optBmTitle: "Clickable PDF Bookmarks",
      optBmSub: "Embeds e-Filing 3.0 PDF Outline sidebar",
      optDeskewTitle: "Auto-Straighten Tilted Scans",
      optDeskewSub: "Detects & corrects ±10° tilt cleanly (white fill)",
      optPageNumTitle: "Court Page Numbering",
      optPageNumSub: "Adds “Page 1 of N” cleanly at top-right",
      optSkipIdxTitle: "Skip Index Page Numbering",
      optSkipIdxSub: "Start Page 1 after the Index page",
      optIndexTitle: "Auto-Generate Index Page",
      optIndexSub: "Prepends clean unbranded A4 Court Index",
      previewBtn: "1. Preview, Reorder & Edit",
      downloadBtn: "⬇ Download Court-Ready PDF",
      bmMgrTitle: "Bookmarks Manager (e-Filing 3.0 Outline)",
      bmMgrSub: "Auto-detected from filenames, headings & Gemini Vision. Add, edit, or delete anytime.",
      addBmBtn: "+ Add Bookmark",
      previewTitle: "Visual Page Sequence",
      previewSub: "Drag or use ◀ ▶ to reorder · ↻ rotate · -1°/+1° straighten · 🖍 redact · 🔖 bookmark/annexure · × delete.",
      downloadBtn2: "⬇ Download Final PDF",
      emptyPagesTitle: "All pages removed",
      emptyPagesSub: "Upload files or click “Preview” again to rebuild pages.",
      bmModalSave: "Save",
      bmModalCancel: "Cancel",
      bmModalRemove: "Remove Bookmark",
      redactTitle: "Permanent Redaction Tool",
      redactHint: "Drag to draw solid black boxes over Aadhaar, phone numbers, or sensitive names. Permanently flattened into the PDF.",
      redactUndo: "Undo Last",
      redactClear: "Clear All",
      redactSave: "Apply Redactions",
    },
    hi: {
      badge: "⚡ लोकल PDF इंजन · AI बुकमार्क · डेस्क्यू · रिडक्शन",
      title: "कोर्ट-रेडी ई-फाइलिंग PDF तैयार करें",
      desc: "18–50 MB की PDF और स्कैन ब्राउज़र में ही सेकंडों में जोड़ें। स्कैन पन्नों पर ऑटो-बुकमार्क, तिरछे स्कैन सीधे करना, आधार/फ़ोन रिडक्शन, Annexure स्टाम्प और वॉल्यूम स्प्लिट।",
      presetLbl: "न्यायालय प्रीसेट:",
      dropTitle: "PDF / फोटो चुनने के लिए टैप करें या यहाँ खींचें",
      dropSub: "PDF, JPG, PNG व WEBP समर्थित · फाइलें आपके डिवाइस पर ही रहती हैं",
      selectBtn: "+ फाइलें चुनें",
      clearBtn: "सभी हटाएँ",
      emptyTitle: "अभी कोई फाइल नहीं जोड़ी गई है",
      emptySub: "शुरू करने के लिए Index, Petition, Affidavit, FIR, DAR, MLC, Vakalatnama या Annexure अपलोड करें।",
      scanBtn: "सभी बुकमार्क ऑटो-डिटेक्ट करें",
      resumeBtn: "AI स्कैन आगे बढ़ाएँ",
      optAutoSortTitle: "कोर्ट क्लर्क की तरह ऑटो-सॉर्ट और इंडेक्स करें (Index पेज 1 पर, डुप्लिकेट हटाएँ व क्लिकेबल बुकमार्क जोड़ें)",
      optAutoSortSub: "पेज-1 Index, डुप्लिकेट हटाने, सटीक Index-आधारित बुकमार्क व क्लिकेबल लिंक के लिए ऑटो-सॉर्ट चलाएँ। सादे लोकल मर्ज के लिए अनचेक करें।",
      optBmTitle: "क्लिकेबल PDF बुकमार्क",
      optBmSub: "ई-फाइलिंग 3.0 PDF आउटलाइन साइडबार जोड़ता है",
      optDeskewTitle: "तिरछे स्कैन ऑटो-सीधे करें",
      optDeskewSub: "±10° झुकाव को सफ़ेद बैकग्राउंड के साथ सीधा करें",
      optPageNumTitle: "कोर्ट पेज नंबरिंग",
      optPageNumSub: "ऊपर-दाएँ कोने पर “Page 1 of N” जोड़ता है",
      optSkipIdxTitle: "इंडेक्स पेज पर नंबर न लगाएँ",
      optSkipIdxSub: "इंडेक्स के बाद मुख्य पन्ने से Page 1 शुरू करें",
      optIndexTitle: "ऑटो-जेनरेट इंडेक्स पेज",
      optIndexSub: "साफ़, बिना वॉटरमार्क वाला A4 कोर्ट इंडेक्स जोड़ता है",
      previewBtn: "1. प्रीव्यू, क्रम व संपादन",
      downloadBtn: "⬇ कोर्ट-रेडी PDF डाउनलोड करें",
      bmMgrTitle: "बुकमार्क मैनेजर (ई-फाइलिंग 3.0 आउटलाइन)",
      bmMgrSub: "फाइल नाम, शीर्षक व Gemini Vision से स्वतः पहचाने गए। कभी भी जोड़ें, बदलें या हटाएँ।",
      addBmBtn: "+ बुकमार्क जोड़ें",
      previewTitle: "पेज क्रम एवं प्रीव्यू",
      previewSub: "क्रम बदलने के लिए ड्रैग या ◀ ▶ · ↻ घुमाएँ · -1°/+1° सीधा करें · 🖍 रिडक्ट · 🔖 बुकमार्क/Annexure · × हटाएँ।",
      downloadBtn2: "⬇ अंतिम PDF डाउनलोड करें",
      emptyPagesTitle: "सभी पन्ने हटा दिए गए हैं",
      emptyPagesSub: "पन्ने वापस लाने के लिए फाइलें अपलोड करें या “प्रीव्यू” दबाएँ।",
      bmModalSave: "सहेजें",
      bmModalCancel: "रद्द करें",
      bmModalRemove: "बुकमार्क हटाएँ",
      redactTitle: "स्थायी रिडक्शन टूल",
      redactHint: "आधार, फ़ोन नंबर या नाम पर काले बॉक्स खींचें। ये एक्सपोर्ट PDF में स्थायी रूप से लॉक हो जाएँगे।",
      redactUndo: "पिछला हटाएँ",
      redactClear: "सभी हटाएँ",
      redactSave: "रिडक्शन लागू करें",
    },
  };

  function L(key) {
    const lang = window.eMunshiLang === "hi" ? "hi" : "en";
    return (TEXTS[lang] && TEXTS[lang][key]) || TEXTS.en[key] || key;
  }

  // Heading-anchored Indian Court document rules (reduces false positives in body text)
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
    if (!bytes || bytes <= 0) return "0 KB";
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
    const head = (pageText || "").slice(0, 320);
    const fnClean = String(fileName || "").replace(/\.[^.]+$/, "");
    for (const rule of LEGAL_RULES) {
      const mFn = fnClean.match(rule.re);
      if (mFn) return rule.label ? rule.label : normalizeAnnexure(mFn[1]);
    }
    const fromText = detectHeadingFromText(head);
    if (fromText) return fromText;
    const clean = fnClean.replace(/[_\-]+/g, " ").replace(/\s+/g, " ").trim();
    return clean ? clean.charAt(0).toUpperCase() + clean.slice(1) : "Document";
  }

  // Only inspect top heading window (~280 chars) so mid-page mentions like "referred to FIR" don't false-trigger
  function detectHeadingFromText(text) {
    if (!text) return null;
    const head = text.slice(0, 280).trim();
    for (const rule of LEGAL_RULES) {
      const m = head.match(rule.re);
      if (m && m.index !== undefined && m.index <= 160) {
        return rule.label ? rule.label : normalizeAnnexure(m[1]);
      }
    }
    return null;
  }

  function isWinAnsiSafe(text) {
    return /^[\x20-\x7E\xA0-\xFF]*$/.test(String(text || ""));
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

  // Render Unicode/Hindi/₹ text as a crisp high-DPI PNG stripe for embedding in pdf-lib Index tables
  async function renderUnicodeLinePng(text, maxWidthPt, fontSizePt, bold) {
    const scale = 3;
    const cw = Math.ceil(maxWidthPt * scale);
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(20, cw);
    canvas.height = Math.ceil(fontSizePt * 4 * scale);
    const ctx = canvas.getContext("2d", { alpha: false });
    ctx.fillStyle = "#FFFFFF";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = "#000000";
    ctx.font = `${bold ? "700" : "400"} ${fontSizePt * scale}px "Noto Sans Devanagari", "Noto Serif", Georgia, serif`;
    ctx.textBaseline = "top";

    const words = String(text || "").split(/\s+/).filter(Boolean);
    const lines = [];
    let cur = words[0] || "";
    for (let i = 1; i < words.length; i++) {
      const cand = cur + " " + words[i];
      if (ctx.measureText(cand).width <= cw - 4) cur = cand;
      else {
        lines.push(cur);
        cur = words[i];
      }
    }
    if (cur) lines.push(cur);
    const finalLines = lines.slice(0, 3);
    const lh = fontSizePt * 1.32 * scale;
    const usedH = Math.max(fontSizePt * 1.4 * scale, finalLines.length * lh + 4);
    const outCanvas = document.createElement("canvas");
    outCanvas.width = canvas.width;
    outCanvas.height = Math.ceil(usedH);
    const octx = outCanvas.getContext("2d", { alpha: false });
    octx.fillStyle = "#FFFFFF";
    octx.fillRect(0, 0, outCanvas.width, outCanvas.height);
    octx.fillStyle = "#000000";
    octx.font = ctx.font;
    octx.textBaseline = "top";
    finalLines.forEach((ln, idx) => octx.fillText(ln, 0, 2 + idx * lh));
    const blob = await new Promise((r) => outCanvas.toBlob(r, "image/png"));
    return {
      pngBytes: new Uint8Array(await blob.arrayBuffer()),
      heightPt: outCanvas.height / scale,
      widthPt: outCanvas.width / scale,
      lineCount: finalLines.length,
    };
  }

  function wrapPdfText(text, font, size, maxWidth) {
    const safe = toWinAnsiSafe(text);
    if (!safe) return [""];
    const words = safe.split(" ");
    const lines = [];
    let cur = words[0];
    for (let i = 1; i < words.length; i++) {
      const cand = cur + " " + words[i];
      if (font.widthOfTextAtSize(cand, size) <= maxWidth) cur = cand;
      else {
        lines.push(cur);
        cur = words[i];
      }
    }
    lines.push(cur);
    return lines;
  }

  // -------------------- Fast Projection-Profile Auto-Deskew --------------------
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
    const x0 = Math.floor(sw * 0.08);
    const x1 = Math.ceil(sw * 0.92);
    const y0 = Math.floor(sh * 0.08);
    const y1 = Math.ceil(sh * 0.92);

    let lumSum = 0;
    let lumCount = 0;
    for (let y = y0; y < y1; y += 2) {
      for (let x = x0; x < x1; x += 2) {
        const idx = (y * sw + x) * 4;
        lumSum += 0.299 * data[idx] + 0.587 * data[idx + 1] + 0.114 * data[idx + 2];
        lumCount++;
      }
    }
    const thresh = Math.max(70, Math.min(200, (lumCount ? lumSum / lumCount : 240) * 0.78));

    const rawPts = [];
    const cx = sw * 0.5;
    const cy = sh * 0.5;
    for (let y = y0; y < y1; y++) {
      for (let x = x0; x < x1; x++) {
        const idx = (y * sw + x) * 4;
        if (0.299 * data[idx] + 0.587 * data[idx + 1] + 0.114 * data[idx + 2] < thresh) {
          rawPts.push(x - cx, y - cy);
        }
      }
    }
    const totalInk = rawPts.length / 2;
    if (totalInk < 100) return 0;

    const stride = Math.max(1, Math.floor(totalInk / 2500));
    const xs = [];
    const ys = [];
    for (let i = 0; i < totalInk; i += stride) {
      xs.push(rawPts[i * 2]);
      ys.push(rawPts[i * 2 + 1]);
    }
    const bins = Math.ceil(Math.hypot(sw, sh)) + 4;
    const halfBins = bins >> 1;
    const hist = new Int32Array(bins);

    function scoreAngle(deg) {
      const rad = (deg * Math.PI) / 180;
      const s = Math.sin(rad);
      const c = Math.cos(rad);
      hist.fill(0);
      for (let i = 0; i < xs.length; i++) {
        const yr = Math.round(xs[i] * s + ys[i] * c) + halfBins;
        if (yr >= 0 && yr < bins) hist[yr]++;
      }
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
    return bestAngle !== 0 && bestScore > baseline * 1.12 ? Math.round(bestAngle * 10) / 10 : 0;
  }

  function renderProcessedCanvas(srcDrawable, srcW, srcH, angleDeg, redactions, maxDim) {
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
    ctx.save();
    ctx.translate(cw / 2, ch / 2);
    ctx.rotate((angleDeg * Math.PI) / 180);
    ctx.drawImage(srcDrawable, -dw / 2, -dh / 2, dw, dh);
    ctx.restore();

    // Permanently flatten redaction boxes in final visual normalized coords
    if (Array.isArray(redactions) && redactions.length) {
      ctx.fillStyle = "#000000";
      redactions.forEach((b) => {
        ctx.fillRect(b.x * cw, b.y * ch, b.w * cw, b.h * ch);
      });
    }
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
      const canvas = renderProcessedCanvas(img, img.naturalWidth, img.naturalHeight, 0, null, 2400);
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.88));
      if (!blob) throw new Error("Canvas image encoding failed.");
      const bytes = new Uint8Array(await blob.arrayBuffer());
      const aiCanvas = renderProcessedCanvas(img, img.naturalWidth, img.naturalHeight, 0, null, SMART_THUMB_WIDTH);
      return { bytes, aiBase64: aiCanvas.toDataURL("image/jpeg", 0.62), deskewAngle: detectDeskewAngleFromCanvas(aiCanvas) };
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
        return { bookmarks: [], ai_used: false, lastLabel, rateLimited: true, notice: `Rate limit reached; wait ${ra}s and click Resume AI Scan.` };
      }
      if (res.status === 502 || res.status === 503 || res.status === 504) {
        return { bookmarks: [], ai_used: false, lastLabel, networkError: true, notice: `AI server is waking up (HTTP ${res.status}). Click Resume AI Scan.` };
      }
      if (!res.ok) return { bookmarks: [], ai_used: false, lastLabel, notice: `AI server returned HTTP ${res.status}.` };
      return await res.json();
    } catch (err) {
      return {
        bookmarks: [],
        ai_used: false,
        lastLabel,
        networkError: true,
        notice: err && err.name === "AbortError" ? "AI server timed out after 90s (Render may still be waking up). Click Resume AI Scan." : "Could not reach AI Vision endpoint right now.",
      };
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
      const dict = {
        Title: PDFHexString.fromText(bm.title.trim()),
        Parent: outlineRef,
        Dest: context.obj([pages[bm.pageIndex].ref, PDFName.of("Fit")]),
      };
      if (idx > 0) dict.Prev = itemRefs[idx - 1];
      if (idx < valid.length - 1) dict.Next = itemRefs[idx + 1];
      context.assign(itemRefs[idx], context.obj(dict));
    });
    context.assign(outlineRef, context.obj({ Type: PDFName.of("Outlines"), First: itemRefs[0], Last: itemRefs[itemRefs.length - 1], Count: valid.length }));
    pdfDoc.catalog.set(PDFName.of("Outlines"), outlineRef);
    pdfDoc.catalog.set(PDFName.of("PageMode"), PDFName.of("UseOutlines"));
  }

  function waitForPdfLibs(attemptsLeft) {
    if (window.PDFLib && window.pdfjsLib) {
      mountInstantDesk();
      return;
    }
    if (attemptsLeft <= 0) {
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
    window.pdfjsLib.GlobalWorkerOptions.workerSrc = "https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js";

    const panel = document.getElementById("step1Section");
    if (!panel || panel.dataset.instantMounted === "1") return;
    panel.dataset.instantMounted = "1";

    let filesList = [];
    let pagesList = [];
    let customBookmarks = [];
    let pagesDirty = false;
    let dragFromIdx = null;
    let thumbObserver = null;
    let renderQueue = [];
    let activeRenders = 0;
    const MAX_CONCURRENT_RENDERS = 2;
    let editingPageUid = null;
    let redactingPageUid = null;
    let tempRedactBoxes = [];
    let redactBgCanvas = null;
    let isScanning = false;
    let isExporting = false;
    let dlResetTimer = null;
    let scanEpoch = 0;
    let resumeState = null; // { startFileIdx, startPageIdx, lastLabel }
    let lastCompliance = null;
    let lastFilingMeta = null;
    let lastEfilingMetadata = null;
    let lastCaseChecklist = null;
    let pendingRemoveUids = new Set();
    let pendingRotateMap = {};
    let selectedPageUid = null;
    let activeFetchController = null;
    let exportCancelled = false;
    let undoStack = [];
    let redoStack = [];
    const MAX_UNDO = 20;

    function snapshotDeskState() {
      return {
        files: filesList.slice(),
        pages: pagesList.map((p) => ({
          ...p,
          redactions: Array.isArray(p.redactions) ? p.redactions.map((r) => ({ ...r })) : [],
        })),
        customBookmarks: customBookmarks.map((b) => ({ ...b })),
        pagesDirty,
        selectedPageUid,
      };
    }

    function pushUndoSnapshot(label) {
      undoStack.push({ label: label || "Edit", snap: snapshotDeskState() });
      if (undoStack.length > MAX_UNDO) undoStack.shift();
      redoStack = [];
    }

    function restoreDeskState(snap) {
      if (!snap) return;
      filesList = snap.files.slice();
      pagesList = snap.pages.map((p) => ({
        ...p,
        redactions: Array.isArray(p.redactions) ? p.redactions.map((r) => ({ ...r })) : [],
      }));
      customBookmarks = snap.customBookmarks.map((b) => ({ ...b }));
      pagesDirty = Boolean(snap.pagesDirty);
      selectedPageUid = snap.selectedPageUid || (pagesList[0] ? pagesList[0].uid : null);
      renderFileList();
      if (!$("emPreviewWrap").classList.contains("hidden") || pagesList.length) {
        if (pagesList.length) $("emPreviewWrap").classList.remove("hidden");
        renderPageGrid();
      }
    }

    function performUndo() {
      if (!undoStack.length) {
        if (window.eMunshiToast) window.eMunshiToast("Nothing to undo.", { type: "info", durationMs: 2000 });
        return false;
      }
      const entry = undoStack.pop();
      redoStack.push({ label: entry.label, snap: snapshotDeskState() });
      restoreDeskState(entry.snap);
      if (window.eMunshiToast) window.eMunshiToast(`Undid: ${entry.label}`, { type: "ok", durationMs: 2400 });
      return true;
    }

    function performRedo() {
      if (!redoStack.length) {
        if (window.eMunshiToast) window.eMunshiToast("Nothing to redo.", { type: "info", durationMs: 2000 });
        return false;
      }
      const entry = redoStack.pop();
      undoStack.push({ label: entry.label, snap: snapshotDeskState() });
      restoreDeskState(entry.snap);
      if (window.eMunshiToast) window.eMunshiToast(`Redid: ${entry.label}`, { type: "ok", durationMs: 2400 });
      return true;
    }

    function cancelActiveOperation() {
      let didCancel = false;
      if (activeFetchController) {
        try { activeFetchController.abort(); } catch (_) {}
        activeFetchController = null;
        didCancel = true;
      }
      if (isScanning) {
        scanEpoch++;
        isScanning = false;
        setProgress("", 0, 0);
        if ($("emDeepScanBtn")) $("emDeepScanBtn").disabled = filesList.length === 0;
        didCancel = true;
      }
      if (isExporting) {
        exportCancelled = true;
        didCancel = true;
      }
      if (didCancel) {
        hideDownloadProgress();
        setDownloadBtnState("idle", "");
        setStatus("Cancelled active operation.", "info");
        if (window.eMunshiToast) window.eMunshiToast("Cancelled active upload / processing.", { type: "info", durationMs: 2600 });
      }
      return didCancel;
    }

    function renderShell() {
      const curPreset = ($("presetId") && $("presetId").value) || "district";
      panel.innerHTML = `
        <div class="em-instant">
          <div class="em-header">
            <span class="em-badge-fast" id="emBadgeTxt">${escHtml(L("badge"))}</span>
            <h1 class="page-title" id="emTitleTxt">${escHtml(L("title"))}</h1>
            <p class="page-desc" id="emDescTxt">${escHtml(L("desc"))}</p>
          </div>

          <div class="em-preset-bar">
            <div class="em-preset-left">
              <label for="emPresetSelect" class="field-label-sm" id="emPresetLbl">${escHtml(L("presetLbl"))}</label>
              <select id="emPresetSelect" class="select-input select-sm" style="width:auto;min-width:220px;">
                ${Object.entries(PRESETS).map(([k, v]) => `<option value="${k}" ${k === curPreset ? "selected" : ""}>${escHtml(window.eMunshiLang === "hi" ? v.labelHi : v.labelEn)}</option>`).join("")}
              </select>
            </div>
            <span id="emSizePill" class="em-size-pill">0 KB / 20 MB</span>
          </div>
          <div class="em-preset-meta" id="emPresetMeta">Margins: 0.9" left · 0.65" top/bot · Compression: Balanced · Bookmarks: Index + Pleadings + Annexures</div>

          <div id="emDrop" class="em-drop" role="button" tabindex="0" aria-label="Select PDFs or images">
            <div class="em-drop-icon" aria-hidden="true">📄</div>
            <div class="em-drop-title" id="emDropTitle">${escHtml(L("dropTitle"))}</div>
            <div class="em-drop-sub" id="emDropSub">${escHtml(L("dropSub"))}</div>
            <input id="emFileInput" type="file" multiple accept="application/pdf,image/jpeg,image/png,image/webp,.pdf,.jpg,.jpeg,.png,.webp" hidden />
            <div class="em-drop-btns">
              <button id="emSelectBtn" class="btn btn-primary" type="button">${escHtml(L("selectBtn"))}</button>
              <button id="emClearBtn" class="btn btn-secondary hidden" type="button">${escHtml(L("clearBtn"))}</button>
            </div>
          </div>

          <div id="emStatus" class="em-status hidden" role="status" aria-live="polite"></div>

          <div id="emProgressWrap" class="em-progress-wrap hidden" aria-live="polite">
            <div class="em-progress-label">
              <span id="emProgressText">Scanning pages…</span>
              <div class="em-prog-right">
                <span id="emProgressPct">0%</span>
                <button type="button" class="btn btn-ghost btn-xs em-cancel-btn" id="emCancelScanBtn" aria-label="Cancel processing">Cancel (×)</button>
              </div>
            </div>
            <div class="em-progress-track"><div id="emProgressFill" class="em-progress-fill"></div></div>
          </div>

          <div id="emFileEmpty" class="empty-state">
            <div class="empty-title" id="emEmptyTitle">${escHtml(L("emptyTitle"))}</div>
            <div class="empty-sub" id="emEmptySub">${escHtml(L("emptySub"))}</div>
            <button type="button" class="btn btn-primary btn-sm" id="emEmptyCtaBtn" style="margin-top:10px;">+ Select PDFs / Scans</button>
          </div>

          <div id="emFileListWrap" class="em-section hidden">
            <div class="em-section-head">
              <strong id="emFileCount">0 files selected</strong>
              <div class="em-head-actions">
                <button id="emResumeScanBtn" class="btn btn-secondary btn-sm hidden" type="button">${escHtml(L("resumeBtn"))}</button>
                <button id="emDeepScanBtn" class="btn btn-secondary btn-sm" type="button">${escHtml(L("scanBtn"))}</button>
              </div>
            </div>
            <div id="emFileList" class="em-file-list"></div>
          </div>

          <div class="em-opts">
            <label class="toggle-card em-opt-featured">
              <input id="emOptAutoSort" type="checkbox" checked />
              <div>
                <div class="toggle-title" id="emOptAutoSortTitle">${escHtml(L("optAutoSortTitle"))}</div>
                <div class="toggle-sub" id="emOptAutoSortSub">${escHtml(L("optAutoSortSub"))}</div>
              </div>
            </label>
            <label class="toggle-card">
              <input id="emOptBookmarks" type="checkbox" checked />
              <div><div class="toggle-title" id="emOptBmTitle">${escHtml(L("optBmTitle"))}</div><div class="toggle-sub" id="emOptBmSub">${escHtml(L("optBmSub"))}</div></div>
            </label>
            <label class="toggle-card">
              <input id="emOptDeskew" type="checkbox" checked />
              <div><div class="toggle-title" id="emOptDeskewTitle">${escHtml(L("optDeskewTitle"))}</div><div class="toggle-sub" id="emOptDeskewSub">${escHtml(L("optDeskewSub"))}</div></div>
            </label>
            <label class="toggle-card">
              <input id="emOptPageNum" type="checkbox" />
              <div><div class="toggle-title" id="emOptPgTitle">${escHtml(L("optPageNumTitle"))}</div><div class="toggle-sub" id="emOptPgSub">${escHtml(L("optPageNumSub"))}</div></div>
            </label>
            <label class="toggle-card">
              <input id="emOptIndex" type="checkbox" />
              <div><div class="toggle-title" id="emOptIdxTitle">${escHtml(L("optIndexTitle"))}</div><div class="toggle-sub" id="emOptIdxSub">${escHtml(L("optIndexSub"))}</div></div>
            </label>
            <label class="toggle-card">
              <input id="emOptSkipIndex" type="checkbox" checked />
              <div><div class="toggle-title" id="emOptSkipTitle">${escHtml(L("optSkipIdxTitle"))}</div><div class="toggle-sub" id="emOptSkipSub">${escHtml(L("optSkipIdxSub"))}</div></div>
            </label>
            <label class="toggle-card">
              <input id="emOptCompress" type="checkbox" />
              <div><div class="toggle-title" id="emOptCompressTitle">Compress to fit court limit (20 MB)</div><div class="toggle-sub">Shrinks heavy scan images while keeping text readable</div></div>
            </label>
            <label class="toggle-card">
              <input id="emOptSmartSplit" type="checkbox" checked />
              <div><div class="toggle-title">Auto-Split by Size (Keep Annexures Intact)</div><div class="toggle-sub">Splits large bundles cleanly between annexures, never mid-way</div></div>
            </label>
            <label class="toggle-card">
              <input id="emOptOcr" type="checkbox" />
              <div><div class="toggle-title" id="emOptOcrTitle">Make PDF Searchable (OCR)</div><div class="toggle-sub">English + Hindi (Devanagari) with graceful fallback</div></div>
            </label>
            <label class="toggle-card">
              <input id="emOptStampAnnex" type="checkbox" />
              <div><div class="toggle-title">Stamp All Annexures</div><div class="toggle-sub">Sequential top-right stamp on each annexure start page</div></div>
            </label>
            <label class="toggle-card">
              <input id="emOptTrueCopy" type="checkbox" />
              <div><div class="toggle-title">Stamp &lsquo;TRUE COPY&rsquo; on Annexures</div><div class="toggle-sub">Applies only on Annexure pages, never Core Pleadings</div></div>
            </label>
            <label class="toggle-card">
              <input id="emOptFillPlaceDate" type="checkbox" />
              <div><div class="toggle-title">Auto-Fill Place &amp; Today&rsquo;s Date</div><div class="toggle-sub">Fills Place &amp; DD/MM/YYYY on generated Index footer</div></div>
            </label>
          </div>

          <div class="em-extra-controls">
            <label class="field-hint" for="emAnnexPrefix">Annexure Prefix:</label>
            <select id="emAnnexPrefix" class="select-input select-sm" style="width:auto;">
              <option value="P">ANNEXURE P-1, P-2…</option>
              <option value="R">ANNEXURE R-1, R-2…</option>
              <option value="C">ANNEXURE C-1, C-2…</option>
              <option value="A">Keep Index Labels</option>
            </select>
            <select id="emTrueCopyStyle" class="select-input select-sm" style="width:auto;" title="TRUE COPY stamp style">
              <option value="corner">TRUE COPY: Corner</option>
              <option value="diagonal">TRUE COPY: Diagonal</option>
            </select>
            <select id="emOcrLang" class="select-input select-sm" style="width:auto;" title="OCR language mode">
              <option value="eng+hin">OCR: Eng + हिंदी</option>
              <option value="eng">OCR: English only</option>
            </select>
            <input id="emBatesPrefix" class="text-input text-sm em-bates-input" type="text" maxlength="12" placeholder="Bates Prefix (e.g., P-, ARB-)" title="Leave blank for standard Page X of M" />
            <input id="emIndexPlace" class="text-input text-sm em-place-input" type="text" maxlength="40" value="Delhi" placeholder="Index Place" title="Place for generated Index footer" />
            <button type="button" class="btn btn-secondary btn-sm" id="emStampPreviewBtn" title="Apply sequential annexure stamps inside Preview">Stamp Preview Annexures</button>
            <input id="emCaseHeader" class="text-input text-sm em-case-header-input" type="text" maxlength="64" placeholder="Optional Case No. Header (e.g., CS (Comm) 124/2026)" />
          </div>

          <div class="em-power-toolbar">
            <div class="em-comp-slider-wrap">
              <label for="emCompTargetSlider" class="field-hint"><strong>Target Size:</strong> <span id="emCompTargetVal">20 MB</span></label>
              <input id="emCompTargetSlider" type="range" min="5" max="25" step="1" value="20" class="em-comp-slider" aria-label="Target compression size in MB" />
              <button type="button" class="chip-btn" id="emFit20Btn">Fit &lt; 20 MB</button>
              <button type="button" class="chip-btn" id="emFit10Btn">Fit &lt; 10 MB</button>
            </div>
            <div class="em-tool-btns">
              <button type="button" class="btn btn-secondary btn-sm" id="emFixAllRotBtn" title="Auto-fix mixed portrait/landscape scan rotations">↻ Fix All Rotations</button>
              <button type="button" class="btn btn-secondary btn-sm" id="emCleanDupBlankBtn" title="Scan & highlight blank/duplicate pages locally">🧹 Blanks &amp; Dupes</button>
              <button type="button" class="btn btn-secondary btn-sm" id="emCompareBtn" title="Before/After deskew & compression slider">⇄ Before / After</button>
              <div class="ux-popover-anchor">
                <button type="button" class="btn btn-secondary btn-sm" id="emChamberStampBtn" title="Custom Chamber Stamp saved in localStorage">🏛 Chamber Stamp</button>
                <div id="emChamberPopover" class="origin-popover hidden" role="dialog" aria-label="Custom Chamber Stamp Presets">
                  <div class="ux-pop-title">Chamber Stamp / Watermark (Local)</div>
                  <label class="field-hint" for="emChEnrol">Enrolment No.</label>
                  <input id="emChEnrol" class="text-input text-sm" type="text" placeholder="e.g., D/1234/2020" />
                  <label class="field-hint" for="emChAddr" style="margin-top:6px;display:block;">Chamber Address</label>
                  <input id="emChAddr" class="text-input text-sm" type="text" placeholder="e.g., Chamber 210, Karkardooma Courts" />
                  <label class="field-hint" for="emChText" style="margin-top:6px;display:block;">Stamp Text</label>
                  <input id="emChText" class="text-input text-sm" type="text" placeholder="TRUE COPY / SELF-ATTESTED" />
                  <label class="ux-pop-check"><input id="emChEnable" type="checkbox" /> <span>Apply on exported local PDFs</span></label>
                  <div class="ux-pop-actions">
                    <button type="button" class="btn btn-secondary btn-xs" id="emChClose">Close</button>
                    <button type="button" class="btn btn-primary btn-xs" id="emChSave">Save Preset</button>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div id="emLocalCleanBar" class="em-clean-bar hidden" aria-live="polite">
            <span id="emLocalCleanMsg"></span>
            <button type="button" class="btn btn-secondary btn-xs" id="emRemoveAllFlaggedBtn">Remove All</button>
          </div>

          <div class="em-quick-bundle-bar">
            <label class="field-hint" for="emQuickBundleSelect"><strong>Quick Bundle Check:</strong></label>
            <select id="emQuickBundleSelect" class="select-input select-sm" style="width:auto;min-width:190px;">
              <option value="">Auto-Detect Case Type</option>
              ${Object.entries(CASE_PROFILES).map(([id, prof]) => `<option value="${id}">${escHtml(prof.label)}</option>`).join("")}
            </select>
            <span id="emDetectedProfilePill" class="em-size-pill hidden"></span>
          </div>
          <div id="emChecklistPanel" class="em-checklist-panel hidden" aria-live="polite"></div>

          <div class="em-primary-actions">
            <button id="emPreviewBtn" class="btn btn-secondary btn-lg" type="button" disabled>${escHtml(L("previewBtn"))}</button>
            <button id="emDownloadBtn" class="btn btn-primary btn-lg" type="button" disabled>${escHtml(L("downloadBtn"))}</button>
            <button id="emAutoFillBtn" class="btn btn-secondary btn-lg" type="button">⚡ File on e-Courts (Auto-Fill)</button>
            <button id="emOpenKitBtn" class="btn btn-secondary btn-lg" type="button">${window.eMunshiLang === "hi" ? "📋 ई-फाइलिंग रेडी किट →" : "📋 e-Filing Ready Kit →"}</button>
          </div>
          <div id="emDownloadHint" class="em-dl-hint hidden" role="status" aria-live="polite"></div>
          <div id="emDlProgressWrap" class="em-dl-progress-wrap hidden" role="status" aria-live="polite">
            <div class="em-dl-progress-meta">
              <span id="emDlProgressLabel">Downloading…</span>
              <div class="em-prog-right">
                <span id="emDlProgressStats">0%</span>
                <button type="button" class="btn btn-ghost btn-xs em-cancel-btn" id="emCancelProcBtn" aria-label="Cancel upload or processing">Cancel (×)</button>
              </div>
            </div>
            <div class="em-dl-progress-track">
              <div id="emDlProgressFill" class="em-dl-progress-fill"></div>
            </div>
          </div>

          <div id="emSummaryCard" class="em-summary-card hidden" aria-live="polite">
            <div class="em-summary-head">
              <strong>✓ Processing Complete</strong>
              <span class="ek-size-badge ok" id="emSumFileBadge">PDF Ready</span>
            </div>
            <div class="em-summary-metrics">
              <div class="em-sum-stat"><span class="em-sum-num" id="emSumPages">0</span><span class="em-sum-lbl">Pages Merged</span></div>
              <div class="em-sum-stat"><span class="em-sum-num" id="emSumSaved">0%</span><span class="em-sum-lbl">Size Reduced</span></div>
              <div class="em-sum-stat"><span class="em-sum-num" id="emSumBms">0</span><span class="em-sum-lbl">Bookmarks Synced</span></div>
            </div>
            <div class="em-summary-foot">
              <span id="emSumFilename" class="field-hint"></span>
              <a class="footer-link" href="mailto:premkumarmishra.legal@gmail.com?subject=eMunshi%20Feedback">Spot a bug? Send quick email feedback →</a>
            </div>
          </div>

          <div id="emCompliancePanel" class="em-preflight-panel hidden" aria-live="polite">
            <div class="em-preflight-head">
              <div class="em-pf-title-group">
                <strong>Filing Ready Check (e-Filing 3.0)</strong>
                <span class="em-score-pill" id="emReadinessScore">—/100</span>
              </div>
              <div class="em-pf-head-right">
                <button type="button" class="btn btn-secondary btn-xs" id="emCopyIndexTextBtn">Copy Index as Text</button>
                <span class="ek-size-badge ok" id="emComplianceBadge">Checked</span>
              </div>
            </div>
            <div id="emComplianceList" class="em-preflight-list"></div>
          </div>

          <details id="emQuickCopyBox" class="em-quick-copy hidden">
            <summary>e-Filing 3.0 Quick Copy (Memo of Parties &amp; Cover Helper)</summary>
            <div class="em-qc-grid">
              <div class="em-qc-field"><div class="em-qc-main"><label for="emQcCaseTitle">Case Title</label><input id="emQcCaseTitle" class="text-input text-sm" type="text" readonly /></div><button type="button" class="btn btn-secondary btn-sm em-qc-copy" data-qc-target="emQcCaseTitle">Copy</button></div>
              <div class="em-qc-field"><div class="em-qc-main"><label for="emQcPet">Petitioner / Complainant</label><input id="emQcPet" class="text-input text-sm" type="text" readonly /></div><button type="button" class="btn btn-secondary btn-sm em-qc-copy" data-qc-target="emQcPet">Copy</button></div>
              <div class="em-qc-field"><div class="em-qc-main"><label for="emQcRes">Respondent / Opposite Party</label><input id="emQcRes" class="text-input text-sm" type="text" readonly /></div><button type="button" class="btn btn-secondary btn-sm em-qc-copy" data-qc-target="emQcRes">Copy</button></div>
              <div class="em-qc-field"><div class="em-qc-main"><label for="emQcCourt">Court / Tribunal Name</label><input id="emQcCourt" class="text-input text-sm" type="text" readonly /></div><button type="button" class="btn btn-secondary btn-sm em-qc-copy" data-qc-target="emQcCourt">Copy</button></div>
              <div class="em-qc-field"><div class="em-qc-main"><label for="emQcDate">Filing / Doc Date</label><input id="emQcDate" class="text-input text-sm" type="text" readonly /></div><button type="button" class="btn btn-secondary btn-sm em-qc-copy" data-qc-target="emQcDate">Copy</button></div>
              <div class="em-qc-field"><div class="em-qc-main"><label for="emQcFile">Smart Output Filename</label><input id="emQcFile" class="text-input text-sm" type="text" readonly /></div><button type="button" class="btn btn-secondary btn-sm em-qc-copy" data-qc-target="emQcFile">Copy</button></div>
            </div>
          </details>

          <div id="emSortReport" class="em-sort-report hidden" aria-live="polite">
            <div class="em-sort-report-head">
              <strong id="emSortReportTitle">Auto-Sort &amp; Index Summary</strong>
              <span class="ek-size-badge ok" id="emSortModeBadge">Mode</span>
            </div>
            <div id="emSortWarnings"></div>
            <div class="table-wrap" style="margin-top:8px;">
              <table class="clean-table">
                <thead>
                  <tr>
                    <th style="width:90px;">Pages</th>
                    <th style="width:140px;">Role</th>
                    <th>Particulars / Document</th>
                    <th style="width:120px;">Annexure</th>
                  </tr>
                </thead>
                <tbody id="emSortItemsBody"></tbody>
              </table>
            </div>
          </div>

          <div id="emBookmarksWrap" class="em-section em-bm-panel hidden">
            <div class="em-section-head">
              <div>
                <h3 class="em-subtitle" id="emBmMgrTitle">${escHtml(L("bmMgrTitle"))}</h3>
                <p class="field-hint" id="emBmMgrSub">${escHtml(L("bmMgrSub"))}</p>
              </div>
              <button id="emAddBmBtn" class="btn btn-secondary btn-sm" type="button">${escHtml(L("addBmBtn"))}</button>
            </div>
            <div id="emBmAddRow" class="em-bm-add-row hidden">
              <input id="emNewBmTitle" class="text-input text-sm" type="text" placeholder="Bookmark title (e.g., Annexure P-1)" />
              <input id="emNewBmPage" class="text-input text-sm em-num-input" type="number" min="1" value="1" placeholder="Page" />
              <button id="emSaveNewBm" class="btn btn-primary btn-sm" type="button">Add</button>
              <button id="emCancelNewBm" class="btn btn-ghost btn-sm" type="button">Cancel</button>
            </div>
            <div id="emBmList" class="em-bm-list"></div>
          </div>

          <div id="emPreviewWrap" class="em-section hidden">
            <div class="divider"></div>
            <div class="em-section-head">
              <div>
                <h2 class="section-title"><span id="emPreviewTitle">${escHtml(L("previewTitle"))}</span> (<span id="emTotalPages">0</span>)</h2>
                <p class="field-hint" id="emPreviewSub">${escHtml(L("previewSub"))}</p>
              </div>
              <div class="inline-actions" style="margin:0;">
                <button id="emAutoFillBtn2" class="btn btn-secondary" type="button">⚡ Auto-Fill e-Courts</button>
                <button id="emOpenKitBtn2" class="btn btn-secondary" type="button">${window.eMunshiLang === "hi" ? "📋 रेडी किट →" : "📋 Ready Kit →"}</button>
                <button id="emDownloadBtn2" class="btn btn-primary" type="button">${escHtml(L("downloadBtn2"))}</button>
              </div>
            </div>
            <div id="emPageEmpty" class="empty-state hidden">
              <div class="empty-title" id="emEmptyPagesTitle">${escHtml(L("emptyPagesTitle"))}</div>
              <div class="empty-sub" id="emEmptyPagesSub">${escHtml(L("emptyPagesSub"))}</div>
            </div>
            <div id="emPageGrid" class="em-grid"></div>
          </div>

          <div class="pricing-bar"><span data-i18n="pricingBar">${window.eMunshiLang === "hi" ? "निःशुल्क लॉन्च बीटा — ज़ीरो स्टोरेज, असीमित ट्रायल" : "Free Launch Beta — Zero Storage, Unlimited Trial"}</span></div>
        </div>

        <!-- Inline Bookmark & Annexure Stamp Modal -->
        <div id="emBmModal" class="modal hidden" role="dialog" aria-modal="true">
          <div class="modal-backdrop" id="emBmModalBackdrop"></div>
          <div class="modal-dialog em-modal-sm">
            <div class="modal-header">
              <h3 id="emBmModalTitle">Page Bookmark &amp; Annexure</h3>
              <button type="button" class="btn btn-ghost btn-sm" id="emBmModalClose" aria-label="Close">✕</button>
            </div>
            <div class="em-modal-body">
              <label class="field-label" for="emBmModalInput">Bookmark Title (blank to remove)</label>
              <input id="emBmModalInput" class="text-input" type="text" placeholder="e.g., Copy of FIR" />
              <label class="field-label" for="emAnnexModalInput" style="margin-top:8px;">Annexure Stamp (Optional)</label>
              <input id="emAnnexModalInput" class="text-input" type="text" placeholder="e.g., ANNEXURE P-1" />
            </div>
            <div class="modal-footer">
              <button type="button" class="btn btn-ghost btn-sm" id="emBmModalRemove">${escHtml(L("bmModalRemove"))}</button>
              <div class="modal-footer-btns">
                <button type="button" class="btn btn-secondary btn-sm" id="emBmModalCancel">${escHtml(L("bmModalCancel"))}</button>
                <button type="button" class="btn btn-primary btn-sm" id="emBmModalSave">${escHtml(L("bmModalSave"))}</button>
              </div>
            </div>
          </div>
        </div>

        <!-- e-Filing Data Review & Auto-Fill Modal -->
        <div id="emAutoFillModal" class="modal hidden" role="dialog" aria-modal="true" aria-labelledby="emAfModalTitle">
          <div class="modal-backdrop" id="emAfModalBackdrop"></div>
          <div class="modal-dialog em-modal-lg em-af-dialog">
            <div class="modal-header">
              <div>
                <h3 id="emAfModalTitle">⚡ e-Filing Data Review &amp; Auto-Fill</h3>
                <p class="field-hint" id="emAfModalSub">Review or edit extracted details before copying to filing.ecourts.gov.in/pdedev/. Zero data stored.</p>
              </div>
              <button type="button" class="btn btn-ghost btn-sm" id="emAfModalClose" aria-label="Close">✕</button>
            </div>
            <div class="em-af-body" id="emAfFieldsWrap">
              <div class="em-af-notice hidden" id="emAfHintNote"></div>
              <div class="em-af-grid">
                ${[
                  ["petitioner_name", "Petitioner / Complainant Name", "text"],
                  ["respondent_name", "Respondent / Accused Name", "text"],
                  ["petitioner_address", "Petitioner Address", "text"],
                  ["respondent_address", "Respondent Address", "text"],
                  ["petitioner_mobile", "Petitioner Mobile", "text"],
                  ["petitioner_email", "Petitioner Email", "text"],
                  ["court_name", "Court / Tribunal Name", "text"],
                  ["case_type", "Case Type", "text"],
                  ["acts_sections", "Acts & Sections", "text"],
                  ["subject", "Subject / Brief Cause of Action", "text"],
                  ["prayer_summary", "Prayer Summary", "textarea"],
                  ["advocate_name", "Advocate Name", "text"],
                  ["advocate_mobile", "Advocate Mobile", "text"],
                  ["advocate_email", "Advocate Email", "text"],
                  ["enrollment_no", "Bar Enrollment No.", "text"],
                ].map(([key, label, kind]) => `
                  <div class="em-af-field${kind === "textarea" ? " full" : ""}">
                    <label class="field-label" for="emAf_${key}">${escHtml(label)}</label>
                    <div class="em-af-row">
                      ${kind === "textarea"
                        ? `<textarea id="emAf_${key}" class="text-input text-sm" rows="2" data-af-key="${key}"></textarea>`
                        : `<input id="emAf_${key}" class="text-input text-sm" type="text" data-af-key="${key}" />`}
                      <button type="button" class="btn btn-secondary btn-sm em-af-copy" data-af-copy="emAf_${key}">Copy</button>
                    </div>
                  </div>
                `).join("")}
              </div>
              <div class="em-af-ext-note">
                Want 1-click auto-fill inside e-Courts?
                <button type="button" class="footer-link-btn" id="emAfExtHelpToggle">Install the free eMunshi Chrome Extension.</button>
                <div id="emAfExtHelp" class="em-af-ext-help hidden">
                  <strong>3-step setup (Manifest V3, zero backend):</strong>
                  1) Open <code>chrome://extensions</code> → toggle <strong>Developer mode</strong> ON.<br/>
                  2) Click <strong>Load unpacked</strong> → select the <code>extension/</code> folder inside eMunshi.<br/>
                  3) After logging in to <code>filing.ecourts.gov.in/pdedev/</code>, click <strong>⚡ eMunshi Auto-Fill</strong> at the bottom-right.
                </div>
              </div>
            </div>
            <div class="modal-footer">
              <button type="button" class="btn btn-secondary btn-sm" id="emAfModalCancel">Close</button>
              <button type="button" class="btn btn-primary btn-sm" id="emAfCopyAndOpen">Copy Payload &amp; Open e-Filing 3.0 ↗</button>
            </div>
          </div>
        </div>

        <!-- Permanent Client-Side Redaction Modal -->
        <div id="emRedactModal" class="modal hidden" role="dialog" aria-modal="true">
          <div class="modal-backdrop" id="emRedactBackdrop"></div>
          <div class="modal-dialog em-modal-lg">
            <div class="modal-header">
              <div>
                <h3 id="emRedactTitle">${escHtml(L("redactTitle"))}</h3>
                <p class="field-hint" id="emRedactHint">${escHtml(L("redactHint"))}</p>
              </div>
              <button type="button" class="btn btn-ghost btn-sm" id="emRedactClose" aria-label="Close">✕</button>
            </div>
            <div class="em-redact-canvas-wrap">
              <canvas id="emRedactCanvas" class="em-redact-canvas"></canvas>
            </div>
            <div class="modal-footer">
              <span class="field-hint" id="emRedactCount">0 boxes</span>
              <div class="modal-footer-btns">
                <button type="button" class="btn btn-ghost btn-sm" id="emRedactUndo">${escHtml(L("redactUndo"))}</button>
                <button type="button" class="btn btn-ghost btn-sm" id="emRedactClear">${escHtml(L("redactClear"))}</button>
                <button type="button" class="btn btn-primary btn-sm" id="emRedactSave">${escHtml(L("redactSave"))}</button>
              </div>
            </div>
          </div>
        </div>
      `;
    }

    const $ = (id) => panel.querySelector("#" + id);
    renderShell();

    function applyInstantLanguage() {
      const setTxt = (id, key) => { const el = $(id); if (el) el.textContent = L(key); };
      setTxt("emBadgeTxt", "badge");
      setTxt("emTitleTxt", "title");
      setTxt("emDescTxt", "desc");
      setTxt("emPresetLbl", "presetLbl");
      setTxt("emDropTitle", "dropTitle");
      setTxt("emDropSub", "dropSub");
      setTxt("emSelectBtn", "selectBtn");
      setTxt("emClearBtn", "clearBtn");
      setTxt("emEmptyTitle", "emptyTitle");
      setTxt("emEmptySub", "emptySub");
      setTxt("emDeepScanBtn", "scanBtn");
      setTxt("emResumeScanBtn", "resumeBtn");
      setTxt("emOptAutoSortTitle", "optAutoSortTitle");
      setTxt("emOptAutoSortSub", "optAutoSortSub");
      setTxt("emOptBmTitle", "optBmTitle");
      setTxt("emOptBmSub", "optBmSub");
      setTxt("emOptDeskewTitle", "optDeskewTitle");
      setTxt("emOptDeskewSub", "optDeskewSub");
      setTxt("emOptPgTitle", "optPageNumTitle");
      setTxt("emOptPgSub", "optPageNumSub");
      setTxt("emOptIdxTitle", "optIndexTitle");
      setTxt("emOptIdxSub", "optIndexSub");
      setTxt("emOptSkipTitle", "optSkipIdxTitle");
      setTxt("emOptSkipSub", "optSkipIdxSub");
      setTxt("emPreviewBtn", "previewBtn");
      setTxt("emDownloadBtn", "downloadBtn");
      setTxt("emBmMgrTitle", "bmMgrTitle");
      setTxt("emBmMgrSub", "bmMgrSub");
      setTxt("emAddBmBtn", "addBmBtn");
      setTxt("emPreviewTitle", "previewTitle");
      setTxt("emPreviewSub", "previewSub");
      setTxt("emDownloadBtn2", "downloadBtn2");
      setTxt("emEmptyPagesTitle", "emptyPagesTitle");
      setTxt("emEmptyPagesSub", "emptyPagesSub");
      setTxt("emBmModalSave", "bmModalSave");
      setTxt("emBmModalCancel", "bmModalCancel");
      setTxt("emBmModalRemove", "bmModalRemove");
      setTxt("emRedactTitle", "redactTitle");
      setTxt("emRedactHint", "redactHint");
      setTxt("emRedactUndo", "redactUndo");
      setTxt("emRedactClear", "redactClear");
      setTxt("emRedactSave", "redactSave");
      const ps = $("emPresetSelect");
      if (ps) {
        Array.from(ps.options).forEach((opt) => {
          const p = PRESETS[opt.value];
          if (p) opt.textContent = window.eMunshiLang === "hi" ? p.labelHi : p.labelEn;
        });
      }
      updateSizePill();
    }
    window.addEventListener("emunshi:langchange", applyInstantLanguage);

    function currentMaxMb() {
      const sliderVal = $("emCompTargetSlider") ? Number($("emCompTargetSlider").value) : 0;
      if (sliderVal >= 5 && sliderVal <= 25) return sliderVal;
      const pid = ($("emPresetSelect") && $("emPresetSelect").value) || "district";
      return (PRESETS[pid] && PRESETS[pid].maxMb) || 20;
    }

    function applyCourtPresetConfig(pid) {
      const p = PRESETS[pid] || PRESETS.district;
      if ($("emPresetSelect")) $("emPresetSelect").value = pid;
      if ($("emCompTargetSlider")) $("emCompTargetSlider").value = String(p.maxMb);
      if ($("emCompTargetVal")) $("emCompTargetVal").textContent = `${p.maxMb} MB`;
      if ($("emAnnexPrefix") && p.prefix) $("emAnnexPrefix").value = p.prefix;
      if ($("emOptBookmarks")) $("emOptBookmarks").checked = true;
      if ($("emPresetMeta")) {
        $("emPresetMeta").textContent = `Margins: ${p.margins} · Compression: ${p.compLevel} · Bookmarks: ${p.bmRule}`;
      }
      updateSizePill();
    }

    function updateSizePill() {
      const totalBytes = filesList.reduce((s, f) => s + (f.size || 0), 0);
      const maxMb = currentMaxMb();
      const pill = $("emSizePill");
      if (!pill) return;
      const mb = totalBytes / (1024 * 1024);
      pill.textContent = `${formatSize(totalBytes)} / ${maxMb} MB`;
      pill.classList.toggle("over", mb > maxMb);
      if (mb > maxMb) {
        pill.title = `Bundle exceeds ${maxMb} MB — enable Compress to Fit or auto-split into Volumes on download!`;
      } else {
        pill.title = `Within ${maxMb} MB court limit.`;
      }
      const compTitle = $("emOptCompressTitle");
      if (compTitle) compTitle.textContent = `Compress to fit court limit (${maxMb} MB)`;
      if (lastCompliance) renderCompliancePanel(lastCompliance);
    }

    function copyTextWithFeedback(val, btn) {
      const text = String(val || "").trim();
      if (!text) return;
      const done = () => {
        const old = btn.textContent;
        btn.textContent = "Copied ✓";
        btn.classList.add("copied");
        setTimeout(() => { btn.textContent = old || "Copy"; btn.classList.remove("copied"); }, 1500);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done).catch(() => done());
      } else {
        const ta = document.createElement("textarea");
        ta.value = text;
        document.body.appendChild(ta);
        ta.select();
        try { document.execCommand("copy"); } catch (_) {}
        ta.remove();
        done();
      }
    }

    function renderQuickCopyBox(meta) {
      const box = $("emQuickCopyBox");
      if (!box) return;
      if (!meta || (!meta.case_title && !meta.petitioner_name && !meta.respondent_name && !meta.court_name && !meta.output_filename)) {
        box.classList.add("hidden");
        return;
      }
      lastFilingMeta = meta;
      if ($("emQcCaseTitle")) $("emQcCaseTitle").value = meta.case_title || "";
      if ($("emQcPet")) $("emQcPet").value = meta.petitioner_name || "";
      if ($("emQcRes")) $("emQcRes").value = meta.respondent_name || "";
      if ($("emQcCourt")) $("emQcCourt").value = meta.court_name || "";
      if ($("emQcDate")) $("emQcDate").value = meta.filing_date || "";
      if ($("emQcFile")) $("emQcFile").value = meta.output_filename || "sorted_court_filing.pdf";
      box.classList.remove("hidden");
    }

    function renderCompliancePanel(comp) {
      const panelEl = $("emCompliancePanel");
      const listEl = $("emComplianceList");
      const badgeEl = $("emComplianceBadge");
      if (!panelEl || !listEl) return;
      if (!comp) {
        panelEl.classList.add("hidden");
        return;
      }
      lastCompliance = comp;
      const maxMb = currentMaxMb();
      const sizeMb = Number(comp.total_upload_mb || 0);
      const rows = [];
      let warnCount = 0;

      // 1. File size vs selected court preset
      if (sizeMb > maxMb) {
        warnCount++;
        rows.push(`<div class="em-pf-row warn"><span>⚠ File size ${sizeMb.toFixed(2)} MB exceeds ${maxMb} MB court limit.</span><button type="button" class="btn btn-secondary btn-xs" id="emActCompress">Compress to Fit</button></div>`);
      } else {
        rows.push(`<div class="em-pf-row ok"><span>✓ File size ${sizeMb.toFixed(2)} MB is within ${maxMb} MB court limit.</span></div>`);
      }

      // 2. Searchable text / OCR check
      const scanCnt = Number(comp.scanned_pages_count || 0);
      if (scanCnt > 0) {
        warnCount++;
        const ocrAvail = comp.ocr_engine_available ? "Tesseract ready" : "Server OCR unavailable — runs gracefully if enabled";
        rows.push(`<div class="em-pf-row warn"><span>⚠ ${scanCnt} scanned page(s) lack a searchable text layer (${escHtml(ocrAvail)}).</span><button type="button" class="btn btn-secondary btn-xs" id="emActEnableOcr">Enable OCR</button></div>`);
      } else {
        rows.push(`<div class="em-pf-row ok"><span>✓ All non-blank pages contain searchable text.</span></div>`);
      }

      // 3. Blank pages
      const blanks = (Array.isArray(comp.blank_pages) ? comp.blank_pages : []).filter((b) => !pendingRemoveUids.has(b.page_uid));
      if (blanks.length > 0) {
        warnCount++;
        const sample = blanks.slice(0, 3).map((b) => `p.${b.source_page}`).join(", ");
        rows.push(`<div class="em-pf-row warn"><span>⚠ ${blanks.length} blank page(s) detected (${escHtml(sample)}).</span><button type="button" class="btn btn-secondary btn-xs" id="emActRemoveBlanks">Remove Blank Pages</button></div>`);
      } else {
        rows.push(`<div class="em-pf-row ok"><span>✓ No blank pages queued.</span></div>`);
      }

      // 4. Suspected rotated / landscape pages
      const rots = (Array.isArray(comp.rotated_suspect_pages) ? comp.rotated_suspect_pages : []).filter((r) => !(r.page_uid in pendingRotateMap));
      if (rots.length > 0) {
        warnCount++;
        const sample = rots.slice(0, 3).map((r) => `p.${r.source_page}`).join(", ");
        rows.push(`<div class="em-pf-row warn"><span>⚠ ${rots.length} rotated/landscape page(s) suspected (${escHtml(sample)}).</span><button type="button" class="btn btn-secondary btn-xs" id="emActAutoRotate">Auto-Rotate</button></div>`);
      } else {
        rows.push(`<div class="em-pf-row ok"><span>✓ Orientation looks consistent.</span></div>`);
      }

      // 5. Index & verification/signature cue
      if (comp.has_index) {
        rows.push(`<div class="em-pf-row ok"><span>✓ Index page detected &amp; placed on Page 1.</span></div>`);
      } else {
        rows.push(`<div class="em-pf-row ok"><span>✓ No uploaded Index found — Court-ready Index auto-generated on Page 1.</span></div>`);
      }
      if (comp.has_verification_cue) {
        rows.push(`<div class="em-pf-row ok"><span>✓ Signature / verification / prayer cue found.</span></div>`);
      } else {
        warnCount++;
        rows.push(`<div class="em-pf-row warn"><span>⚠ No clear verification / signature cue detected. Verify signing page before filing.</span></div>`);
      }

      // 6. Missing Enclosures cross-check from MAIN_PLEADING Enclosures / List of Documents
      const missEnc = Array.isArray(comp.missing_enclosures) ? comp.missing_enclosures : [];
      if (missEnc.length > 0) {
        warnCount++;
        const encLabels = missEnc.slice(0, 4).map((m) => m.label).join(", ");
        rows.push(`<div class="em-pf-row warn"><span>⚠ Missing Enclosures cited in pleading (${missEnc.length}): ${escHtml(encLabels)}${missEnc.length > 4 ? "…" : ""}</span></div>`);
      } else {
        rows.push(`<div class="em-pf-row ok"><span>✓ No missing enclosures flagged from pleading references.</span></div>`);
      }

      listEl.innerHTML = rows.map((r, i) => r.replace('class="em-pf-row ', `style="animation-delay:${Math.min(600, i * 70)}ms;" class="em-pf-row em-pf-stagger `)).join("");
      const score = Math.max(25, Math.min(100, 100 - warnCount * 12));
      const scoreEl = $("emReadinessScore");
      if (scoreEl) {
        scoreEl.textContent = `${score}/100 — ${score >= 85 ? "Ready for e-Filing 3.0" : "Review checks"}`;
        scoreEl.className = `em-score-pill ${score >= 85 ? "ok" : "warn"}`;
      }
      if (badgeEl) {
        badgeEl.textContent = warnCount === 0 ? "Ready to File ✓" : `${warnCount} Check(s) to Review`;
        badgeEl.className = `ek-size-badge ${warnCount === 0 ? "ok" : "warn"}`;
      }
      panelEl.classList.remove("hidden");

      const actComp = listEl.querySelector("#emActCompress");
      if (actComp) actComp.addEventListener("click", () => {
        if ($("emOptCompress")) $("emOptCompress").checked = true;
        exportFinalPdf();
      });
      const actOcr = listEl.querySelector("#emActEnableOcr");
      if (actOcr) actOcr.addEventListener("click", () => {
        if ($("emOptOcr")) $("emOptOcr").checked = true;
        setStatus("Searchable OCR enabled for next download (gracefully skips if Tesseract is unavailable on server).", "info");
      });
      const actBlk = listEl.querySelector("#emActRemoveBlanks");
      if (actBlk) actBlk.addEventListener("click", () => {
        blanks.forEach((b) => pendingRemoveUids.add(b.page_uid));
        renderCompliancePanel(lastCompliance);
        setStatus(`Queued ${blanks.length} blank page(s) for removal on next Download.`, "ok");
      });
      const actRot = listEl.querySelector("#emActAutoRotate");
      if (actRot) actRot.addEventListener("click", () => {
        rots.forEach((r) => { pendingRotateMap[r.page_uid] = r.suggested_rotate || 90; });
        renderCompliancePanel(lastCompliance);
        setStatus(`Queued auto-rotation for ${rots.length} page(s) on next Download.`, "ok");
      });
    }

    function renderQuickBundleChecklist(serverChecklist) {
      const box = $("emChecklistPanel");
      const pill = $("emDetectedProfilePill");
      if (!box) return;
      if (serverChecklist && Array.isArray(serverChecklist.present_items)) {
        lastCaseChecklist = serverChecklist;
      }
      const chosenId = ($("emQuickBundleSelect") && $("emQuickBundleSelect").value) || "";
      if (!filesList.length && !serverChecklist) {
        box.classList.add("hidden");
        if (pill) pill.classList.add("hidden");
        return;
      }

      if (serverChecklist && (!chosenId || chosenId === serverChecklist.profile_id)) {
        if (pill) {
          pill.textContent = `${serverChecklist.label} · Default ${serverChecklist.default_prefix}-`;
          pill.classList.remove("hidden");
        }
        const chips = [
          ...serverChecklist.present_items.map((it) => `<span class="em-chk-chip ok">✓ ${escHtml(it.label)}</span>`),
          ...serverChecklist.missing_items.map((it) => `<span class="em-chk-chip miss">⚠ ${escHtml(it.label)} missing</span>`),
        ];
        box.innerHTML = `<div class="em-chk-head"><strong>${escHtml(serverChecklist.label)} Checklist</strong><span class="field-hint">${serverChecklist.missing_items.length ? `${serverChecklist.missing_items.length} typically missing` : "All key docs present ✓"}</span></div><div class="em-chk-list">${chips.join("")}</div>`;
        box.classList.remove("hidden");
        return;
      }

      if (!chosenId) {
        box.classList.add("hidden");
        if (pill) pill.classList.add("hidden");
        return;
      }
      const prof = CASE_PROFILES[chosenId];
      if (!prof) return;
      if (pill) {
        pill.textContent = `${prof.label} · Default ${prof.prefix}-`;
        pill.classList.remove("hidden");
      }
      const hay = filesList.map((f) => `${f.name || ""} ${f.bookmarkTitle || ""} ${Object.values(f.pageBookmarks || {}).join(" ")}`).join(" ").toLowerCase();
      const chips = prof.items.map((it) => {
        const hit = it.kw.some((k) => hay.includes(k));
        return `<span class="em-chk-chip ${hit ? "ok" : "miss"}">${hit ? "✓" : "⚠"} ${escHtml(it.label)}${hit ? "" : " missing"}</span>`;
      });
      const missCnt = prof.items.filter((it) => !it.kw.some((k) => hay.includes(k))).length;
      box.innerHTML = `<div class="em-chk-head"><strong>${escHtml(prof.label)} Checklist (Local Preview)</strong><span class="field-hint">${missCnt ? `${missCnt} typically missing` : "All key docs present ✓"}</span></div><div class="em-chk-list">${chips.join("")}</div>`;
      box.classList.remove("hidden");
    }

    function nextUniqueAnnexureLabel() {
      const rawPfx = ($("emAnnexPrefix") && $("emAnnexPrefix").value) || "P";
      const pfx = rawPfx === "R" ? "R" : (rawPfx === "C" ? "C" : "P");
      const used = new Set();
      pagesList.forEach((pg) => {
        if (pg.annexure) used.add(pg.annexure.toUpperCase().trim());
      });
      filesList.forEach((f) => {
        Object.values(f.pageAnnexures || {}).forEach((a) => {
          if (a) used.add(String(a).toUpperCase().trim());
        });
      });
      let n = 1;
      while (used.has(`ANNEXURE ${pfx}-${n}`)) n++;
      return `ANNEXURE ${pfx}-${n}`;
    }

    function isCorePleadingTitle(txt) {
      const t = String(txt || "").toLowerCase();
      return /\b(index|urgency|urgent application|memo of parties|court fee|filing memo|list of dates|synopsis|list of documents|list of witnesses|plaint|petition|complaint|appeal|revision|written statement|replication|rejoinder|affidavit|verification|statement of truth|vakalat|authorization|authorisation|board resolution|power of attorney|process fee|advance service)\b/.test(t);
    }

    function applyBulkAnnexureStampsInPreview() {
      if (!filesList.length) return;
      if (!pagesList.length || pagesDirty) syncPagesFromFiles();
      const prefix = ($("emAnnexPrefix") && $("emAnnexPrefix").value) || "P";
      const safePrefix = prefix === "R" ? "R" : (prefix === "C" ? "C" : "P");
      let seq = 0;
      const seenFiles = new Set();
      pagesList.forEach((p) => {
        if (seenFiles.has(p.file.id)) return;
        seenFiles.add(p.file.id);
        const titleLow = `${p.bookmark || ""} ${p.file.name || ""}`.toLowerCase();
        if (isCorePleadingTitle(titleLow)) return;
        seq++;
        const lbl = `ANNEXURE ${safePrefix}-${seq}`;
        p.annexure = lbl;
        if (!p.file.pageAnnexures) p.file.pageAnnexures = {};
        p.file.pageAnnexures[p.pageIndexInFile] = lbl;
        updatePageCardVisuals(p);
      });
      $("emPreviewWrap").classList.remove("hidden");
      renderPageGrid();
      setStatus(seq ? `Stamped ${seq} annexure start page(s) as ANNEXURE ${safePrefix}-1 … ${safePrefix}-${seq} in Preview.` : "No annexure files detected (skipped Core Pleadings).", "ok");
    }

    function setStatus(msg, type) {
      const el = $("emStatus");
      if (!msg) { el.className = "em-status hidden"; el.textContent = ""; return; }
      el.className = "em-status " + (type || "info");
      el.textContent = msg;
    }

    function setProgress(label, done, total) {
      const wrap = $("emProgressWrap");
      if (!label || total <= 0) { wrap.classList.add("hidden"); return; }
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
      if (thumbObserver) { thumbObserver.disconnect(); thumbObserver = null; }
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
          rebuilt.push({
            uid: "pg_" + Math.random().toString(36).slice(2, 10),
            file: f,
            pageIndexInFile: p,
            rotation: 0,
            deskewAngle: f.pageDeskew && typeof f.pageDeskew[p] === "number" ? f.pageDeskew[p] : 0,
            isDigital: Boolean(f.pageIsDigital && f.pageIsDigital[p]),
            annexure: (f.pageAnnexures && f.pageAnnexures[p]) || "",
            redactions: (f.pageRedactions && f.pageRedactions[p]) || [],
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
          if (p.bookmark && p.bookmark.trim()) list.push({ title: p.bookmark.trim(), pageIndex: idx, source: "page", uid: p.uid });
        });
      } else {
        let cursor = 0;
        filesList.forEach((f) => {
          let addedFirst = false;
          if (f.pageBookmarks) {
            Object.keys(f.pageBookmarks).map(Number).sort((a, b) => a - b).forEach((pIdx) => {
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
        if (cb.title && cb.title.trim()) {
          list.push({ title: cb.title.trim(), pageIndex: Math.max(0, Math.min(maxPg - 1, (Number(cb.pageNum) || 1) - 1)), source: "custom", customIdx: ci });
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
      $("emResumeScanBtn").classList.toggle("hidden", !resumeState || !hasFiles);
      $("emFileCount").textContent = `${filesList.length} file(s) · ${totalPagesCount()} total page(s)`;
      updateSizePill();

      const list = $("emFileList");
      list.innerHTML = "";
      filesList.forEach((f, idx) => {
        const bmCount = f.pageBookmarks ? Object.keys(f.pageBookmarks).length : 0;
        const row = document.createElement("div");
        row.className = "em-file-row";
        row.innerHTML = `
          <div class="em-file-info">
            <div class="em-file-name">${idx + 1}. ${escHtml(f.name)}</div>
            <div class="em-file-meta">${formatSize(f.size)} · ${f.pageCount} page(s) · ${f.isPdf ? "PDF" : "Image → A4"}${bmCount > 0 ? ` · ${bmCount} bookmark(s)` : ""}</div>
          </div>
          <input class="text-input text-sm em-bm-input" type="text" value="${escHtml(f.bookmarkTitle)}" title="First-page bookmark title" placeholder="Bookmark title..." />
          <div class="em-row-btns">
            <button class="btn btn-secondary btn-xs" type="button" data-act="up" ${idx === 0 ? "disabled" : ""} aria-label="Move up">↑</button>
            <button class="btn btn-secondary btn-xs" type="button" data-act="down" ${idx === filesList.length - 1 ? "disabled" : ""} aria-label="Move down">↓</button>
            <button class="btn-del" type="button" data-act="del" aria-label="Delete file">×</button>
          </div>
        `;
        row.querySelector(".em-bm-input").addEventListener("input", (e) => {
          f.bookmarkTitle = e.target.value;
          if (!f.pageBookmarks) f.pageBookmarks = {};
          f.pageBookmarks[0] = e.target.value;
          if (!pagesDirty && pagesList.length) {
            const firstPg = pagesList.find((p) => p.file.id === f.id && p.pageIndexInFile === 0);
            if (firstPg) { firstPg.bookmark = f.bookmarkTitle; updateThumbBookmarkTag(firstPg.uid, firstPg.bookmark); }
          }
          renderBookmarksManager();
        });
        row.querySelector('[data-act="up"]').addEventListener("click", () => {
          if (idx === 0) return;
          [filesList[idx - 1], filesList[idx]] = [filesList[idx], filesList[idx - 1]];
          pagesDirty = true;
          renderFileList();
          if (!$("emPreviewWrap").classList.contains("hidden")) { syncPagesFromFiles(); renderPageGrid(); }
        });
        row.querySelector('[data-act="down"]').addEventListener("click", () => {
          if (idx >= filesList.length - 1) return;
          [filesList[idx + 1], filesList[idx]] = [filesList[idx], filesList[idx + 1]];
          pagesDirty = true;
          renderFileList();
          if (!$("emPreviewWrap").classList.contains("hidden")) { syncPagesFromFiles(); renderPageGrid(); }
        });
        row.querySelector('[data-act="del"]').addEventListener("click", () => {
          pushUndoSnapshot(`Removed ${f.name}`);
          const [removed] = filesList.splice(idx, 1);
          pagesDirty = true;
          resumeState = null;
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
          if (window.eMunshiToast) {
            window.eMunshiToast("File removed — Undo", { type: "info", durationMs: 5000, actionLabel: "Undo", onAction: performUndo });
          }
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
        bmListEl.innerHTML = `<div class="em-bm-empty">No bookmarks yet. Click “${escHtml(L("scanBtn"))}” or “${escHtml(L("addBmBtn"))}”.</div>`;
        return;
      }
      bms.forEach((bm) => {
        const row = document.createElement("div");
        row.className = "em-bm-row";
        row.innerHTML = `
          <span class="em-bm-icon" aria-hidden="true">🔖</span>
          <input class="text-input text-sm em-bm-edit-title" type="text" value="${escHtml(bm.title)}" aria-label="Bookmark title" />
          <input class="text-input text-sm em-num-input em-bm-edit-page" type="number" min="1" max="${maxPg}" value="${bm.pageIndex + 1}" ${bm.source === "custom" ? "" : 'readonly title="Reorder page to move"'} aria-label="Page number" />
          <button class="btn-del btn-del-sm" type="button" aria-label="Remove bookmark">×</button>
        `;
        row.querySelector(".em-bm-edit-title").addEventListener("input", (e) => {
          const val = e.target.value;
          if (bm.source === "page") {
            const p = pagesList.find((x) => x.uid === bm.uid);
            if (p) {
              p.bookmark = val;
              if (!p.file.pageBookmarks) p.file.pageBookmarks = {};
              p.file.pageBookmarks[p.pageIndexInFile] = val;
              if (p.pageIndexInFile === 0) p.file.bookmarkTitle = val;
            }
          } else if (bm.source === "file") {
            const f = filesList.find((x) => x.id === bm.fileId);
            if (f) {
              if (bm.filePage === 0) f.bookmarkTitle = val;
              if (!f.pageBookmarks) f.pageBookmarks = {};
              f.pageBookmarks[bm.filePage] = val;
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
      if (clean) tag.innerHTML = `<div class="em-bm-tag" title="${escHtml(clean)}">🔖 ${escHtml(clean)}</div>`;
      else {
        const p = pagesList.find((x) => x.uid === uid);
        const sub = p ? `${p.file.name} (p.${p.pageIndexInFile + 1})` : "";
        tag.innerHTML = `<div class="em-page-sub" title="${escHtml(sub)}">${escHtml(sub)}</div>`;
      }
    }

    function updatePageCardVisuals(item) {
      const card = panel.querySelector(`.em-page-card[data-uid="${item.uid}"]`);
      if (!card) return;
      const img = card.querySelector(`img[data-uid="${item.uid}"]`);
      if (img) img.style.transform = `rotate(${item.rotation + item.deskewAngle}deg)`;
      const badge = card.querySelector(".em-angle-badge");
      if (badge) {
        badge.textContent = formatAngle(item.deskewAngle);
        badge.classList.toggle("tilted", Math.abs(item.deskewAngle) >= 0.1);
      }
      const chipsWrap = card.querySelector(".em-extra-badges");
      if (chipsWrap) {
        const chips = [];
        if (item.annexure) chips.push(`<span class="em-mini-chip annex">${escHtml(item.annexure)}</span>`);
        if (item.redactions && item.redactions.length) chips.push(`<span class="em-mini-chip">${item.redactions.length} RED</span>`);
        chipsWrap.innerHTML = chips.join("");
      }
    }

    // ---------- Separated Deskew-Only Pass (Never Wastes AI Calls!) ----------
    async function runDeskewOnly() {
      if (!filesList.length || !$("emOptDeskew").checked) return;
      let tiltedCount = 0;
      const total = totalPagesCount();
      let done = 0;
      for (const f of filesList) {
        if (!f.pageDeskew) f.pageDeskew = {};
        if (!f.isPdf) {
          done++;
          if (f.autoDeskewAngle) {
            f.pageDeskew[0] = f.autoDeskewAngle;
            if (Math.abs(f.autoDeskewAngle) >= 0.5) tiltedCount++;
            const mp = pagesList.find((x) => x.file.id === f.id && x.pageIndexInFile === 0);
            if (mp) { mp.deskewAngle = f.autoDeskewAngle; updatePageCardVisuals(mp); }
          }
          continue;
        }
        for (let p = 0; p < f.pageCount; p++) {
          done++;
          if (f.pageIsDigital && f.pageIsDigital[p]) continue;
          if (typeof f.pageDeskew[p] === "number" && f.pageDeskew[p] !== 0) {
            const mp = pagesList.find((x) => x.file.id === f.id && x.pageIndexInFile === p);
            if (mp) { mp.deskewAngle = f.pageDeskew[p]; updatePageCardVisuals(mp); }
            tiltedCount++;
            continue;
          }
          setProgress(`Straightening page ${done} of ${total}…`, done, total);
          try {
            const pg = await f.pdfDoc.getPage(p + 1);
            const tc = await pg.getTextContent();
            const txt = tc.items.map((it) => it.str).join(" ").trim();
            if (!f.pageIsDigital) f.pageIsDigital = {};
            if (txt.length >= 40) { f.pageIsDigital[p] = true; continue; }
            f.pageIsDigital[p] = false;
            const bvp = pg.getViewport({ scale: 1 });
            const sc = Math.min(0.8, Math.max(0.25, 360 / Math.max(1, bvp.width)));
            const vp = pg.getViewport({ scale: sc });
            const canvas = document.createElement("canvas");
            canvas.width = Math.max(1, Math.round(vp.width));
            canvas.height = Math.max(1, Math.round(vp.height));
            const ctx = canvas.getContext("2d", { alpha: false });
            ctx.fillStyle = "#FFFFFF";
            ctx.fillRect(0, 0, canvas.width, canvas.height);
            await pg.render({ canvasContext: ctx, viewport: vp }).promise;
            const angle = detectDeskewAngleFromCanvas(canvas);
            f.pageDeskew[p] = angle;
            if (Math.abs(angle) >= 0.5) tiltedCount++;
            const mp = pagesList.find((x) => x.file.id === f.id && x.pageIndexInFile === p);
            if (mp) { mp.deskewAngle = angle; updatePageCardVisuals(mp); }
          } catch (_) {}
        }
      }
      setProgress("", 0, 0);
      setStatus(`Auto-straighten applied (${tiltedCount} tilted scan(s) corrected, 0 AI calls used).`, "ok");
    }

    // ---------- Hybrid Smart Auto-Bookmarking (with Resume support) ----------
    async function runSmartAutoBookmarks(targetFilesOnly, resumeInfo) {
      if (isScanning || !filesList.length) return;
      const filesToScan = targetFilesOnly && targetFilesOnly.length ? targetFilesOnly : filesList;
      const totalScanPages = filesToScan.reduce((sum, f) => sum + f.pageCount, 0);
      if (totalScanPages <= 0) return;

      isScanning = true;
      resumeState = null;
      $("emResumeScanBtn").classList.add("hidden");
      const myEpoch = ++scanEpoch;
      $("emDeepScanBtn").disabled = true;
      $("emDeepScanBtn").setAttribute("aria-busy", "true");

      const doDeskew = Boolean($("emOptDeskew") && $("emOptDeskew").checked);
      let processed = 0;
      let foundCount = 0;
      let tiltedCount = 0;
      let lastLabel = (resumeInfo && resumeInfo.lastLabel) || "";
      let aiAvailable = true;
      let aiNotice = "";
      let haltedForResume = false;
      const scannedBatch = [];
      const globalPageMap = new Map();

      const applyBookmark = (fileObj, pIdx, title) => {
        if (!fileObj.pageBookmarks) fileObj.pageBookmarks = {};
        fileObj.pageBookmarks[pIdx] = title;
        if (pIdx === 0) fileObj.bookmarkTitle = title;
        if (!pagesDirty && pagesList.length) {
          const mp = pagesList.find((x) => x.file.id === fileObj.id && x.pageIndexInFile === pIdx);
          if (mp) { mp.bookmark = title; updateThumbBookmarkTag(mp.uid, title); }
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
        const wakeMsg = (window.eMunshiLang === "hi")
          ? `AI इंजन जाग रहा है, कृपया प्रतीक्षा करें… (${rangeLabel} / ${totalScanPages})`
          : `Waking up AI engine, please wait… (AI scanning ${rangeLabel} of ${totalScanPages})`;
        const wakeTimer = setTimeout(() => {
          if (myEpoch === scanEpoch && isScanning) {
            const pTxt = $("emProgressText");
            if (pTxt) pTxt.textContent = wakeMsg;
          }
        }, 3000);
        let res;
        try {
          res = await fetchSmartBookmarksBatch(
            batchCopy.map((b) => ({ pageNumber: b.pageNumber, imageBase64: b.imageBase64 })),
            lastLabel
          );
        } finally {
          clearTimeout(wakeTimer);
        }
        if (myEpoch !== scanEpoch) return;
        if (res.lastLabel) lastLabel = res.lastLabel;
        if (Array.isArray(res.bookmarks)) {
          res.bookmarks.forEach((bm) => {
            const ref = globalPageMap.get(bm.pageNumber);
            if (ref && bm.title) applyBookmark(ref.fileRef, ref.filePageIdx, bm.title);
          });
        }
        if (res.notice) {
          aiNotice = res.notice;
          if (!res.ai_used) {
            aiAvailable = false;
            if (res.rateLimited || res.networkError) {
              const first = batchCopy[0];
              resumeState = { fileId: first.fileRef.id, pageIdx: first.filePageIdx, lastLabel };
              haltedForResume = true;
            }
          }
        }
        renderBookmarksManager();
      };

      try {
        let globalPageNum = 0;
        let batchStart = 0;
        let skipping = Boolean(resumeInfo && resumeInfo.fileId);

        for (const f of filesToScan) {
          if (myEpoch !== scanEpoch || haltedForResume) break;
          if (!f.pageBookmarks) f.pageBookmarks = {};
          if (!f.pageDeskew) f.pageDeskew = {};
          if (!f.pageIsDigital) f.pageIsDigital = {};

          if (f.isPdf && f.pdfDoc) {
            for (let p = 0; p < f.pageCount; p++) {
              if (myEpoch !== scanEpoch || haltedForResume) break;
              globalPageNum++;
              processed++;
              if (skipping) {
                if (f.id === resumeInfo.fileId && p === resumeInfo.pageIdx) skipping = false;
                else continue;
              }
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
                const heading = detectHeadingFromText(pageText);
                if (heading && heading.toLowerCase() !== lastLabel.toLowerCase()) {
                  applyBookmark(f, p, heading);
                  lastLabel = heading;
                } else if (p === 0 && f.bookmarkTitle) lastLabel = f.bookmarkTitle;
              } else if (pageObj) {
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
                      const mp = pagesList.find((x) => x.file.id === f.id && x.pageIndexInFile === p);
                      if (mp) { mp.deskewAngle = angle; updatePageCardVisuals(mp); }
                    }
                  }
                  if (aiAvailable) {
                    if (!scannedBatch.length) batchStart = globalPageNum;
                    globalPageMap.set(globalPageNum, { fileRef: f, filePageIdx: p });
                    scannedBatch.push({ pageNumber: globalPageNum, imageBase64: canvas.toDataURL("image/jpeg", 0.62), fileRef: f, filePageIdx: p });
                    if (scannedBatch.length >= SMART_BATCH_SIZE) await flushBatch(`pages ${batchStart}-${globalPageNum}`);
                  }
                } catch (_) {}
              }
            }
          } else {
            globalPageNum++;
            processed++;
            if (skipping) {
              if (f.id === resumeInfo.fileId && resumeInfo.pageIdx === 0) skipping = false;
              else continue;
            }
            f.pageIsDigital[0] = false;
            if (doDeskew && f.autoDeskewAngle && Math.abs(f.autoDeskewAngle) >= 0.5) {
              f.pageDeskew[0] = f.autoDeskewAngle;
              tiltedCount++;
            }
            if (aiAvailable && f.aiThumbBase64) {
              if (!scannedBatch.length) batchStart = globalPageNum;
              globalPageMap.set(globalPageNum, { fileRef: f, filePageIdx: 0 });
              scannedBatch.push({ pageNumber: globalPageNum, imageBase64: f.aiThumbBase64, fileRef: f, filePageIdx: 0 });
              if (scannedBatch.length >= SMART_BATCH_SIZE) await flushBatch(`pages ${batchStart}-${globalPageNum}`);
            }
          }
        }

        if (scannedBatch.length > 0 && aiAvailable && !haltedForResume) {
          await flushBatch(`pages ${batchStart}-${globalPageNum}`);
        }

        if (myEpoch === scanEpoch) {
          setProgress(`Complete (${totalScanPages} pages)`, totalScanPages, totalScanPages);
          setTimeout(() => { if (myEpoch === scanEpoch && !isScanning) setProgress("", 0, 0); }, 2000);
          renderFileList();
          const parts = [`Detected ${foundCount} bookmark(s).`];
          if (tiltedCount > 0) parts.push(`Auto-straightened ${tiltedCount} scan(s).`);
          if (aiNotice) parts.push(aiNotice);
          setStatus(parts.join(" "), aiNotice && foundCount === 0 ? "info" : "ok");
        }
      } finally {
        if (myEpoch === scanEpoch) {
          isScanning = false;
          $("emDeepScanBtn").disabled = filesList.length === 0;
          $("emDeepScanBtn").setAttribute("aria-busy", "false");
          $("emResumeScanBtn").classList.toggle("hidden", !resumeState);
        }
      }
    }

    // ---------- Lazy Thumbnail Rendering (IntersectionObserver) ----------
    function enqueueThumbnailRender(item) {
      if (!item || !item.file.isPdf || item.thumbUrl || item.renderState === "queued" || item.renderState === "rendering") return;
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
        renderSingleThumbnail(item).finally(() => { activeRenders--; pumpRenderQueue(); });
      }
    }

    async function renderSingleThumbnail(item) {
      try {
        const page = await item.file.pdfDoc.getPage(item.pageIndexInFile + 1);
        const baseVp = page.getViewport({ scale: 1 });
        const scale = Math.min(0.6, Math.max(0.18, 240 / Math.max(1, baseVp.width)));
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
        updatePageCardVisuals(item);
      } catch (_) {
        item.renderState = "error";
      }
    }

    function setupThumbnailObserver() {
      disconnectObserver();
      if (!("IntersectionObserver" in window)) {
        pagesList.forEach((p) => { if (p.file.isPdf && !p.thumbUrl) enqueueThumbnailRender(p); });
        return;
      }
      thumbObserver = new IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            if (!entry.isIntersecting) return;
            const item = pagesList.find((x) => x.uid === entry.target.dataset.uid);
            if (item && item.file.isPdf && !item.thumbUrl) enqueueThumbnailRender(item);
            if (thumbObserver) thumbObserver.unobserve(entry.target);
          });
        },
        { rootMargin: "240px 0px", threshold: 0.01 }
      );
      panel.querySelectorAll(".em-thumb-wrap[data-uid]").forEach((el) => {
        const item = pagesList.find((x) => x.uid === el.dataset.uid);
        if (item && item.file.isPdf && !item.thumbUrl) thumbObserver.observe(el);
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
        const isSel = selectedPageUid === p.uid;
        card.className = `em-page-card${p.splitAnnexure ? " em-annex-split-start" : ""}${isSel ? " em-selected" : ""}${p.flagBlank ? " em-flag-blank" : ""}${p.flagDup ? " em-flag-dup" : ""}`;
        card.draggable = true;
        card.dataset.idx = String(idx);
        card.dataset.uid = p.uid;
        card.tabIndex = 0;

        const bmHtml = p.bookmark && p.bookmark.trim()
          ? `<div class="em-bm-tag" title="${escHtml(p.bookmark)}">🔖 ${escHtml(p.bookmark)}</div>`
          : `<div class="em-page-sub" title="${escHtml(p.file.name)} (p.${p.pageIndexInFile + 1})">${escHtml(p.file.name)} (p.${p.pageIndexInFile + 1})</div>`;
        const extraChips = [];
        if (p.flagBlank) extraChips.push(`<span class="em-mini-chip warn">BLANK</span>`);
        if (p.flagDup) extraChips.push(`<span class="em-mini-chip warn">DUP</span>`);
        if (p.annexure) extraChips.push(`<span class="em-mini-chip annex">${escHtml(p.annexure)}</span>`);
        if (p.redactions && p.redactions.length) extraChips.push(`<span class="em-mini-chip">${p.redactions.length} RED</span>`);

        card.innerHTML = `
          <div class="em-page-bar">
            <span>Page ${idx + 1}</span>
            <button class="btn-del btn-del-xs" type="button" data-act="del" aria-label="Delete page">×</button>
          </div>
          <div class="em-thumb-wrap" data-uid="${p.uid}">
            <div class="em-extra-badges">${extraChips.join("")}</div>
            ${p.thumbUrl ? "" : '<div class="em-thumb-skel skeleton"></div>'}
            <img data-uid="${p.uid}" src="${p.thumbUrl || ""}" class="${p.thumbUrl ? "loaded" : ""}" style="transform:rotate(${p.rotation + p.deskewAngle}deg);" alt="Page ${idx + 1}" />
          </div>
          <div class="em-bm-slot" data-uid="${p.uid}" role="button" tabindex="0" title="Click to edit bookmark/annexure">${bmHtml}</div>
          <div class="em-page-actions-5">
            <button class="em-mini-btn" type="button" data-act="left" ${idx === 0 ? "disabled" : ""} title="Move left">◀</button>
            <button class="em-mini-btn" type="button" data-act="rot" title="Rotate 90°">↻</button>
            <button class="em-mini-btn" type="button" data-act="redact" title="Permanent Redact">🖍</button>
            <button class="em-mini-btn" type="button" data-act="bm" title="Bookmark / Annexure">🔖</button>
            <button class="em-mini-btn" type="button" data-act="right" ${idx === pagesList.length - 1 ? "disabled" : ""} title="Move right">▶</button>
          </div>
          <div class="em-deskew-row">
            <button class="em-deskew-btn" type="button" data-act="tilt-left" title="Tilt -1°">-1°</button>
            <span class="em-angle-badge${Math.abs(p.deskewAngle) >= 0.1 ? " tilted" : ""}" title="Reset tilt to 0°" style="cursor:pointer;">${formatAngle(p.deskewAngle)}</span>
            <button class="em-deskew-btn" type="button" data-act="tilt-right" title="Tilt +1°">+1°</button>
          </div>
          <button class="em-split-btn" type="button" data-act="split-annex" title="Split this page into a new standalone Annexure">✂ Split into New Annexure</button>
        `;

        card.addEventListener("click", (e) => {
          if (e.target.closest("button")) return;
          selectedPageUid = p.uid;
          grid.querySelectorAll(".em-page-card.em-selected").forEach((c) => c.classList.remove("em-selected"));
          card.classList.add("em-selected");
        });
        card.addEventListener("dragstart", (e) => { dragFromIdx = idx; selectedPageUid = p.uid; card.classList.add("dragging"); e.dataTransfer.effectAllowed = "move"; });
        card.addEventListener("dragend", () => { card.classList.remove("dragging"); grid.querySelectorAll(".em-page-card").forEach((c) => c.classList.remove("drag-over")); });
        card.addEventListener("dragover", (e) => { e.preventDefault(); card.classList.add("drag-over"); });
        card.addEventListener("dragleave", () => card.classList.remove("drag-over"));
        card.addEventListener("drop", (e) => {
          e.preventDefault();
          card.classList.remove("drag-over");
          if (dragFromIdx === null || dragFromIdx === idx) return;
          pushUndoSnapshot("Reordered pages");
          const [moved] = pagesList.splice(dragFromIdx, 1);
          pagesList.splice(idx, 0, moved);
          selectedPageUid = moved.uid;
          dragFromIdx = null;
          renderPageGrid();
        });
        card.querySelector('[data-act="left"]').addEventListener("click", () => { if (idx === 0) return; pushUndoSnapshot("Reordered page"); [pagesList[idx - 1], pagesList[idx]] = [pagesList[idx], pagesList[idx - 1]]; selectedPageUid = p.uid; renderPageGrid(); });
        card.querySelector('[data-act="right"]').addEventListener("click", () => { if (idx >= pagesList.length - 1) return; pushUndoSnapshot("Reordered page"); [pagesList[idx + 1], pagesList[idx]] = [pagesList[idx], pagesList[idx + 1]]; selectedPageUid = p.uid; renderPageGrid(); });
        card.querySelector('[data-act="rot"]').addEventListener("click", () => { pushUndoSnapshot("Rotated page"); p.rotation = (p.rotation + 90) % 360; selectedPageUid = p.uid; updatePageCardVisuals(p); });
        card.querySelector('[data-act="tilt-left"]').addEventListener("click", () => { p.deskewAngle = Math.max(-15, Math.round((p.deskewAngle - 1) * 10) / 10); if (!p.file.pageDeskew) p.file.pageDeskew = {}; p.file.pageDeskew[p.pageIndexInFile] = p.deskewAngle; updatePageCardVisuals(p); });
        card.querySelector('[data-act="tilt-right"]').addEventListener("click", () => { p.deskewAngle = Math.min(15, Math.round((p.deskewAngle + 1) * 10) / 10); if (!p.file.pageDeskew) p.file.pageDeskew = {}; p.file.pageDeskew[p.pageIndexInFile] = p.deskewAngle; updatePageCardVisuals(p); });
        card.querySelector(".em-angle-badge").addEventListener("click", () => { p.deskewAngle = 0; if (!p.file.pageDeskew) p.file.pageDeskew = {}; p.file.pageDeskew[p.pageIndexInFile] = 0; updatePageCardVisuals(p); });
        card.querySelector('[data-act="del"]').addEventListener("click", () => {
          pushUndoSnapshot(`Removed Page ${idx + 1}`);
          pagesList.splice(idx, 1);
          selectedPageUid = pagesList[Math.min(idx, pagesList.length - 1)] ? pagesList[Math.min(idx, pagesList.length - 1)].uid : null;
          renderPageGrid();
          if (window.eMunshiToast) {
            window.eMunshiToast("Page removed — Undo", { type: "info", durationMs: 5000, actionLabel: "Undo", onAction: performUndo });
          }
        });
        card.querySelector('[data-act="bm"]').addEventListener("click", () => openBmModal(p.uid));
        card.querySelector('[data-act="redact"]').addEventListener("click", () => openRedactModal(p.uid));
        card.querySelector('[data-act="split-annex"]').addEventListener("click", () => {
          const lbl = nextUniqueAnnexureLabel();
          p.annexure = lbl;
          p.splitAnnexure = true;
          if (!p.bookmark || !p.bookmark.toUpperCase().includes("ANNEXURE")) {
            p.bookmark = `${lbl}: ${p.bookmark && p.bookmark.trim() ? p.bookmark.trim() : "Document"}`;
          }
          if (!p.file.pageAnnexures) p.file.pageAnnexures = {};
          if (!p.file.pageBookmarks) p.file.pageBookmarks = {};
          p.file.pageAnnexures[p.pageIndexInFile] = lbl;
          p.file.pageBookmarks[p.pageIndexInFile] = p.bookmark;
          renderPageGrid();
          setStatus(`Split Page ${idx + 1} into standalone ${lbl} (bookmark + stamp synced). Uncheck Auto-Sort to export exact manual split order.`, "ok");
        });
        card.querySelector(".em-bm-slot").addEventListener("click", () => openBmModal(p.uid));

        grid.appendChild(card);
      });
      setupThumbnailObserver();
      renderBookmarksManager();
    }

    // ---------- Bookmark + Annexure Modal ----------
    function openBmModal(uid) {
      const p = pagesList.find((x) => x.uid === uid);
      if (!p) return;
      editingPageUid = uid;
      $("emBmModalTitle").textContent = `Page ${pagesList.indexOf(p) + 1} — Bookmark & Annexure`;
      $("emBmModalInput").value = p.bookmark || "";
      $("emAnnexModalInput").value = p.annexure || "";
      $("emBmModal").classList.remove("hidden");
      setTimeout(() => $("emBmModalInput").focus(), 40);
    }
    const closeBmModal = () => { editingPageUid = null; $("emBmModal").classList.add("hidden"); };
    $("emBmModalClose").addEventListener("click", closeBmModal);
    $("emBmModalCancel").addEventListener("click", closeBmModal);
    $("emBmModalBackdrop").addEventListener("click", closeBmModal);
    $("emBmModalRemove").addEventListener("click", () => {
      const p = pagesList.find((x) => x.uid === editingPageUid);
      if (p) {
        p.bookmark = "";
        if (p.pageIndexInFile === 0) p.file.bookmarkTitle = "";
        if (p.file.pageBookmarks) delete p.file.pageBookmarks[p.pageIndexInFile];
        updateThumbBookmarkTag(p.uid, "");
        renderBookmarksManager();
      }
      closeBmModal();
    });
    $("emBmModalSave").addEventListener("click", () => {
      const p = pagesList.find((x) => x.uid === editingPageUid);
      if (p) {
        const val = $("emBmModalInput").value.trim();
        const annexRaw = $("emAnnexModalInput").value.trim().toUpperCase();
        const annex = annexRaw ? (/^ANNEXURE/i.test(annexRaw) ? annexRaw : `ANNEXURE ${annexRaw}`) : "";
        p.bookmark = val;
        p.annexure = annex;
        if (!p.file.pageBookmarks) p.file.pageBookmarks = {};
        if (!p.file.pageAnnexures) p.file.pageAnnexures = {};
        if (val) p.file.pageBookmarks[p.pageIndexInFile] = val; else delete p.file.pageBookmarks[p.pageIndexInFile];
        if (annex) p.file.pageAnnexures[p.pageIndexInFile] = annex; else delete p.file.pageAnnexures[p.pageIndexInFile];
        updateThumbBookmarkTag(p.uid, val);
        updatePageCardVisuals(p);
        renderBookmarksManager();
      }
      closeBmModal();
    });

    // ---------- Permanent Client-Side Redaction Modal ----------
    async function openRedactModal(uid) {
      const p = pagesList.find((x) => x.uid === uid);
      if (!p) return;
      redactingPageUid = uid;
      tempRedactBoxes = [...(p.redactions || [])];

      if (p.file.isPdf && p.file.pdfDoc) {
        const pgObj = await p.file.pdfDoc.getPage(p.pageIndexInFile + 1);
        const bvp = pgObj.getViewport({ scale: 1 });
        const sc = Math.min(1.6, Math.max(0.5, 900 / Math.max(1, bvp.width)));
        const vp = pgObj.getViewport({ scale: sc });
        const raw = document.createElement("canvas");
        raw.width = Math.max(1, Math.round(vp.width));
        raw.height = Math.max(1, Math.round(vp.height));
        const rctx = raw.getContext("2d", { alpha: false });
        rctx.fillStyle = "#FFFFFF";
        rctx.fillRect(0, 0, raw.width, raw.height);
        await pgObj.render({ canvasContext: rctx, viewport: vp }).promise;
        redactBgCanvas = renderProcessedCanvas(raw, raw.width, raw.height, p.rotation + p.deskewAngle, null, 720);
      } else {
        const url = URL.createObjectURL(new Blob([p.file.bytes], { type: "image/jpeg" }));
        try {
          const img = await loadImageElement(url);
          redactBgCanvas = renderProcessedCanvas(img, img.naturalWidth, img.naturalHeight, p.rotation + p.deskewAngle, null, 720);
        } finally {
          URL.revokeObjectURL(url);
        }
      }
      const c = $("emRedactCanvas");
      c.width = redactBgCanvas.width;
      c.height = redactBgCanvas.height;
      drawRedactCanvas();
      $("emRedactModal").classList.remove("hidden");
    }

    function drawRedactCanvas(preview) {
      const c = $("emRedactCanvas");
      const ctx = c.getContext("2d");
      if (!redactBgCanvas) return;
      ctx.clearRect(0, 0, c.width, c.height);
      ctx.drawImage(redactBgCanvas, 0, 0);
      ctx.fillStyle = "#000000";
      tempRedactBoxes.forEach((b) => ctx.fillRect(b.x * c.width, b.y * c.height, b.w * c.width, b.h * c.height));
      if (preview) {
        ctx.fillStyle = "rgba(15,23,42,0.72)";
        ctx.fillRect(preview.x * c.width, preview.y * c.height, preview.w * c.width, preview.h * c.height);
      }
      $("emRedactCount").textContent = `${tempRedactBoxes.length} box(es)`;
    }

    (function bindRedactDraw() {
      const c = $("emRedactCanvas");
      let start = null;
      const pt = (cx, cy) => {
        const r = c.getBoundingClientRect();
        return { x: Math.max(0, Math.min(1, (cx - r.left) / r.width)), y: Math.max(0, Math.min(1, (cy - r.top) / r.height)) };
      };
      const down = (cx, cy) => { start = pt(cx, cy); };
      const move = (cx, cy) => {
        if (!start) return;
        const cur = pt(cx, cy);
        drawRedactCanvas({ x: Math.min(start.x, cur.x), y: Math.min(start.y, cur.y), w: Math.abs(cur.x - start.x), h: Math.abs(cur.y - start.y) });
      };
      const up = (cx, cy) => {
        if (!start) return;
        const cur = pt(cx, cy);
        const box = { x: Math.min(start.x, cur.x), y: Math.min(start.y, cur.y), w: Math.abs(cur.x - start.x), h: Math.abs(cur.y - start.y) };
        if (box.w > 0.01 && box.h > 0.01) tempRedactBoxes.push(box);
        start = null;
        drawRedactCanvas();
      };
      c.addEventListener("mousedown", (e) => down(e.clientX, e.clientY));
      window.addEventListener("mousemove", (e) => move(e.clientX, e.clientY));
      window.addEventListener("mouseup", (e) => up(e.clientX, e.clientY));
      c.addEventListener("touchstart", (e) => { e.preventDefault(); down(e.touches[0].clientX, e.touches[0].clientY); }, { passive: false });
      c.addEventListener("touchmove", (e) => { e.preventDefault(); move(e.touches[0].clientX, e.touches[0].clientY); }, { passive: false });
      c.addEventListener("touchend", (e) => up(e.changedTouches[0].clientX, e.changedTouches[0].clientY));
    })();

    const closeRedact = () => { redactingPageUid = null; $("emRedactModal").classList.add("hidden"); };
    $("emRedactClose").addEventListener("click", closeRedact);
    $("emRedactBackdrop").addEventListener("click", closeRedact);
    $("emRedactUndo").addEventListener("click", () => { tempRedactBoxes.pop(); drawRedactCanvas(); });
    $("emRedactClear").addEventListener("click", () => { tempRedactBoxes = []; drawRedactCanvas(); });
    $("emRedactSave").addEventListener("click", () => {
      const p = pagesList.find((x) => x.uid === redactingPageUid);
      if (p) {
        p.redactions = [...tempRedactBoxes];
        if (!p.file.pageRedactions) p.file.pageRedactions = {};
        p.file.pageRedactions[p.pageIndexInFile] = [...tempRedactBoxes];
        updatePageCardVisuals(p);
      }
      closeRedact();
    });

    // ---------- Add Bookmark Row ----------
    $("emAddBmBtn").addEventListener("click", () => {
      $("emBmAddRow").classList.toggle("hidden");
      if (!$("emBmAddRow").classList.contains("hidden")) $("emNewBmTitle").focus();
    });
    $("emCancelNewBm").addEventListener("click", () => { $("emBmAddRow").classList.add("hidden"); $("emNewBmTitle").value = ""; });
    $("emSaveNewBm").addEventListener("click", () => {
      const title = $("emNewBmTitle").value.trim();
      const pageNum = Math.max(1, parseInt($("emNewBmPage").value, 10) || 1);
      if (!title) return;
      customBookmarks.push({ title, pageNum });
      $("emNewBmTitle").value = "";
      $("emBmAddRow").classList.add("hidden");
      renderBookmarksManager();
    });

    // ---------- Upload & Controls ----------
    const drop = $("emDrop");
    const fileInput = $("emFileInput");
    $("emPresetSelect").addEventListener("change", updateSizePill);
    $("emSelectBtn").addEventListener("click", (e) => { e.stopPropagation(); fileInput.click(); });
    drop.addEventListener("click", () => fileInput.click());
    drop.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fileInput.click(); } });
    drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("drag"); });
    drop.addEventListener("dragleave", () => drop.classList.remove("drag"));
    drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("drag"); handleFiles(e.dataTransfer.files); });
    fileInput.addEventListener("change", () => { handleFiles(fileInput.files); fileInput.value = ""; });
    $("emClearBtn").addEventListener("click", (e) => {
      e.stopPropagation();
      scanEpoch++;
      resumeState = null;
      setProgress("", 0, 0);
      disconnectObserver();
      filesList.forEach(releaseFileResources);
      filesList = [];
      pagesList = [];
      customBookmarks = [];
      pagesDirty = false;
      $("emPreviewWrap").classList.add("hidden");
      if ($("emSortReport")) $("emSortReport").classList.add("hidden");
      if ($("emCompliancePanel")) $("emCompliancePanel").classList.add("hidden");
      if ($("emQuickCopyBox")) $("emQuickCopyBox").classList.add("hidden");
      if ($("emChecklistPanel")) $("emChecklistPanel").classList.add("hidden");
      if ($("emDetectedProfilePill")) $("emDetectedProfilePill").classList.add("hidden");
      lastCompliance = null;
      lastFilingMeta = null;
      lastEfilingMetadata = null;
      lastCaseChecklist = null;
      pendingRemoveUids = new Set();
      pendingRotateMap = {};
      setDownloadBtnState("idle", "");
      hideDownloadProgress();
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
        if (filesList.some((x) => x.name === f.name && x.size === f.size && x.lastModified === f.lastModified)) { skippedDup++; continue; }
        try {
          if (f.size === 0) { errors.push(`${f.name} (empty file)`); continue; }
          if (f.size > 60 * 1024 * 1024) { errors.push(`${f.name} (exceeds 60 MB browser safety limit)`); continue; }
          const isPdf = f.type === "application/pdf" || /\.pdf$/i.test(f.name);
          const isImg = (f.type && f.type.startsWith("image/")) || /\.(jpe?g|png|webp)$/i.test(f.name);
          if (!isPdf && !isImg) { errors.push(`${f.name} (unsupported format — use PDF, JPG, PNG, or WEBP)`); continue; }
          if (isPdf) {
            const rawBytes = new Uint8Array(await f.arrayBuffer());
            const pdfDoc = await window.pdfjsLib.getDocument({ data: rawBytes.slice(0) }).promise;
            let firstPageText = "";
            try {
              const p1 = await pdfDoc.getPage(1);
              const tc = await p1.getTextContent();
              firstPageText = tc.items.map((it) => it.str).join(" ");
            } catch (_) {}
            const fileObj = {
              id: "f_" + Math.random().toString(36).slice(2, 10),
              name: f.name, size: f.size, lastModified: f.lastModified, isPdf: true, bytes: rawBytes,
              thumbUrl: null, aiThumbBase64: null, autoDeskewAngle: 0, pageCount: pdfDoc.numPages, pdfDoc,
              bookmarkTitle: guessTitle(f.name, firstPageText),
              pageBookmarks: {}, pageDeskew: {}, pageIsDigital: {}, pageAnnexures: {}, pageRedactions: {},
            };
            filesList.push(fileObj);
            newlyAdded.push(fileObj);
          } else {
            const info = await imageFileToInfo(f);
            const fileObj = {
              id: "f_" + Math.random().toString(36).slice(2, 10),
              name: f.name, size: f.size, lastModified: f.lastModified, isPdf: false, bytes: info.bytes,
              thumbUrl: URL.createObjectURL(f), aiThumbBase64: info.aiBase64, autoDeskewAngle: info.deskewAngle,
              pageCount: 1, pdfDoc: null, bookmarkTitle: guessTitle(f.name, ""),
              pageBookmarks: {}, pageDeskew: { 0: $("emOptDeskew").checked ? info.deskewAngle : 0 },
              pageIsDigital: { 0: false }, pageAnnexures: {}, pageRedactions: {},
            };
            filesList.push(fileObj);
            newlyAdded.push(fileObj);
          }
        } catch (err) {
          errors.push(`${f.name} (${err.message || "could not read"})`);
        }
      }

      if (newlyAdded.length > 0) pagesDirty = true;
      renderFileList();
      renderQuickBundleChecklist(null);
      if (newlyAdded.length > 0 && !$("emPreviewWrap").classList.contains("hidden")) { syncPagesFromFiles(); renderPageGrid(); }
      if (errors.length) setStatus(`Added ${newlyAdded.length} file(s). Failed: ${errors.join("; ")}`, "err");
      else if (skippedDup > 0 && !newlyAdded.length) setStatus(`Skipped ${skippedDup} duplicate file(s).`, "info");
      else if (newlyAdded.length > 0) {
        setStatus(`Added ${newlyAdded.length} file(s). Running smart scan…`, "info");
        runSmartAutoBookmarks(newlyAdded, null);
      }
    }

    $("emDeepScanBtn").addEventListener("click", () => runSmartAutoBookmarks(null, null));
    $("emResumeScanBtn").addEventListener("click", () => { if (resumeState) runSmartAutoBookmarks(null, resumeState); });
    $("emOptDeskew").addEventListener("change", (e) => {
      if (!e.target.checked) {
        filesList.forEach((f) => { f.pageDeskew = {}; });
        pagesList.forEach((p) => { p.deskewAngle = 0; updatePageCardVisuals(p); });
        setStatus("Auto-straighten disabled (manual -1°/+1° controls stay active).", "info");
      } else {
        runDeskewOnly();
      }
    });

    $("emPreviewBtn").addEventListener("click", () => {
      if (!filesList.length) return;
      if (!pagesList.length || pagesDirty) syncPagesFromFiles();
      $("emPreviewWrap").classList.remove("hidden");
      renderPageGrid();
      $("emPreviewWrap").scrollIntoView({ behavior: "smooth", block: "start" });
    });

    // ---------- Export Helper (supports single PDF, Target-MB Compression, or Volume Splitting under Court MB Limit) ----------
    async function buildSubsetPdfBytes(subsetItems, includeIndex, startPageNumber, totalNumberedPages, includeBookmarks, skipIndexNum, opts) {
      const { PDFDocument, StandardFonts, rgb, degrees } = window.PDFLib;
      const comp = (opts && opts.compress) || null;
      const caseHeader = toWinAnsiSafe((opts && opts.caseHeader) || "").slice(0, 64);
      const wantTrueCopy = Boolean(opts && opts.stampTrueCopy);
      const trueCopyStyle = (opts && opts.trueCopyStyle) || "corner";
      const batesPrefix = String((opts && opts.batesPrefix) || "").replace(/[^A-Za-z0-9\-_]/g, "").slice(0, 12);
      const fillPlaceDate = Boolean(opts && opts.fillPlaceDate);
      const indexPlace = toWinAnsiSafe((opts && opts.indexPlace) || "Delhi").slice(0, 40) || "Delhi";
      const outPdf = await PDFDocument.create();
      const fontBold = await outPdf.embedFont(StandardFonts.TimesRomanBold);
      const fontReg = await outPdf.embedFont(StandardFonts.TimesRoman);
      const loadedSources = new Map();
      const bookmarks = [];

      for (let i = 0; i < subsetItems.length; i++) {
        const item = subsetItems[i];
        if (item.bookmark && item.bookmark.trim()) bookmarks.push({ title: item.bookmark.trim(), pageIndex: i });
        const hasDeskew = Math.abs(item.deskewAngle || 0) >= 0.1;
        const hasRedactions = Array.isArray(item.redactions) && item.redactions.length > 0;
        const forceReencode = Boolean(comp && !item.isDigital);

        let addedPage = null;
        if (item.file.isPdf && !hasDeskew && !hasRedactions && !forceReencode) {
          let src = loadedSources.get(item.file.id);
          if (!src) { src = await PDFDocument.load(item.file.bytes, { ignoreEncryption: true }); loadedSources.set(item.file.id, src); }
          const [copied] = await outPdf.copyPages(src, [item.pageIndexInFile]);
          if (item.rotation) copied.setRotation(degrees(((copied.getRotation().angle || 0) + item.rotation) % 360));
          outPdf.addPage(copied);
          addedPage = copied;
        } else if (item.file.isPdf) {
          // Preserve original page aspect/size (Legal/Letter/A4) with solid white fill
          const targetMax = comp ? comp.maxDim : 2200;
          const targetQual = comp ? comp.quality : 0.88;
          const pgObj = await item.file.pdfDoc.getPage(item.pageIndexInFile + 1);
          const baseVp = pgObj.getViewport({ scale: 1 });
          const sc = Math.min(2.2, Math.max(1.0, targetMax / Math.max(1, baseVp.width, baseVp.height)));
          const vp = pgObj.getViewport({ scale: sc });
          const raw = document.createElement("canvas");
          raw.width = Math.max(1, Math.round(vp.width));
          raw.height = Math.max(1, Math.round(vp.height));
          const rctx = raw.getContext("2d", { alpha: false });
          rctx.fillStyle = "#FFFFFF";
          rctx.fillRect(0, 0, raw.width, raw.height);
          await pgObj.render({ canvasContext: rctx, viewport: vp }).promise;

          const processed = renderProcessedCanvas(raw, raw.width, raw.height, item.rotation + item.deskewAngle, item.redactions, targetMax);
          if (comp && comp.grayscale) {
            const gctx = processed.getContext("2d");
            const imgd = gctx.getImageData(0, 0, processed.width, processed.height);
            const px = imgd.data;
            for (let pi = 0; pi < px.length; pi += 4) {
              const lum = Math.round(0.299 * px[pi] + 0.587 * px[pi + 1] + 0.114 * px[pi + 2]);
              px[pi] = px[pi + 1] = px[pi + 2] = lum;
            }
            gctx.putImageData(imgd, 0, 0);
          }
          const blob = await new Promise((r) => processed.toBlob(r, "image/jpeg", targetQual));
          const img = await outPdf.embedJpg(new Uint8Array(await blob.arrayBuffer()));
          const swap = Math.abs((((item.rotation || 0) % 360) + 360) % 360 - 90) < 45 || Math.abs((((item.rotation || 0) % 360) + 360) % 360 - 270) < 45;
          const pgW = swap ? baseVp.height : baseVp.width;
          const pgH = swap ? baseVp.width : baseVp.height;
          addedPage = outPdf.addPage([pgW, pgH]);
          addedPage.drawRectangle({ x: 0, y: 0, width: pgW, height: pgH, color: rgb(1, 1, 1) });
          const fit = Math.min(pgW / img.width, pgH / img.height);
          const w = img.width * fit;
          const h = img.height * fit;
          addedPage.drawImage(img, { x: (pgW - w) / 2, y: (pgH - h) / 2, width: w, height: h });
        } else {
          const url = URL.createObjectURL(new Blob([item.file.bytes], { type: "image/jpeg" }));
          let jpgBytes = item.file.bytes;
          let applyRot = item.rotation;
          try {
            if (hasDeskew || hasRedactions || item.rotation || comp) {
              const imgEl = await loadImageElement(url);
              const processed = renderProcessedCanvas(imgEl, imgEl.naturalWidth, imgEl.naturalHeight, item.rotation + item.deskewAngle, item.redactions, comp ? comp.maxDim : 2200);
              if (comp && comp.grayscale) {
                const gctx = processed.getContext("2d");
                const imgd = gctx.getImageData(0, 0, processed.width, processed.height);
                const px = imgd.data;
                for (let pi = 0; pi < px.length; pi += 4) {
                  const lum = Math.round(0.299 * px[pi] + 0.587 * px[pi + 1] + 0.114 * px[pi + 2]);
                  px[pi] = px[pi + 1] = px[pi + 2] = lum;
                }
                gctx.putImageData(imgd, 0, 0);
              }
              const blob = await new Promise((r) => processed.toBlob(r, "image/jpeg", comp ? comp.quality : 0.88));
              jpgBytes = new Uint8Array(await blob.arrayBuffer());
              applyRot = 0;
            }
          } finally { URL.revokeObjectURL(url); }
          addedPage = outPdf.addPage([595.28, 841.89]);
          addedPage.drawRectangle({ x: 0, y: 0, width: 595.28, height: 841.89, color: rgb(1, 1, 1) });
          const img = await outPdf.embedJpg(jpgBytes);
          const fit = Math.min((595.28 - 76) / img.width, (841.89 - 56) / img.height);
          const w = img.width * fit;
          const h = img.height * fit;
          addedPage.drawImage(img, { x: 48 + ((595.28 - 76) - w) / 2, y: 28 + ((841.89 - 56) - h) / 2, width: w, height: h });
          if (applyRot) addedPage.setRotation(degrees(applyRot));
        }

        // Optional Case No. Header at top-left
        if (caseHeader && addedPage) {
          const box = addedPage.getMediaBox();
          addedPage.drawText(caseHeader, { x: box.x + 14, y: box.y + box.height - 14, size: 8, font: fontReg, color: rgb(0.25, 0.28, 0.33) });
        }

        // Optional Annexure Stamp at top-right
        if (item.annexure && addedPage) {
          const box = addedPage.getMediaBox();
          const aLabel = toWinAnsiSafe(item.annexure.toUpperCase());
          if (aLabel) {
            const tw = fontBold.widthOfTextAtSize(aLabel, 10.5);
            const x0 = box.x + box.width - tw - 40;
            const y0 = box.y + box.height - 46;
            addedPage.drawRectangle({ x: x0, y: y0, width: tw + 14, height: 20, color: rgb(1, 1, 1), borderColor: rgb(0, 0, 0), borderWidth: 0.9 });
            addedPage.drawText(aLabel, { x: x0 + 7, y: y0 + 6, size: 10.5, font: fontBold, color: rgb(0, 0, 0) });
          }
        }
        // Optional TRUE COPY stamp ONLY on non-core Annexure pages
        if (wantTrueCopy && addedPage && !isCorePleadingTitle(`${item.bookmark || ""} ${item.file.name || ""}`)) {
          const box = addedPage.getMediaBox();
          if (trueCopyStyle === "diagonal") {
            addedPage.drawText("TRUE COPY", {
              x: box.x + box.width * 0.25,
              y: box.y + box.height * 0.42,
              size: 38,
              font: fontBold,
              color: rgb(0.76, 0.78, 0.82),
              rotate: degrees(35),
            });
          } else {
            const tcLbl = "TRUE COPY";
            const tcw = fontBold.widthOfTextAtSize(tcLbl, 8.5);
            const tx0 = box.x + box.width - tcw - 28;
            let ty0 = box.y + 22;
            addedPage.drawRectangle({ x: tx0, y: ty0, width: tcw + 12, height: 15, color: rgb(1, 1, 1), opacity: 0.92, borderColor: rgb(0.20, 0.24, 0.32), borderWidth: 0.7 });
            addedPage.drawText(tcLbl, { x: tx0 + 6, y: ty0 + 4.5, size: 8.2, font: fontBold, color: rgb(0.20, 0.24, 0.32) });
          }
        }
      }

      const contentCount = outPdf.getPageCount();
      if (includeIndex && bookmarks.length > 0) {
        const ml = 50, mr = 46, colSr = ml, colPart = ml + 42, colPg = ml + 412, colEnd = 595.28 - mr;
        const idxPages = [];
        const createIdxPage = (isFirst) => {
          const pg = outPdf.insertPage(idxPages.length, [595.28, 841.89]);
          idxPages.push(pg);
          const heading = isFirst ? "INDEX" : "INDEX (CONTD.)";
          const hw = fontBold.widthOfTextAtSize(heading, 14);
          pg.drawText(heading, { x: (595.28 - hw) / 2, y: 786, size: 14, font: fontBold });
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
        const drawFooter = (pg) => {
          pg.drawLine({ start: { x: colSr, y: 82 }, end: { x: colEnd, y: 82 }, thickness: 0.5, color: rgb(0.6, 0.6, 0.6) });
          if (fillPlaceDate) {
            const now = new Date();
            const dStr = `${String(now.getDate()).padStart(2, "0")}/${String(now.getMonth() + 1).padStart(2, "0")}/${now.getFullYear()}`;
            pg.drawText(`Place: ${indexPlace}`, { x: colSr, y: 66, size: 10.5, font: fontReg });
            pg.drawText(`Date: ${dStr}`, { x: colSr, y: 50, size: 10.5, font: fontReg });
          } else {
            pg.drawText("Date: ___________________", { x: colSr, y: 60, size: 11, font: fontReg });
          }
          const sig = "Advocate for Petitioner / Applicant";
          pg.drawText(sig, { x: colEnd - fontReg.widthOfTextAtSize(sig, 11), y: 60, size: 11, font: fontReg });
        };

        const cellW = colPg - colPart - 16;
        const rawRows = [];
        for (let k = 0; k < bookmarks.length; k++) {
          const title = bookmarks[k].title;
          if (!isWinAnsiSafe(title.replace(/₹/g, "Rs. "))) {
            const imgObj = await renderUnicodeLinePng(title, cellW, 11, false);
            const png = await outPdf.embedPng(imgObj.pngBytes);
            rawRows.push({ isImg: true, png, imgH: imgObj.heightPt, imgW: imgObj.widthPt, rowH: Math.max(24, imgObj.heightPt + 10), pageIndex: bookmarks[k].pageIndex, idx: k + 1 });
          } else {
            const wrapped = wrapPdfText(title, fontReg, 11, cellW).slice(0, 3);
            rawRows.push({ isImg: false, wrapped, rowH: Math.max(24, wrapped.length * 14 + 10), pageIndex: bookmarks[k].pageIndex, idx: k + 1 });
          }
        }
        let simPages = 1, simY = 724;
        rawRows.forEach((rm) => { if (simY - rm.rowH < 98) { simPages++; simY = 724; } simY -= rm.rowH; });
        const shift = skipIndexNum ? 0 : simPages;
        const finalEndPg = skipIndexNum ? contentCount : contentCount + simPages;

        let st = createIdxPage(true);
        rawRows.forEach((rm, k) => {
          if (st.y - rm.rowH < 98) { drawFooter(st.pg); st = createIdxPage(false); }
          const startPg = rm.pageIndex + 1 + shift;
          const nextPg = rawRows[k + 1] ? rawRows[k + 1].pageIndex + shift : finalEndPg;
          const endPg = Math.max(startPg, nextPg);
          const yBot = st.y - rm.rowH;
          st.pg.drawRectangle({ x: colSr, y: yBot, width: colEnd - colSr, height: rm.rowH, borderColor: rgb(0.2, 0.2, 0.2), borderWidth: 0.5 });
          st.pg.drawLine({ start: { x: colPart, y: yBot }, end: { x: colPart, y: st.y }, thickness: 0.5 });
          st.pg.drawLine({ start: { x: colPg, y: yBot }, end: { x: colPg, y: st.y }, thickness: 0.5 });
          st.pg.drawText(`${rm.idx}.`, { x: colSr + 10, y: st.y - 16, size: 11, font: fontReg });
          if (rm.isImg) st.pg.drawImage(rm.png, { x: colPart + 8, y: yBot + (rm.rowH - rm.imgH) / 2, width: rm.imgW, height: rm.imgH });
          else rm.wrapped.forEach((ln, li) => st.pg.drawText(ln, { x: colPart + 8, y: st.y - 16 - li * 14, size: 11, font: fontReg }));
          st.pg.drawText(startPg === endPg ? `${startPg}` : `${startPg} - ${endPg}`, { x: colPg + 8, y: st.y - 16, size: 11, font: fontReg });
          st.y = yBot;
        });
        drawFooter(st.pg);
        bookmarks.forEach((b) => { b.pageIndex += idxPages.length; });
        bookmarks.unshift({ title: "Index", pageIndex: 0 });
      }

      if ($("emOptPageNum").checked) {
        const allPages = outPdf.getPages();
        const idxSkipCount = includeIndex && skipIndexNum ? (allPages.length - contentCount) : 0;
        const denom = totalNumberedPages || (allPages.length - idxSkipCount);
        for (let i = idxSkipCount; i < allPages.length; i++) {
          const pg = allPages[i];
          const pgNum = startPageNumber + (i - idxSkipCount);
          const box = pg.getMediaBox();
          const rot = (((pg.getRotation().angle || 0) % 360) + 360) % 360;
          const label = batesPrefix ? `${batesPrefix}${String(pgNum).padStart(3, "0")}` : `Page ${pgNum} of ${denom}`;
          const fs = 9.5;
          const tw = fontBold.widthOfTextAtSize(label, fs);
          const yOff = subsetItems[i - idxSkipCount] && subsetItems[i - idxSkipCount].annexure ? 58 : 24;
          if (rot === 90) {
            const tx = box.x + yOff, ty = box.y + box.height - tw - 26;
            pg.drawRectangle({ x: tx - 11, y: ty - 5, width: 14, height: tw + 10, color: rgb(1, 1, 1) });
            pg.drawText(label, { x: tx, y: ty, size: fs, font: fontBold, color: rgb(0.08, 0.08, 0.08), rotate: degrees(90) });
          } else if (rot === 180) {
            const tx = box.x + tw + 26, ty = box.y + yOff;
            pg.drawRectangle({ x: tx - tw - 5, y: ty - 11, width: tw + 10, height: 14, color: rgb(1, 1, 1) });
            pg.drawText(label, { x: tx, y: ty, size: fs, font: fontBold, color: rgb(0.08, 0.08, 0.08), rotate: degrees(180) });
          } else if (rot === 270) {
            const tx = box.x + box.width - yOff, ty = box.y + tw + 26;
            pg.drawRectangle({ x: tx - 3, y: ty - tw - 5, width: 14, height: tw + 10, color: rgb(1, 1, 1) });
            pg.drawText(label, { x: tx, y: ty, size: fs, font: fontBold, color: rgb(0.08, 0.08, 0.08), rotate: degrees(270) });
          } else {
            const tx = box.x + box.width - tw - 26, ty = box.y + box.height - yOff;
            pg.drawRectangle({ x: tx - 5, y: ty - 3, width: tw + 10, height: 14, color: rgb(1, 1, 1) });
            pg.drawText(label, { x: tx, y: ty, size: fs, font: fontBold, color: rgb(0.08, 0.08, 0.08) });
          }
        }
      }

      if (includeBookmarks && bookmarks.length > 0) addBookmarksToPdf(outPdf, bookmarks);
      outPdf.setTitle(""); outPdf.setAuthor(""); outPdf.setSubject(""); outPdf.setCreator(""); outPdf.setProducer("");
      return { bytes: await outPdf.save(), pageCount: outPdf.getPageCount(), bookmarkCount: bookmarks.length };
    }

    function downloadBytes(bytes, filename) {
      const blob = new Blob([bytes], { type: "application/pdf" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    }

    async function fetchSorterWithTimeout(url, options) {
      if (typeof navigator !== "undefined" && navigator.onLine === false) {
        throw new Error("You are offline. Uncheck Auto-Sort to merge PDFs locally in your browser without internet.");
      }
      const controller = new AbortController();
      activeFetchController = controller;
      const timer = setTimeout(() => controller.abort(), SMART_API_TIMEOUT_MS);
      try {
        const res = await fetch(url, { ...options, signal: controller.signal });
        return res;
      } catch (err) {
        if (err && err.name === "AbortError") {
          throw new Error(exportCancelled ? "Cancelled by user." : "Auto-Sort server timed out while waking up. Please click Download again or uncheck Auto-Sort for plain local merge.");
        }
        throw new Error("Could not reach the Auto-Sort server. Please retry in a moment or uncheck Auto-Sort for plain local merge.");
      } finally {
        clearTimeout(timer);
        if (activeFetchController === controller) activeFetchController = null;
      }
    }

    function renderHomeSortReport(data, totalPages) {
      const wrap = $("emSortReport");
      if (!wrap) return;
      const modeBadge = $("emSortModeBadge");
      const warnBox = $("emSortWarnings");
      const tbody = $("emSortItemsBody");
      const items = Array.isArray(data.items) ? data.items : [];
      const warnings = Array.isArray(data.warnings) ? data.warnings : [];
      const dupCnt = Array.isArray(data.duplicates) ? data.duplicates.length : 0;
      const missCnt = Array.isArray(data.missing_items) ? data.missing_items.length : 0;
      const extraCnt = items.filter((it) => it && it.is_extra).length;

      const modeLabel = data.mode === "index_first"
        ? "Mode: index_first (INDEX moved to Page 1)"
        : "Mode: hierarchy_auto_index (Auto-generated Page-1 INDEX)";
      if (modeBadge) {
        modeBadge.textContent = `${modeLabel} · ${data.ai_used ? "AI" : "Rules"} · Missing: ${missCnt} · Dupes: ${dupCnt}${extraCnt ? ` · Extra: ${extraCnt}` : ""}`;
        modeBadge.className = `ek-size-badge ${missCnt > 0 ? "warn" : "ok"}`;
      }
      if ($("emSortReportTitle")) {
        $("emSortReportTitle").textContent = `Auto-Sort & Index Report${totalPages ? ` (${totalPages} pages)` : ""}`;
      }
      if (warnBox) {
        if (warnings.length) {
          const dupsList = Array.isArray(data.duplicates) ? data.duplicates : [];
          let dupIdxCursor = 0;
          warnBox.innerHTML = warnings
            .map((w) => {
              const sev = w.severity === "error" ? "error" : (w.severity === "info" ? "info" : "");
              if (w.code === "DUPLICATE_PAGE") {
                const uid = w.page_uid || (dupsList[dupIdxCursor] && dupsList[dupIdxCursor].page_uid) || "";
                dupIdxCursor++;
                const removed = uid && pendingRemoveUids.has(uid);
                return `<div class="ls-warn-item ${removed ? "resolved" : sev}" data-dup-uid="${escHtml(uid)}">
                  <span>${removed ? "✓ Removed from final PDF: " : ""}${escHtml(w.message)}</span>
                  ${uid ? `<button type="button" class="btn btn-secondary btn-xs em-btn-rm-dup" data-uid="${escHtml(uid)}">${removed ? "Undo" : "Remove Duplicate"}</button>` : ""}
                </div>`;
              }
              return `<div class="ls-warn-item ${sev}"><span>${escHtml(w.message)}</span></div>`;
            })
            .join("");
          warnBox.className = "ls-warnings";
          warnBox.querySelectorAll(".em-btn-rm-dup").forEach((btn) => {
            btn.addEventListener("click", () => {
              const uid = btn.dataset.uid;
              if (!uid) return;
              if (pendingRemoveUids.has(uid)) {
                pendingRemoveUids.delete(uid);
                setStatus("Restored duplicate page (note: Auto-Sort still skips exact duplicates unless unchecked).", "info");
              } else {
                pendingRemoveUids.add(uid);
                setStatus("Duplicate page queued for removal on next Download ✓", "ok");
              }
              renderHomeSortReport(data, totalPages);
            });
          });
        } else {
          warnBox.innerHTML = `<div class="em-sort-ok-line">No missing documents, duplicates, or extra files detected.</div>`;
          warnBox.className = "";
        }
      }
      if (tbody) {
        tbody.innerHTML = items
          .map((it) => {
            const roleBadge = it.is_extra ? "warn" : "ok";
            return `<tr>
              <td><span class="field-hint">${escHtml(it.page_range || "")}</span></td>
              <td><span class="ek-size-badge ${roleBadge}">${escHtml(it.role_label || it.role || "")}</span></td>
              <td>${escHtml(it.title || "")}</td>
              <td>${escHtml(it.annexure_label || "—")}</td>
            </tr>`;
          })
          .join("");
      }
      wrap.classList.remove("hidden");
    }

    function setDownloadHint(msg, type, withSpinner) {
      const hint = $("emDownloadHint");
      if (!hint) return;
      if (!msg) {
        hint.className = "em-dl-hint hidden";
        hint.innerHTML = "";
        return;
      }
      hint.className = "em-dl-hint" + (type ? " " + type : "");
      hint.innerHTML = (withSpinner ? '<span class="spinner" aria-hidden="true"></span>' : "") + `<span>${escHtml(msg)}</span>`;
    }

    function setDownloadBtnState(mode, hintMsg, btnText) {
      if (dlResetTimer) { clearTimeout(dlResetTimer); dlResetTimer = null; }
      const dl1 = $("emDownloadBtn");
      const dl2 = $("emDownloadBtn2");
      const buttons = [
        { el: dl1, idle: L("downloadBtn") },
        { el: dl2, idle: L("downloadBtn2") },
      ].filter((x) => x.el);

      if (mode === "busy") {
        buttons.forEach(({ el }) => {
          el.disabled = true;
          el.setAttribute("aria-busy", "true");
          el.classList.add("em-btn-progress");
          if (!el.style.getPropertyValue("--prog")) el.style.setProperty("--prog", "18%");
          el.innerHTML = `<span class="em-btn-prog-label"><span class="spinner" aria-hidden="true"></span> ${escHtml(btnText || "Processing…")}</span>`;
        });
        setDownloadHint(hintMsg || "Reading & classifying documents…", "", true);
      } else if (mode === "done") {
        buttons.forEach(({ el }) => {
          el.disabled = false;
          el.removeAttribute("aria-busy");
          el.classList.add("em-btn-progress", "is-done");
          el.style.setProperty("--prog", "100%");
          el.innerHTML = `<span class="em-btn-prog-label">Done ✓</span>`;
        });
        setDownloadHint(hintMsg || "Download started ✓", "ok", false);
        dlResetTimer = setTimeout(() => {
          setDownloadBtnState("idle", "");
        }, 2400);
      } else if (mode === "error") {
        buttons.forEach(({ el, idle }) => {
          el.disabled = filesList.length === 0;
          el.removeAttribute("aria-busy");
          el.classList.remove("em-btn-progress", "is-done");
          el.style.removeProperty("--prog");
          el.textContent = idle;
        });
        setDownloadHint(hintMsg || "Could not build PDF.", "err", false);
      } else {
        buttons.forEach(({ el, idle }) => {
          el.disabled = filesList.length === 0;
          el.removeAttribute("aria-busy");
          el.classList.remove("em-btn-progress", "is-done");
          el.style.removeProperty("--prog");
          el.textContent = idle;
        });
        setDownloadHint("", "", false);
        hideDownloadProgress();
      }
    }

    function extractFilenameFromResponse(res, fallbackName) {
      const hdr = res.headers.get("X-Output-Filename");
      if (hdr && hdr.trim()) return hdr.trim().replace(/[\\/:*?"<>|]/g, " ");
      const cd = res.headers.get("Content-Disposition") || "";
      const m = cd.match(/filename="?([^";]+)"?/i);
      if (m && m[1]) return m[1].trim().replace(/[\\/:*?"<>|]/g, " ");
      return fallbackName || "sorted_court_filing.pdf";
    }

    function hideDownloadProgress() {
      const wrap = $("emDlProgressWrap");
      const fill = $("emDlProgressFill");
      if (wrap) wrap.classList.add("hidden");
      if (fill) {
        fill.classList.remove("indeterminate");
        fill.style.width = "0%";
      }
    }

    function updateDownloadProgress(loadedBytes, totalBytes, etaText, pctOverride) {
      const wrap = $("emDlProgressWrap");
      const fill = $("emDlProgressFill");
      const lbl = $("emDlProgressLabel");
      const stats = $("emDlProgressStats");
      if (!wrap || !fill) return;
      wrap.classList.remove("hidden");
      const loadedMb = (loadedBytes / (1024 * 1024)).toFixed(2);
      if (totalBytes > 0) {
        const pct = pctOverride != null ? pctOverride : Math.min(100, Math.round((loadedBytes / totalBytes) * 100));
        const totalMb = (totalBytes / (1024 * 1024)).toFixed(2);
        fill.classList.remove("indeterminate");
        fill.style.width = `${pct}%`;
        if (lbl) lbl.textContent = pct >= 100 ? "Download complete ✓" : `Downloading ${pct}%…`;
        if (stats) stats.textContent = `${loadedMb} MB / ${totalMb} MB${etaText ? ` · ${etaText}` : ""}`;
        const dl1 = $("emDownloadBtn");
        const dl2 = $("emDownloadBtn2");
        if (pct < 100) {
          [dl1, dl2].filter(Boolean).forEach((el) => {
            el.classList.add("em-btn-progress");
            el.style.setProperty("--prog", `${pct}%`);
            el.innerHTML = `<span class="em-btn-prog-label">Processing ${pct}%…</span>`;
          });
        } else {
          [dl1, dl2].filter(Boolean).forEach((el) => {
            el.classList.add("em-btn-progress");
            el.style.setProperty("--prog", "100%");
            el.innerHTML = `<span class="em-btn-prog-label">Done ✓</span>`;
          });
        }
      } else {
        fill.classList.add("indeterminate");
        if (lbl) lbl.textContent = "Downloading court PDF…";
        if (stats) stats.textContent = `${loadedMb} MB downloaded`;
        const dl1 = $("emDownloadBtn");
        const dl2 = $("emDownloadBtn2");
        [dl1, dl2].filter(Boolean).forEach((el) => {
          el.innerHTML = `<span class="spinner" aria-hidden="true"></span><span>${loadedMb} MB…</span>`;
        });
      }
    }

    function formatEta(seconds) {
      if (!Number.isFinite(seconds) || seconds < 0) return "";
      if (seconds < 1) return "<1s left";
      if (seconds < 60) return `~${Math.ceil(seconds)}s left`;
      const m = Math.floor(seconds / 60);
      const s = Math.ceil(seconds % 60);
      return `~${m}m ${s}s left`;
    }

    async function readResponseWithProgress(res) {
      const contentLen = parseInt(res.headers.get("Content-Length") || "0", 10) || 0;
      if (!res.body || typeof res.body.getReader !== "function") {
        updateDownloadProgress(0, contentLen, "");
        const blob = await res.blob();
        updateDownloadProgress(blob.size, blob.size, "", 100);
        return blob;
      }

      const reader = res.body.getReader();
      const chunks = [];
      let received = 0;
      const samples = [{ t: performance.now(), b: 0 }];
      let lastUiUpdate = 0;

      updateDownloadProgress(0, contentLen, "");

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        if (value && value.byteLength) {
          chunks.push(value);
          received += value.byteLength;
          const now = performance.now();
          samples.push({ t: now, b: received });
          while (samples.length > 2 && now - samples[0].t > 1500) {
            samples.shift();
          }
          if (now - lastUiUpdate >= 60) {
            lastUiUpdate = now;
            let eta = "";
            if (contentLen > 0 && samples.length >= 2) {
              const dt = (now - samples[0].t) / 1000;
              const db = received - samples[0].b;
              if (dt > 0.08 && db > 0) {
                const bps = db / dt;
                eta = formatEta((contentLen - received) / bps);
              }
            }
            updateDownloadProgress(received, contentLen, eta);
          }
        }
      }

      updateDownloadProgress(received, contentLen || received, "", 100);
      return new Blob(chunks, { type: "application/pdf" });
    }

    function downloadBlob(blob, filename) {
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    }

    async function runHomeAutoSortAndDownload() {
      if (filesList.length > 30) {
        const msg = "Auto-Sort supports up to 30 files per bundle. Uncheck Auto-Sort for plain local merge.";
        setDownloadBtnState("error", msg);
        setStatus(msg, "err");
        return;
      }
      for (const f of filesList) {
        if (f.size > 25 * 1024 * 1024) {
          const msg = `${f.name} exceeds 25 MB Auto-Sort server limit. Uncheck Auto-Sort to merge locally.`;
          setDownloadBtnState("error", msg);
          setStatus(msg, "err");
          return;
        }
      }

      // Step 1: 0 ms instant spinner + live status
      setDownloadBtnState("busy", "Reading & classifying documents…", "Processing…");
      setStatus("Reading & classifying documents…", "info");
      let wakeTimer = setTimeout(() => {
        setDownloadHint("Waking up eMunshi server, almost ready…", "", true);
      }, 3000);

      const form = new FormData();
      form.append("use_ai", "true");
      form.append("annexure_style", ($("emAnnexPrefix") && $("emAnnexPrefix").value === "A") ? "alpha" : "P");
      form.append("case_profile", ($("emQuickBundleSelect") && $("emQuickBundleSelect").value) || "");
      filesList.forEach((f) => {
        // Non-PDF images are normalized to JPEG bytes by imageFileToInfo(); keep extension aligned for magic-byte check
        const uploadName = f.isPdf ? f.name : f.name.replace(/\.[^.]+$/, "") + ".jpg";
        const mime = f.isPdf ? "application/pdf" : "image/jpeg";
        form.append("files", new Blob([f.bytes], { type: mime }), uploadName);
      });

      let analyzeRes;
      try {
        analyzeRes = await fetchSorterWithTimeout(`${API_BASE}/api/legal-sort/analyze`, {
          method: "POST",
          body: form,
        });
      } finally {
        clearTimeout(wakeTimer);
        wakeTimer = null;
      }

      if (!analyzeRes.ok) {
        let msg = `Auto-Sort analysis failed (HTTP ${analyzeRes.status}).`;
        try {
          const j = await analyzeRes.json();
          if (j && j.detail) msg = j.detail;
        } catch (_) {}
        if (analyzeRes.status === 429) msg = "AI rate limit reached. Please wait a minute and retry, or uncheck Auto-Sort for local merge.";
        throw new Error(msg);
      }

      const data = await analyzeRes.json();
      const items = Array.isArray(data.items) ? data.items : [];
      renderHomeSortReport(data, "");
      if (data.compliance) renderCompliancePanel(data.compliance);
      if (data.filing_meta) renderQuickCopyBox(data.filing_meta);
      if (data.efiling_metadata) lastEfilingMetadata = data.efiling_metadata;
      if (data.case_checklist) renderQuickBundleChecklist(data.case_checklist);

      // Step 2: Reuse job_id with zero file re-upload
      setDownloadBtnState("busy", "Sorting, removing duplicates & building court PDF…", "Building PDF…");
      setStatus("Sorting, removing duplicates & building court PDF…", "info");
      const wantCompress = Boolean($("emOptCompress") && $("emOptCompress").checked);
      const wantOcr = Boolean($("emOptOcr") && $("emOptOcr").checked);
      const ocrLang = ($("emOcrLang") && $("emOcrLang").value) || "eng+hin";
      const wantStamp = Boolean($("emOptStampAnnex") && $("emOptStampAnnex").checked);
      const wantTrueCopy = Boolean($("emOptTrueCopy") && $("emOptTrueCopy").checked);
      const trueCopyStyle = ($("emTrueCopyStyle") && $("emTrueCopyStyle").value) || "corner";
      const batesPrefix = ($("emBatesPrefix") && $("emBatesPrefix").value.trim()) || "";
      const wantFillPlaceDate = Boolean($("emOptFillPlaceDate") && $("emOptFillPlaceDate").checked);
      const indexPlace = ($("emIndexPlace") && $("emIndexPlace").value.trim()) || "Delhi";
      const annexPrefix = ($("emAnnexPrefix") && $("emAnnexPrefix").value) || "P";
      const caseHeader = ($("emCaseHeader") && $("emCaseHeader").value.trim()) || "";
      const suggestedName = (data.filing_meta && data.filing_meta.output_filename) || "sorted_court_filing.pdf";

      const buildRes = await fetchSorterWithTimeout(`${API_BASE}/api/legal-sort/build`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          job_id: data.job_id,
          court_name: data.court_name || "",
          case_title: data.case_title || "",
          output_filename: suggestedName,
          item_order: items.map((it) => it.group_id),
          overrides: {},
          skip_duplicates: true,
          enable_pagination: true,
          replace_index: true,
          remove_page_uids: Array.from(pendingRemoveUids),
          rotate_pages: pendingRotateMap,
          stamp_annexures: wantStamp,
          annexure_prefix: annexPrefix,
          case_header: caseHeader,
          enable_ocr: wantOcr,
          ocr_lang: ocrLang,
          compress_to_mb: wantCompress ? currentMaxMb() : null,
          stamp_true_copy: wantTrueCopy,
          true_copy_style: trueCopyStyle,
          bates_prefix: batesPrefix,
          fill_index_place_date: wantFillPlaceDate,
          index_place: indexPlace,
        }),
      });
      if (!buildRes.ok) {
        let msg = `Could not build sorted PDF (HTTP ${buildRes.status}).`;
        try {
          const j = await buildRes.json();
          if (j && j.detail) msg = j.detail;
        } catch (_) {}
        throw new Error(msg);
      }

      const totalPages = buildRes.headers.get("X-Total-Pages") || "";
      const outFilename = extractFilenameFromResponse(buildRes, suggestedName);
      const ocrNotice = buildRes.headers.get("X-OCR-Notice") || "";
      const compressNote = buildRes.headers.get("X-Compress-Note") || "";
      renderHomeSortReport(data, totalPages);

      // Stream PDF bytes with live progress bar + rolling ETA; trigger Save ONLY at 100%
      setStatus("Downloading processed court PDF…", "info");
      const pdfBlob = await readResponseWithProgress(buildRes);
      downloadBlob(pdfBlob, outFilename);

      // Step 3: Confirmation badge + auto reset (clears progress bar via dlResetTimer)
      setDownloadBtnState("done", `Download started ✓ (${outFilename})`);
      const dupCnt = Array.isArray(data.duplicates) ? data.duplicates.length : 0;
      const missCnt = Array.isArray(data.missing_items) ? data.missing_items.length : 0;
      const modeShort = data.mode === "index_first" ? "INDEX moved to Page 1" : "Auto-generated Page-1 INDEX";
      const extras = [compressNote, ocrNotice].filter(Boolean).join(" · ");
      setStatus(
        `Downloaded ${outFilename} (${formatSize(pdfBlob.size)}${totalPages ? ` · ${totalPages} pages` : ""} · ${modeShort} · ${dupCnt} duplicate(s) skipped · ${missCnt} missing${extras ? ` · ${extras}` : ""}). Temp server files permanently deleted.`,
        "ok"
      );
      const rep = $("emSortReport");
      if (rep) rep.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }

    function buildSmartLocalFilename(items) {
      const hdr = ($("emCaseHeader") && $("emCaseHeader").value.trim()) || "";
      const titleSrc = (lastFilingMeta && lastFilingMeta.case_title) || hdr || ((items[0] && items[0].bookmark) || "");
      const clean = String(titleSrc || "")
        .replace(/\b(?:v\/s|versus|vs\.?)\b/gi, "_vs_")
        .replace(/[^A-Za-z0-9]+/g, "_")
        .replace(/^_+|_+$/g, "")
        .slice(0, 48);
      return clean ? `${clean}_FilingBundle_eMunshi.pdf` : "Court_FilingBundle_eMunshi.pdf";
    }

    function showProcessingSummary({ pages, origBytes, outBytes, bookmarks, filename }) {
      const card = $("emSummaryCard");
      if (!card) return;
      const pctReduced = origBytes > 0 && outBytes < origBytes ? Math.round(((origBytes - outBytes) / origBytes) * 100) : 0;
      if ($("emSumPages")) $("emSumPages").textContent = String(pages || 0);
      if ($("emSumSaved")) $("emSumSaved").textContent = `${pctReduced}%`;
      if ($("emSumBms")) $("emSumBms").textContent = String(bookmarks || 0);
      if ($("emSumFilename")) $("emSumFilename").textContent = `${filename} · ${formatSize(outBytes)}`;
      if ($("emSumFileBadge")) $("emSumFileBadge").textContent = "Done ✓";
      card.classList.remove("hidden");
    }

    async function exportFinalPdf() {
      if (!filesList.length || isExporting) return;
      isExporting = true;
      exportCancelled = false;
      let succeeded = false;
      let failedMsg = "";
      const origTotalBytes = filesList.reduce((s, f) => s + (f.size || 0), 0);

      try {
        if ($("emOptAutoSort") && $("emOptAutoSort").checked) {
          await runHomeAutoSortAndDownload();
          succeeded = true;
          return;
        }

        if ($("emSortReport")) $("emSortReport").classList.add("hidden");
        setDownloadBtnState("busy", "Assembling court-ready PDF locally in your browser…", "Processing 15%…");
        setStatus("Assembling court-ready PDF locally in your browser…", "info");
        if (!pagesList.length || pagesDirty) syncPagesFromFiles();
        if (!pagesList.length) {
          failedMsg = "No pages available to export.";
          setStatus(failedMsg, "err");
          return;
        }
        if (exportCancelled) return;

        // Embed custom bookmarks & Chamber Stamp directly onto corresponding pages before export
        const exportItems = pagesList.map((p) => ({ ...p }));
        customBookmarks.forEach((cb) => {
          const idx = Math.max(0, Math.min(exportItems.length - 1, (Number(cb.pageNum) || 1) - 1));
          if (cb.title && cb.title.trim() && !exportItems[idx].bookmark) exportItems[idx].bookmark = cb.title.trim();
        });
        if ($("emOptStampAnnex") && $("emOptStampAnnex").checked) {
          const pfx = ($("emAnnexPrefix") && $("emAnnexPrefix").value === "R") ? "R" : (($("emAnnexPrefix") && $("emAnnexPrefix").value === "C") ? "C" : "P");
          let seq = 0;
          const seenF = new Set();
          exportItems.forEach((it) => {
            if (seenF.has(it.file.id)) return;
            seenF.add(it.file.id);
            const tl = `${it.bookmark || ""} ${it.file.name || ""}`.toLowerCase();
            if (isCorePleadingTitle(tl)) return;
            seq++;
            it.annexure = `ANNEXURE ${pfx}-${seq}`;
          });
        }
        const chamber = window.eMunshiChamber ? window.eMunshiChamber.get() : null;
        const chamberHeader = chamber && chamber.enabled
          ? [chamber.stampText, chamber.enrolmentNo ? `Enrol: ${chamber.enrolmentNo}` : "", chamber.chamberAddress].filter(Boolean).join(" | ").slice(0, 120)
          : "";

        const maxBytes = currentMaxMb() * 1024 * 1024;
        const wantIndex = $("emOptIndex").checked;
        const skipIdxNum = $("emOptSkipIndex").checked;
        const wantBm = $("emOptBookmarks").checked;
        const wantCompress = Boolean($("emOptCompress") && $("emOptCompress").checked);
        const wantSmartSplit = Boolean($("emOptSmartSplit") && $("emOptSmartSplit").checked);
        const caseHeader = ($("emCaseHeader") && $("emCaseHeader").value.trim()) || chamberHeader;
        const baseOpts = {
          caseHeader,
          stampTrueCopy: Boolean($("emOptTrueCopy") && $("emOptTrueCopy").checked),
          trueCopyStyle: ($("emTrueCopyStyle") && $("emTrueCopyStyle").value) || "corner",
          batesPrefix: ($("emBatesPrefix") && $("emBatesPrefix").value.trim()) || "",
          fillPlaceDate: Boolean($("emOptFillPlaceDate") && $("emOptFillPlaceDate").checked),
          indexPlace: ($("emIndexPlace") && $("emIndexPlace").value.trim()) || "Delhi",
        };

        updateDownloadProgress(1, 3, "Building PDF…", 35);
        let full = await buildSubsetPdfBytes(exportItems, wantIndex, 1, 0, wantBm, skipIdxNum, baseOpts);
        if (exportCancelled) return;
        let compressedNote = "";
        if (wantCompress && full.bytes.length > maxBytes) {
          setDownloadBtnState("busy", `Compressing heavy scans to fit ${currentMaxMb()} MB limit…`, "Processing 65%…");
          updateDownloadProgress(2, 3, "Compressing…", 65);
          const pass1 = await buildSubsetPdfBytes(exportItems, wantIndex, 1, 0, wantBm, skipIdxNum, { ...baseOpts, compress: { maxDim: 1400, quality: 0.65, grayscale: false } });
          if (pass1.bytes.length < full.bytes.length) full = pass1;
          if (full.bytes.length > maxBytes) {
            const pass2 = await buildSubsetPdfBytes(exportItems, wantIndex, 1, 0, wantBm, skipIdxNum, { ...baseOpts, compress: { maxDim: 1150, quality: 0.50, grayscale: true } });
            if (pass2.bytes.length < full.bytes.length) full = pass2;
          }
          compressedNote = ` · Compressed to ${formatSize(full.bytes.length)}`;
        }
        if (exportCancelled) return;
        updateDownloadProgress(full.bytes.length, full.bytes.length, "", 100);
        const ocrNotice = ($("emOptOcr") && $("emOptOcr").checked) ? " · OCR requires server Auto-Sort mode" : "";
        const smartName = buildSmartLocalFilename(exportItems);
        if (full.bytes.length <= maxBytes || exportItems.length <= 1) {
          downloadBytes(full.bytes, smartName);
          showProcessingSummary({ pages: full.pageCount, origBytes: origTotalBytes, outBytes: full.bytes.length, bookmarks: full.bookmarkCount, filename: smartName });
          setDownloadBtnState("done", "Done ✓");
          setStatus(`Downloaded ${smartName} (${formatSize(full.bytes.length)} · ${full.pageCount} pages · ${full.bookmarkCount} bookmarks${compressedNote}${ocrNotice}). Processed locally.`, "ok");
          succeeded = true;
          return;
        }

        // Auto-Split by Size — annexure-aware (never breaks an annexure/file mid-way when possible!)
        const chunks = [];
        if (wantSmartSplit) {
          const avgPerPage = full.bytes.length / exportItems.length;
          const maxPages = Math.max(1, Math.floor((maxBytes * 0.9) / Math.max(1, avgPerPage)));
          let cur = [];
          let i = 0;
          while (i < exportItems.length) {
            const fId = exportItems[i].file.id;
            const grp = [];
            while (i < exportItems.length && exportItems[i].file.id === fId && !exportItems[i].splitAnnexure) {
              grp.push(exportItems[i++]);
            }
            if (!grp.length) grp.push(exportItems[i++]);
            if (cur.length > 0 && cur.length + grp.length > maxPages) {
              chunks.push(cur);
              cur = [];
            }
            cur.push(...grp);
          }
          if (cur.length) chunks.push(cur);
        } else {
          const avgPerPage = full.bytes.length / exportItems.length;
          const pagesPerVol = Math.max(1, Math.floor((maxBytes * 0.9) / Math.max(1, avgPerPage)));
          for (let start = 0; start < exportItems.length; start += pagesPerVol) {
            chunks.push(exportItems.slice(start, Math.min(exportItems.length, start + pagesPerVol)));
          }
        }
        let cursor = 0;
        let totalVolBytes = 0;
        for (let v = 0; v < chunks.length; v++) {
          const ch = chunks[v];
          const part = await buildSubsetPdfBytes(
            ch, wantIndex && v === 0, cursor + 1, exportItems.length, wantBm, skipIdxNum,
            wantCompress ? { ...baseOpts, compress: { maxDim: 1400, quality: 0.65, grayscale: false } } : baseOpts
          );
          totalVolBytes += part.bytes.length;
          downloadBytes(part.bytes, smartName.replace(/\.pdf$/i, `_Vol${v + 1}.pdf`));
          cursor += ch.length;
        }
        showProcessingSummary({ pages: exportItems.length, origBytes: origTotalBytes, outBytes: totalVolBytes, bookmarks: full.bookmarkCount, filename: `${chunks.length} volumes` });
        setDownloadBtnState("done", "Done ✓");
        setStatus(`Bundle exceeded ${currentMaxMb()} MB — split cleanly into ${chunks.length} volume PDF(s)${wantSmartSplit ? " (annexures kept intact)" : ""}${ocrNotice}.`, "ok");
        succeeded = true;
      } catch (err) {
        console.error(err);
        hideDownloadProgress();
        failedMsg = err.message || "Unexpected error";
        setStatus("Could not build PDF: " + failedMsg, "err");
      } finally {
        isExporting = false;
        if (!succeeded && failedMsg) setDownloadBtnState("error", failedMsg);
        else if (!succeeded) setDownloadBtnState("idle", "");
      }
    }

    $("emDownloadBtn").addEventListener("click", exportFinalPdf);
    $("emDownloadBtn2").addEventListener("click", exportFinalPdf);
    if ($("emEmptyCtaBtn")) $("emEmptyCtaBtn").addEventListener("click", () => fileInput.click());
    if ($("emCancelProcBtn")) $("emCancelProcBtn").addEventListener("click", cancelActiveOperation);
    if ($("emCancelScanBtn")) $("emCancelScanBtn").addEventListener("click", cancelActiveOperation);
    if ($("emPresetSelect")) $("emPresetSelect").addEventListener("change", () => applyCourtPresetConfig($("emPresetSelect").value));
    if ($("emCompTargetSlider")) $("emCompTargetSlider").addEventListener("input", () => {
      if ($("emCompTargetVal")) $("emCompTargetVal").textContent = `${$("emCompTargetSlider").value} MB`;
      updateSizePill();
    });
    if ($("emFit20Btn")) $("emFit20Btn").addEventListener("click", () => {
      if ($("emCompTargetSlider")) $("emCompTargetSlider").value = "20";
      if ($("emCompTargetVal")) $("emCompTargetVal").textContent = "20 MB";
      if ($("emOptCompress")) $("emOptCompress").checked = true;
      updateSizePill();
    });
    if ($("emFit10Btn")) $("emFit10Btn").addEventListener("click", () => {
      if ($("emCompTargetSlider")) $("emCompTargetSlider").value = "10";
      if ($("emCompTargetVal")) $("emCompTargetVal").textContent = "10 MB";
      if ($("emOptCompress")) $("emOptCompress").checked = true;
      updateSizePill();
    });
    if ($("emFixAllRotBtn")) $("emFixAllRotBtn").addEventListener("click", async () => {
      if (!filesList.length) { setStatus("Upload PDFs/scans first to fix rotations.", "info"); return; }
      if (!pagesList.length || pagesDirty) syncPagesFromFiles();
      pushUndoSnapshot("Fix All Rotations");
      let fixed = 0;
      for (const p of pagesList) {
        if (p.file.isPdf && p.file.pdfDoc) {
          try {
            const pg = await p.file.pdfDoc.getPage(p.pageIndexInFile + 1);
            const vp = pg.getViewport({ scale: 1 });
            if (vp.width > vp.height * 1.18) { p.rotation = (p.rotation + 90) % 360; fixed++; }
          } catch (_) {}
        }
        if (Math.abs(p.deskewAngle || 0) >= 0.5) fixed++;
      }
      if ($("emOptDeskew")) $("emOptDeskew").checked = true;
      $("emPreviewWrap").classList.remove("hidden");
      renderPageGrid();
      setStatus(fixed ? `Fixed orientation on ${fixed} page(s) (with Undo available).` : "All pages already look consistently oriented.", "ok");
    });
    if ($("emCleanDupBlankBtn")) $("emCleanDupBlankBtn").addEventListener("click", async () => {
      if (!filesList.length) { setStatus("Upload files first to scan for blanks & duplicates.", "info"); return; }
      if (!pagesList.length || pagesDirty) syncPagesFromFiles();
      const seen = new Set();
      let blankCnt = 0, dupCnt = 0;
      for (const p of pagesList) {
        p.flagBlank = false;
        p.flagDup = false;
        const key = `${p.file.size}:${p.file.pageCount}:${p.pageIndexInFile}`;
        if (p.file.isPdf && p.file.pdfDoc) {
          try {
            const pg = await p.file.pdfDoc.getPage(p.pageIndexInFile + 1);
            const tc = await pg.getTextContent();
            const txt = tc.items.map((it) => it.str).join("").replace(/\s+/g, " ").trim().toLowerCase();
            if (txt.length >= 25) {
              if (seen.has(txt)) { p.flagDup = true; dupCnt++; }
              else seen.add(txt);
            } else {
              const vp = pg.getViewport({ scale: 0.25 });
              const c = document.createElement("canvas");
              c.width = Math.max(8, Math.round(vp.width));
              c.height = Math.max(8, Math.round(vp.height));
              const ctx = c.getContext("2d", { willReadFrequently: true });
              ctx.fillStyle = "#FFFFFF"; ctx.fillRect(0, 0, c.width, c.height);
              await pg.render({ canvasContext: ctx, viewport: vp }).promise;
              const d = ctx.getImageData(0, 0, c.width, c.height).data;
              let dark = 0;
              for (let i = 0; i < d.length; i += 4) if (0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2] < 180) dark++;
              if (dark / (c.width * c.height) < 0.002) { p.flagBlank = true; blankCnt++; }
            }
          } catch (_) {}
        } else if (seen.has(key)) { p.flagDup = true; dupCnt++; }
        else seen.add(key);
      }
      $("emPreviewWrap").classList.remove("hidden");
      renderPageGrid();
      const bar = $("emLocalCleanBar");
      const msg = $("emLocalCleanMsg");
      if (bar && msg) {
        if (blankCnt + dupCnt > 0) {
          msg.textContent = `Found ${blankCnt} blank and ${dupCnt} duplicate page(s) highlighted in Preview.`;
          bar.classList.remove("hidden");
        } else {
          bar.classList.add("hidden");
          setStatus("Clean bundle — zero blank or duplicate pages detected ✓", "ok");
        }
      }
    });
    if ($("emRemoveAllFlaggedBtn")) $("emRemoveAllFlaggedBtn").addEventListener("click", () => {
      const flagged = pagesList.filter((p) => p.flagBlank || p.flagDup).length;
      if (!flagged) return;
      pushUndoSnapshot(`Removed ${flagged} blank/dup page(s)`);
      pagesList = pagesList.filter((p) => !p.flagBlank && !p.flagDup);
      if ($("emLocalCleanBar")) $("emLocalCleanBar").classList.add("hidden");
      renderPageGrid();
      if (window.eMunshiToast) {
        window.eMunshiToast(`Removed ${flagged} blank/duplicate page(s) — Undo`, { type: "ok", durationMs: 5000, actionLabel: "Undo", onAction: performUndo });
      }
    });
    if ($("emCopyIndexTextBtn")) $("emCopyIndexTextBtn").addEventListener("click", () => {
      const bms = getActiveBookmarks();
      if (!bms.length) { setStatus("No bookmarks/Index entries to copy yet.", "info"); return; }
      const lines = ["INDEX", "S.No. | Particulars | Page No."];
      bms.forEach((b, i) => lines.push(`${i + 1}. | ${b.title} | ${b.pageIndex + 1}`));
      copyTextWithFeedback(lines.join("\n"), $("emCopyIndexTextBtn"));
    });
    if ($("emCompareBtn")) $("emCompareBtn").addEventListener("click", async () => {
      if (!filesList.length) { setStatus("Upload a PDF or scan first to compare Before/After.", "info"); return; }
      if (!pagesList.length || pagesDirty) syncPagesFromFiles();
      const target = pagesList.find((p) => p.uid === selectedPageUid) || pagesList[0];
      if (!target || !window.eMunshiOpenCompare) return;
      let beforeCanvas = null;
      if (target.file.isPdf && target.file.pdfDoc) {
        const pg = await target.file.pdfDoc.getPage(target.pageIndexInFile + 1);
        const vp = pg.getViewport({ scale: 1.0 });
        beforeCanvas = document.createElement("canvas");
        beforeCanvas.width = Math.round(vp.width); beforeCanvas.height = Math.round(vp.height);
        const ctx = beforeCanvas.getContext("2d", { alpha: false });
        ctx.fillStyle = "#FFFFFF"; ctx.fillRect(0, 0, beforeCanvas.width, beforeCanvas.height);
        await pg.render({ canvasContext: ctx, viewport: vp }).promise;
      } else {
        const url = URL.createObjectURL(new Blob([target.file.bytes], { type: "image/jpeg" }));
        try {
          const im = await loadImageElement(url);
          beforeCanvas = renderProcessedCanvas(im, im.naturalWidth, im.naturalHeight, 0, null, 900);
        } finally { URL.revokeObjectURL(url); }
      }
      const afterCanvas = renderProcessedCanvas(beforeCanvas, beforeCanvas.width, beforeCanvas.height, target.rotation + target.deskewAngle, target.redactions, 900);
      const q = ($("emOptCompress") && $("emOptCompress").checked) ? 0.52 : 0.90;
      window.eMunshiOpenCompare(beforeCanvas.toDataURL("image/jpeg", 0.94), afterCanvas.toDataURL("image/jpeg", q), `Original vs Deskew (${formatAngle(target.deskewAngle)}) / Compression (q=${Math.round(q * 100)}%)`);
    });
    // Origin-aware Chamber Stamp Popover (localStorage)
    const chBtn = $("emChamberStampBtn");
    const chPop = $("emChamberPopover");
    if (chBtn && chPop) {
      chBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        const cur = window.eMunshiChamber ? window.eMunshiChamber.get() : {};
        if ($("emChEnrol")) $("emChEnrol").value = cur.enrolmentNo || "";
        if ($("emChAddr")) $("emChAddr").value = cur.chamberAddress || "";
        if ($("emChText")) $("emChText").value = cur.stampText || "TRUE COPY / SELF-ATTESTED";
        if ($("emChEnable")) $("emChEnable").checked = Boolean(cur.enabled);
        chPop.style.transformOrigin = "top right";
        chPop.classList.toggle("hidden");
      });
      if ($("emChClose")) $("emChClose").addEventListener("click", () => chPop.classList.add("hidden"));
      if ($("emChSave")) $("emChSave").addEventListener("click", () => {
        if (window.eMunshiChamber) {
          window.eMunshiChamber.save({
            enabled: Boolean($("emChEnable") && $("emChEnable").checked),
            enrolmentNo: ($("emChEnrol") && $("emChEnrol").value.trim()) || "",
            chamberAddress: ($("emChAddr") && $("emChAddr").value.trim()) || "",
            stampText: ($("emChText") && $("emChText").value.trim()) || "TRUE COPY / SELF-ATTESTED",
          });
        }
        chPop.classList.add("hidden");
        setStatus("Saved Chamber Stamp preset privately in browser localStorage ✓", "ok");
      });
      document.addEventListener("click", (e) => {
        if (!chPop.classList.contains("hidden") && !chPop.contains(e.target) && e.target !== chBtn) {
          chPop.classList.add("hidden");
        }
      });
    }
    const shortcutsFoot = document.getElementById("btnOpenShortcuts");
    if (shortcutsFoot) shortcutsFoot.addEventListener("click", () => {
      const h = document.getElementById("uxHelpModal");
      if (h) h.classList.remove("hidden");
    });

    // Expose clean API for Global Keyboard Shortcut Manager & Command Palette
    window.eMunshiDeskApi = {
      undo: performUndo,
      redo: performRedo,
      cancelActive: cancelActiveOperation,
      triggerUpload: () => fileInput.click(),
      triggerDownload: () => { if (filesList.length) exportFinalPdf(); },
      applyCourtPreset: applyCourtPresetConfig,
      hasSelectedPage: () => Boolean(selectedPageUid && pagesList.some((p) => p.uid === selectedPageUid)),
      deleteSelected: () => {
        if (!filesList.length) return false;
        if (selectedPageUid && !$("emPreviewWrap").classList.contains("hidden")) {
          const i = pagesList.findIndex((p) => p.uid === selectedPageUid);
          if (i >= 0) {
            pushUndoSnapshot(`Removed Page ${i + 1}`);
            pagesList.splice(i, 1);
            selectedPageUid = pagesList[Math.min(i, pagesList.length - 1)] ? pagesList[Math.min(i, pagesList.length - 1)].uid : null;
            renderPageGrid();
            if (window.eMunshiToast) window.eMunshiToast("Page removed — Undo", { type: "info", durationMs: 5000, actionLabel: "Undo", onAction: performUndo });
            return true;
          }
        }
        return false;
      },
      navigatePage: (delta) => {
        if ($("emPreviewWrap").classList.contains("hidden") || !pagesList.length) return false;
        let idx = pagesList.findIndex((p) => p.uid === selectedPageUid);
        idx = idx < 0 ? 0 : Math.max(0, Math.min(pagesList.length - 1, idx + delta));
        selectedPageUid = pagesList[idx].uid;
        renderPageGrid();
        const card = panel.querySelector(`.em-page-card[data-uid="${selectedPageUid}"]`);
        if (card) card.scrollIntoView({ behavior: "smooth", block: "nearest" });
        return true;
      },
      reorderSelected: (delta) => {
        if ($("emPreviewWrap").classList.contains("hidden") || !pagesList.length || !selectedPageUid) return false;
        const idx = pagesList.findIndex((p) => p.uid === selectedPageUid);
        const nxt = idx + delta;
        if (idx < 0 || nxt < 0 || nxt >= pagesList.length) return false;
        pushUndoSnapshot("Reordered page");
        [pagesList[idx], pagesList[nxt]] = [pagesList[nxt], pagesList[idx]];
        renderPageGrid();
        return true;
      },
      rotateSelected: (deg) => {
        if (!pagesList.length || !selectedPageUid) return false;
        const p = pagesList.find((x) => x.uid === selectedPageUid);
        if (!p) return false;
        pushUndoSnapshot("Rotated page");
        p.rotation = (p.rotation + deg + 360) % 360;
        updatePageCardVisuals(p);
        return true;
      },
      zoomSelected: () => {
        const p = pagesList.find((x) => x.uid === selectedPageUid);
        if (!p || !window.eMunshiOpenZoom) return;
        const img = panel.querySelector(`img[data-uid="${p.uid}"]`);
        if (img && img.src) window.eMunshiOpenZoom(img.src, `Page ${pagesList.indexOf(p) + 1} — ${p.file.name}`);
      },
    };
    if ($("emStampPreviewBtn")) $("emStampPreviewBtn").addEventListener("click", applyBulkAnnexureStampsInPreview);
    if ($("emQuickBundleSelect")) $("emQuickBundleSelect").addEventListener("change", () => {
      const selId = $("emQuickBundleSelect").value;
      if (selId && CASE_PROFILES[selId] && $("emAnnexPrefix")) {
        const dp = CASE_PROFILES[selId].default_prefix || CASE_PROFILES[selId].prefix;
        if (dp && Array.from($("emAnnexPrefix").options).some((o) => o.value === dp)) {
          $("emAnnexPrefix").value = dp;
        }
      }
      renderQuickBundleChecklist(selId && lastCaseChecklist && lastCaseChecklist.profile_id === selId ? lastCaseChecklist : null);
    });
    panel.querySelectorAll(".em-qc-copy").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tgt = $(btn.dataset.qcTarget);
        copyTextWithFeedback(tgt ? tgt.value : "", btn);
      });
    });
    const openKit = () => window.dispatchEvent(new CustomEvent("emunshi:openkit"));
    if ($("emOpenKitBtn")) $("emOpenKitBtn").addEventListener("click", openKit);
    if ($("emOpenKitBtn2")) $("emOpenKitBtn2").addEventListener("click", openKit);

    // ---------- e-Filing Data Review & Auto-Fill Modal ----------
    const AF_KEYS = [
      "petitioner_name", "petitioner_address", "petitioner_mobile", "petitioner_email",
      "respondent_name", "respondent_address",
      "court_name", "case_type", "acts_sections", "subject", "prayer_summary",
      "advocate_name", "advocate_mobile", "advocate_email", "enrollment_no",
    ];
    function populateAutoFillModal(meta, hintText) {
      const src = meta || {};
      const fm = lastFilingMeta || {};
      AF_KEYS.forEach((k) => {
        const el = $(`emAf_${k}`);
        if (!el) return;
        let val = src[k] || "";
        if (!val && fm[k]) val = fm[k];
        el.value = val;
      });
      const hint = $("emAfHintNote");
      if (hint) {
        if (hintText) { hint.textContent = hintText; hint.classList.remove("hidden"); }
        else hint.classList.add("hidden");
      }
      $("emAutoFillModal").classList.remove("hidden");
    }
    function closeAutoFillModal() {
      $("emAutoFillModal").classList.add("hidden");
    }
    async function openAutoFillReview() {
      if (lastEfilingMetadata) {
        populateAutoFillModal(lastEfilingMetadata, "");
        return;
      }
      // If files are loaded and Auto-Sort hasn't run yet, offer instant extraction via /api/legal-sort/analyze
      if (filesList.length > 0 && filesList.length <= 30) {
        try {
          setStatus("Extracting structured e-Courts metadata…", "info");
          const form = new FormData();
          form.append("use_ai", "true");
          form.append("annexure_style", ($("emAnnexPrefix") && $("emAnnexPrefix").value === "A") ? "alpha" : "P");
          form.append("case_profile", ($("emQuickBundleSelect") && $("emQuickBundleSelect").value) || "");
          filesList.forEach((f) => {
            const uploadName = f.isPdf ? f.name : f.name.replace(/\.[^.]+$/, "") + ".jpg";
            const mime = f.isPdf ? "application/pdf" : "image/jpeg";
            form.append("files", new Blob([f.bytes], { type: mime }), uploadName);
          });
          const res = await fetchSorterWithTimeout(`${API_BASE}/api/legal-sort/analyze`, { method: "POST", body: form });
          if (res.ok) {
            const data = await res.json();
            if (data.efiling_metadata) lastEfilingMetadata = data.efiling_metadata;
            if (data.filing_meta) renderQuickCopyBox(data.filing_meta);
            if (data.compliance) renderCompliancePanel(data.compliance);
            if (data.case_checklist) renderQuickBundleChecklist(data.case_checklist);
            setStatus("Extracted e-Courts details. Review & click 'Copy Payload & Open e-Filing 3.0'.", "ok");
            populateAutoFillModal(lastEfilingMetadata || {}, "");
            return;
          }
        } catch (_) {}
      }
      populateAutoFillModal(lastFilingMeta || {}, "Tip: Upload PDFs and run Auto-Sort to extract fields automatically, or edit fields manually below.");
    }
    if ($("emAutoFillBtn")) $("emAutoFillBtn").addEventListener("click", openAutoFillReview);
    if ($("emAutoFillBtn2")) $("emAutoFillBtn2").addEventListener("click", openAutoFillReview);
    if ($("emAfModalClose")) $("emAfModalClose").addEventListener("click", closeAutoFillModal);
    if ($("emAfModalCancel")) $("emAfModalCancel").addEventListener("click", closeAutoFillModal);
    if ($("emAfModalBackdrop")) $("emAfModalBackdrop").addEventListener("click", closeAutoFillModal);
    if ($("emAfExtHelpToggle")) $("emAfExtHelpToggle").addEventListener("click", () => {
      const h = $("emAfExtHelp");
      if (h) h.classList.toggle("hidden");
    });
    panel.querySelectorAll(".em-af-copy").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tgt = $(btn.dataset.afCopy);
        copyTextWithFeedback(tgt ? tgt.value : "", btn);
      });
    });
    if ($("emAfCopyAndOpen")) $("emAfCopyAndOpen").addEventListener("click", () => {
      const fields = {};
      AF_KEYS.forEach((k) => {
        const el = $(`emAf_${k}`);
        fields[k] = el ? el.value.trim() : "";
      });
      const payload = JSON.stringify({
        __type: "__EMUNSHI_EFILING_V1__",
        version: 1,
        exported_at: new Date().toISOString(),
        fields,
      }, null, 2);
      const done = () => {
        setStatus("Copied __EMUNSHI_EFILING_V1__ payload to clipboard & opened filing.ecourts.gov.in/pdedev/.", "ok");
        const btn = $("emAfCopyAndOpen");
        if (btn) {
          const old = btn.textContent;
          btn.textContent = "Copied & Opened ✓";
          setTimeout(() => { btn.textContent = old; }, 2000);
        }
        window.open("https://filing.ecourts.gov.in/pdedev/", "_blank", "noopener,noreferrer");
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(payload).then(done).catch(done);
      } else {
        const ta = document.createElement("textarea");
        ta.value = payload;
        document.body.appendChild(ta);
        ta.select();
        try { document.execCommand("copy"); } catch (_) {}
        ta.remove();
        done();
      }
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => waitForPdfLibs(40));
  } else {
    waitForPdfLibs(40);
  }
})();
