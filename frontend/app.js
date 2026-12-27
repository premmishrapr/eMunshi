/* eMunshi — Core App Controller (Vanilla JS)
   Bilingual English / हिंदी UI (persisted in localStorage), Judgment Finder,
   6-Tool Intern & Student Desk (with persisted Diary Profile + Entries),
   Client-Side PDF Text Extraction (pdf.js), Render Cold-Start Resilience,
   300ms Debounced Search, Skeleton Loaders, Empty States & 90s API Timeout/Retry. */

(function () {
  "use strict";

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

  const DIARY_STORAGE_KEY = "emunshi_internship_diary_v1";
  const DIARY_PROFILE_KEY = "emunshi_internship_profile_v1";
  const LANG_STORAGE_KEY = "emunshi_lang_v1";
  const API_TIMEOUT_MS = 90000;
  const HEALTH_PING_TIMEOUT_MS = 15000;
  const HEALTH_RETRY_DELAY_MS = 5000;
  const HEALTH_MAX_RETRIES = 6;
  const INTERN_MAX_TEXT_CHARS = 25000;
  const INTERN_SCANNED_TEXT_THRESHOLD = 40;
  const INTERN_VISION_MAX_PAGES = 6;
  const INTERN_VISION_THUMB_WIDTH = 600;
  const INTERN_VISION_JPEG_QUALITY = 0.68;
  const PDFJS_WORKER_URL = "https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js";

  const I18N = {
    en: {
      brandSub: "Indian Court e-Filing & Document Desk",
      privacyBanner: "🔒 Zero-Retention Privacy: PDFs are processed directly in your browser. Any AI/export temp files are permanently deleted instantly.",
      tabFiling: "e-Filing Desk",
      tabSmartSort: "🧠 Auto-Sort & Index",
      tabFilingKit: "📋 e-Filing Ready Kit",
      lsHeading: "Smart Auto-Sort & Auto-Index Engine",
      lsDesc: "Upload any mixed court PDFs or scans (with or without an Index). Automatically classifies legal roles, skips exact/near-duplicate scans, sorts chronologically, builds an exact court-ready Page-1 INDEX, stamps Page X of N, and embeds PDF Bookmarks.",
      tabJudgments: "⚖️ Judgment Finder",
      tabIntern: "🎓 Intern & Student Desk",
      ekHeading: "e-Filing Ready Kit",
      ekDesc: "One-click copy panel aligned with eCourts e-Filing tabs, plus sanitized PDF auto-renaming and ZIP bundling. Prepare everything here, then paste directly onto the official portal.",
      ekOpenPortal: "Open eCourts e-Filing ↗",
      ekSafetyNote: "🔒 Never enter eCourts passwords, OTPs, or CAPTCHAs here. Party details stay in memory only (not saved to localStorage) and clear when you refresh.",
      ekTabParties: "1. Litigant / Party Details",
      ekTabCase: "2. Case & Act Details",
      ekTabPrayer: "3. Cause of Action / Valuation / Prayer",
      ekPetTitle: "Petitioner / Plaintiff",
      ekResTitle: "Respondent / Defendant",
      ekBundleTitle: "PDF Bundle Checklist & Auto-Rename",
      ekBundleSub: "Add your finalized PDFs (up to 15 files, 25 MB server limit each). Auto-renames to eCourts-friendly names (01_Index.pdf, 02_Plaint_Memo.pdf, 03_Vakalatnama.pdf, 04_Affidavit.pdf, 05_Annexures.pdf) and flags files over 15 MB.",
      ekEmptyTitle: "No PDFs added to kit yet",
      ekEmptySub: "Select your prepared PDFs above to preview eCourts-ready filenames, check 15–20 MB upload limits, and download a ZIP bundle with 00_Filing_Checklist.txt.",
      ekDownloadZip: "⬇ Download e-Filing ZIP",
      uploadHeading: "Prepare Court-Ready e-Filing PDF",
      uploadDesc: "Loading instant local PDF engine…",
      pricingBar: "Free Launch Beta — Zero Storage, Unlimited Trial",
      footerNote: "Built for Advocates & Court Clerks · Strict Zero-Retention Architecture",
      footerPrivacy: "Privacy Policy",
      footerTerms: "Terms & Disclaimer",
      modalClose: "Close",
      // Judgment Finder
      jdgHeading: "Judgment Finder & Case Law Compilation",
      jdgDesc: "Search verified Indian Supreme Court & High Court judgments by case facts or exact citation using Gemini Search Grounding and our curated landmark library.",
      jdgModeFacts: "By Case Facts",
      jdgModeName: "By Judgment Name / Citation",
      jdgFactsPh: "e.g., cheque bounce security cheque defence 138 NI Act",
      jdgNamePh: "e.g., Arnesh Kumar v. State of Bihar",
      jdgSearchBtn: "Search Case Law",
      jdgTryLabel: "Try:",
      chip138: "138 NI Act Security Cheque",
      chip438: "Anticipatory Bail (Sec 438)",
      jdgDisclaimer: "Verify full judgment text from the official court record before citing in court.",
      jdgPdfBtn: "Download Clean A4 PDF",
      jdgEmptyTitle: "Search Indian Case Law",
      jdgEmptySub: "Enter brief case facts or a judgment name/citation above, or tap a quick example chip.",
      jdgNoMatchTitle: "No matching judgments found",
      jdgNoMatchSub: "Try broader keywords like “438 CrPC”, “138 NI Act”, “498A”, or switch search mode.",
      // Intern Desk
      internHeading: "Intern & Student Desk",
      internDesc: "Six practical, zero-watermark tools built for Indian law students and court interns. Uploaded files are permanently deleted immediately after processing.",
      subBrief: "Case Brief",
      subLaw: "IPC/CrPC/IEA ↔ BNS/BNSS/BSA",
      subDates: "List of Dates",
      subDrafts: "Intern Drafts (.docx)",
      subMemorial: "Moot Formatter",
      subDiary: "Internship Diary",
      cbLabel: "Upload Judgment PDF / TXT or Paste Text",
      cbPh: "Paste judgment excerpt or text here (optional if uploading a file)…",
      cbBtn: "Generate Case Brief",
      lawPh: "e.g., 420 IPC, 438 CrPC, 65B IEA, 318 BNS, defamation",
      lawBtn: "Convert Section",
      lawQuick: "Quick lookup:",
      lawColOld: "Old Code (IPC/CrPC/IEA)",
      lawColNew: "New Code (BNS/BNSS/BSA)",
      lawColTopic: "Subject",
      lawColChange: "Key Change",
      lawEmpty: "No matching section found. Try e.g. “420 IPC”, “438 CrPC”, “65B IEA”, or “318 BNS”.",
      lodTitleLbl: "Case / Matter Heading (Optional)",
      lodTitlePh: "e.g., ABC v. State of Delhi",
      lodFileLbl: "Upload FIR / Petition PDF or Paste Text",
      lodPh: "Paste factual narrative containing dates…",
      lodBtn: "Extract List of Dates",
      lodColDate: "Date",
      lodColEvent: "Event / Particulars",
      exportDocx: "Export .docx",
      exportPdf: "Export A4 PDF",
      drfTypeLbl: "Select Court Draft",
      drfDateLbl: "Date",
      drfCourtLbl: "Court Name / Authority",
      drfCaseNoLbl: "Case No. / Reference",
      drfPartiesLbl: "Parties (Petitioner v. Respondent)",
      drfAdvLbl: "Advocate / Applicant Name",
      drfApplicantLbl: "Applicant Name (RTI)",
      drfDetailsLbl: "Reason / Facts / Cheque Details / RTI Queries",
      drfBtn: "Download Formatted .docx",
      memTitleLbl: "Document / Memorial Title",
      memFileLbl: "Upload Rough .docx / .txt / .pdf or Paste Draft",
      memHint: "Auto-formats to Times New Roman 12pt · 1.5 line spacing · 1-inch margins · Bold centered headings · Dynamic page numbers · Auto Table of Contents with page column.",
      memBtn: "Format & Download .docx",
      dryStudentLbl: "Student Name",
      dryCollegeLbl: "Law College / University",
      dryChamberLbl: "Chamber / Advocate Mentor",
      dryPeriodLbl: "Internship Period",
      dryDateLbl: "Entry Date",
      dryCourtLbl: "Court / Bench",
      dryCaseLbl: "Case No. & Parties",
      dryLearnLbl: "Key Learning / Observation",
      dryAddBtn: "+ Add Daily Entry",
      dryExportBtn: "Export College Submission PDF",
      dryClearBtn: "Clear Saved Entries",
      dryHint: "Student profile & entries are saved privately in your browser's local storage (zero server retention).",
      dryColDate: "Date",
      dryColCourt: "Court / Bench",
      dryColCase: "Case No. & Parties",
      dryColLearn: "Key Learning",
      dryEmpty: "No entries logged yet. Add your first daily observation above.",
      retryBtn: "Retry",
    },
    hi: {
      brandSub: "भारतीय न्यायालय ई-फाइलिंग एवं दस्तावेज़ डेस्क",
      privacyBanner: "🔒 ज़ीरो-रिटेंशन गोपनीयता: PDF आपके ब्राउज़र में ही प्रोसेस होती है। AI/एक्सपोर्ट की अस्थायी फाइलें तुरंत स्थायी रूप से मिट जाती हैं।",
      tabFiling: "ई-फाइलिंग डेस्क",
      tabSmartSort: "🧠 ऑटो-सॉर्ट व इंडेक्स",
      tabFilingKit: "📋 ई-फाइलिंग रेडी किट",
      lsHeading: "स्मार्ट ऑटो-सॉर्ट व ऑटो-इंडेक्स इंजन",
      lsDesc: "किसी भी क्रम में PDF या स्कैन अपलोड करें (इंडेक्स के साथ या बिना)। दस्तावेज़ भूमिका पहचानकर, डुप्लिकेट छोड़कर, सही कोर्ट क्रम व Page-1 इंडेक्स, Page X of N और बुकमार्क के साथ PDF बनाता है।",
      tabJudgments: "⚖️ निर्णय खोजक",
      tabIntern: "🎓 इंटर्न व छात्र डेस्क",
      ekHeading: "ई-फाइलिंग रेडी किट",
      ekDesc: "eCourts ई-फाइलिंग टैब के अनुरूप वन-क्लिक कॉपी पैनल और PDF ऑटो-रीनेम / ZIP बंडल। यहाँ तैयारी करें और सीधे आधिकारिक पोर्टल पर पेस्ट करें।",
      ekOpenPortal: "eCourts ई-फाइलिंग खोलें ↗",
      ekSafetyNote: "🔒 यहाँ कभी भी eCourts पासवर्ड, OTP या CAPTCHA दर्ज न करें। पक्षकार विवरण केवल मेमोरी में रहता है (localStorage में सेव नहीं होता)।",
      ekTabParties: "1. पक्षकार (Litigant) विवरण",
      ekTabCase: "2. केस व धारा विवरण",
      ekTabPrayer: "3. वाद कारण / मूल्यांकन / प्रार्थना",
      ekPetTitle: "याचिकाकर्ता / वादी",
      ekResTitle: "प्रत्यर्थी / प्रतिवादी",
      ekBundleTitle: "PDF बंडल चेकलिस्ट व ऑटो-रीनेम",
      ekBundleSub: "अपनी तैयार PDF चुनें (अधिकतम 15 फ़ाइलें, प्रति फ़ाइल 25 MB सीमा)। 01_Index.pdf, 02_Plaint_Memo.pdf, 03_Vakalatnama.pdf, 04_Affidavit.pdf, 05_Annexures.pdf नामों में स्वतः बदलता है और 15 MB से बड़ी फ़ाइलों की चेतावनी देता है।",
      ekEmptyTitle: "किट में अभी कोई PDF नहीं है",
      ekEmptySub: "eCourts-रेडी नाम देखने, 15–20 MB आकार सीमा जाँचने और 00_Filing_Checklist.txt सहित ZIP डाउनलोड करने के लिए ऊपर PDF चुनें।",
      ekDownloadZip: "⬇ ई-फाइलिंग ZIP डाउनलोड करें",
      uploadHeading: "कोर्ट-रेडी ई-फाइलिंग PDF तैयार करें",
      uploadDesc: "लोकल PDF इंजन लोड हो रहा है…",
      pricingBar: "निःशुल्क लॉन्च बीटा — ज़ीरो स्टोरेज, असीमित ट्रायल",
      footerNote: "अधिवक्ताओं व कोर्ट क्लर्कों के लिए · सख्त ज़ीरो-रिटेंशन सुरक्षा",
      footerPrivacy: "गोपनीयता नीति",
      footerTerms: "शर्तें व अस्वीकरण",
      modalClose: "बंद करें",
      // Judgment Finder
      jdgHeading: "निर्णय खोजक एवं केस लॉ संकलन",
      jdgDesc: "Gemini Search Grounding और हमारे प्रमुख सुप्रीम कोर्ट संग्रह से केस के तथ्यों या साइटेशन के आधार पर सत्यापित भारतीय निर्णय खोजें।",
      jdgModeFacts: "केस के तथ्यों से",
      jdgModeName: "निर्णय के नाम / साइटेशन से",
      jdgFactsPh: "जैसे: cheque bounce security cheque 138 NI Act",
      jdgNamePh: "जैसे: Arnesh Kumar v. State of Bihar",
      jdgSearchBtn: "निर्णय खोजें",
      jdgTryLabel: "उदाहरण:",
      chip138: "138 NI Act सिक्योरिटी चेक",
      chip438: "अग्रिम ज़मानत (धारा 438)",
      jdgDisclaimer: "न्यायालय में उद्धृत करने से पहले आधिकारिक न्यायालय रिकॉर्ड से पूर्ण निर्णय पाठ अवश्य सत्यापित करें।",
      jdgPdfBtn: "क्लीन A4 PDF डाउनलोड करें",
      jdgEmptyTitle: "भारतीय केस लॉ खोजें",
      jdgEmptySub: "ऊपर केस के तथ्य या निर्णय का नाम/साइटेशन लिखें, या उदाहरण चिप पर टैप करें।",
      jdgNoMatchTitle: "कोई मिलता-जुलता निर्णय नहीं मिला",
      jdgNoMatchSub: "“438 CrPC”, “138 NI Act”, “498A” जैसे व्यापक शब्द आज़माएँ।",
      // Intern Desk
      internHeading: "इंटर्न एवं कानून छात्र डेस्क",
      internDesc: "भारतीय विधि छात्रों और कोर्ट इंटर्न के लिए 6 व्यावहारिक, वॉटरमार्क-मुक्त उपकरण। अपलोड फाइलें तुरंत स्थायी रूप से हटाई जाती हैं।",
      subBrief: "केस ब्रीफ",
      subLaw: "IPC/CrPC/IEA ↔ BNS/BNSS/BSA",
      subDates: "तिथियों की सूची",
      subDrafts: "इंटर्न ड्राफ्ट (.docx)",
      subMemorial: "मूट फॉर्मेटर",
      subDiary: "इंटर्नशिप डायरी",
      cbLabel: "निर्णय PDF / TXT अपलोड करें या टेक्स्ट पेस्ट करें",
      cbPh: "निर्णय का अंश या पूरा पाठ यहाँ पेस्ट करें…",
      cbBtn: "केस ब्रीफ बनाएँ",
      lawPh: "जैसे: 420 IPC, 438 CrPC, 65B IEA, 318 BNS, मानहानि",
      lawBtn: "धारा बदलें",
      lawQuick: "त्वरित खोज:",
      lawColOld: "पुराना कानून (IPC/CrPC/IEA)",
      lawColNew: "नया कानून (BNS/BNSS/BSA)",
      lawColTopic: "विषय",
      lawColChange: "मुख्य बदलाव",
      lawEmpty: "कोई मिलती धारा नहीं मिली। जैसे “420 IPC”, “438 CrPC”, “65B IEA” या “318 BNS” आज़माएँ।",
      lodTitleLbl: "केस / मामले का शीर्षक (वैकल्पिक)",
      lodTitlePh: "जैसे: ABC बनाम दिल्ली राज्य",
      lodFileLbl: "FIR / याचिका PDF अपलोड करें या टेक्स्ट पेस्ट करें",
      lodPh: "तिथियों सहित तथ्यात्मक विवरण पेस्ट करें…",
      lodBtn: "तिथियों की सूची निकालें",
      lodColDate: "तिथि",
      lodColEvent: "घटना / विवरण",
      exportDocx: ".docx डाउनलोड",
      exportPdf: "A4 PDF डाउनलोड",
      drfTypeLbl: "कोर्ट ड्राफ्ट चुनें",
      drfDateLbl: "तिथि",
      drfCourtLbl: "न्यायालय / प्राधिकरण का नाम",
      drfCaseNoLbl: "केस संख्या / संदर्भ",
      drfPartiesLbl: "पक्षकार (याचिकाकर्ता बनाम प्रत्यर्थी)",
      drfAdvLbl: "अधिवक्ता / आवेदक का नाम",
      drfApplicantLbl: "आवेदक का नाम (RTI)",
      drfDetailsLbl: "कारण / तथ्य / चेक विवरण / RTI प्रश्न",
      drfBtn: "फॉर्मेटेड .docx डाउनलोड करें",
      memTitleLbl: "दस्तावेज़ / मेमोरियल शीर्षक",
      memFileLbl: "कच्ची .docx / .txt / .pdf अपलोड या टेक्स्ट पेस्ट करें",
      memHint: "Times New Roman 12pt · 1.5 लाइन स्पेसिंग · 1-इंच मार्जिन · बोल्ड शीर्षक · पेज नंबर · पेज कॉलम सहित विषय-सूची।",
      memBtn: "फॉर्मेट करें व .docx डाउनलोड करें",
      dryStudentLbl: "छात्र का नाम",
      dryCollegeLbl: "लॉ कॉलेज / विश्वविद्यालय",
      dryChamberLbl: "चैंबर / मार्गदर्शक अधिवक्ता",
      dryPeriodLbl: "इंटर्नशिप अवधि",
      dryDateLbl: "प्रविष्टि तिथि",
      dryCourtLbl: "न्यायालय / पीठ",
      dryCaseLbl: "केस संख्या व पक्षकार",
      dryLearnLbl: "मुख्य सीख / अवलोकन",
      dryAddBtn: "+ दैनिक प्रविष्टि जोड़ें",
      dryExportBtn: "कॉलेज सबमिशन PDF डाउनलोड करें",
      dryClearBtn: "सहेजी प्रविष्टियाँ मिटाएँ",
      dryHint: "छात्र विवरण व प्रविष्टियाँ केवल आपके ब्राउज़र में निजी रूप से सहेजी जाती हैं।",
      dryColDate: "तिथि",
      dryColCourt: "न्यायालय / पीठ",
      dryColCase: "केस संख्या व पक्षकार",
      dryColLearn: "मुख्य सीख",
      dryEmpty: "अभी कोई प्रविष्टि नहीं है। ऊपर अपनी पहली दैनिक टिप्पणी जोड़ें।",
      retryBtn: "पुनः प्रयास करें",
    },
  };

  const state = {
    lang: "en",
    backendReady: false,
    ocrAvailable: false,
    inFlight: new Set(),
    ekFiles: [],
    lsJobId: null,
    lsItems: [],
    lsWarnings: [],
    jdgMode: "facts",
    jdgResults: [],
    lastBrief: null,
    lastDates: [],
    diaryEntries: [],
    lawLoadedOnce: false,
    lastLawQuery: null,
  };

  const $ = (id) => document.getElementById(id);

  function t(key) {
    const dict = I18N[state.lang] || I18N.en;
    return dict[key] || I18N.en[key] || key;
  }

  function escapeHtml(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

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
      if (res.status === 502 || res.status === 503 || res.status === 504) {
        const err = new Error(
          state.lang === "hi"
            ? `सर्वर अभी जाग रहा है (HTTP ${res.status})। कृपया कुछ सेकंड प्रतीक्षा करें और पुनः प्रयास करें।`
            : `The server is waking up (HTTP ${res.status}). Please wait a few seconds and click Retry.`
        );
        err.isTransient = true;
        err.status = res.status;
        throw err;
      }
      return res;
    } catch (err) {
      if (err && err.name === "AbortError") {
        const tErr = new Error(
          state.lang === "hi"
            ? "सर्वर ने 90 सेकंड में उत्तर नहीं दिया (Render फ्री-टियर जाग रहा हो सकता है)। कृपया पुनः प्रयास करें।"
            : "The server took longer than 90 seconds to respond (Render free tier may still be waking up). Please click Retry."
        );
        tErr.isTimeout = true;
        throw tErr;
      }
      if (err && (err.isRateLimit || err.isTransient)) throw err;
      if (err instanceof TypeError) {
        const nErr = new Error(
          state.lang === "hi"
            ? "सर्वर से संपर्क नहीं हो पाया। कृपया इंटरनेट जाँचें या पुनः प्रयास करें।"
            : "Unable to reach the server right now (it may be waking up or offline). Please click Retry."
        );
        nErr.isNetwork = true;
        throw nErr;
      }
      throw err;
    } finally {
      clearTimeout(timer);
    }
  }

  function setBtnBusy(btn, busy, busyLabel, idleLabel) {
    if (!btn) return;
    btn.disabled = busy;
    btn.classList.toggle("is-loading", busy);
    btn.setAttribute("aria-busy", busy ? "true" : "false");
    if (busy && busyLabel) btn.textContent = busyLabel;
    else if (!busy && idleLabel) btn.textContent = idleLabel;
  }

  function showToast(msg, type = "info", onRetry = null) {
    const stack = $("toastStack");
    if (!stack || !msg) return;
    const toast = document.createElement("div");
    toast.className = `toast ${type}`;
    toast.setAttribute("role", type === "error" ? "alert" : "status");

    const textEl = document.createElement("span");
    textEl.className = "toast-text";
    textEl.textContent = msg;
    toast.appendChild(textEl);

    const actions = document.createElement("div");
    actions.className = "toast-actions";
    if (typeof onRetry === "function") {
      const rBtn = document.createElement("button");
      rBtn.type = "button";
      rBtn.className = "btn btn-secondary btn-xs";
      rBtn.textContent = t("retryBtn");
      rBtn.addEventListener("click", () => {
        toast.remove();
        onRetry();
      });
      actions.appendChild(rBtn);
    }
    const xBtn = document.createElement("button");
    xBtn.type = "button";
    xBtn.className = "toast-close";
    xBtn.setAttribute("aria-label", "Dismiss");
    xBtn.textContent = "×";
    xBtn.addEventListener("click", () => toast.remove());
    actions.appendChild(xBtn);
    toast.appendChild(actions);

    stack.appendChild(toast);
    while (stack.children.length > 3) stack.firstElementChild.remove();
    const ttl = onRetry ? 10000 : 5500;
    setTimeout(() => {
      if (toast.isConnected) toast.remove();
    }, ttl);
  }

  function validateInternFile(file, allowedExts, maxRawMb = 25, maxLocalPdfMb = 50) {
    if (!file) return "";
    const name = (file.name || "file").toLowerCase();
    const matchedExt = allowedExts.find((ext) => name.endsWith(ext));
    if (!matchedExt) {
      return state.lang === "hi"
        ? `असमर्थित फ़ाइल प्रकार। अनुमत: ${allowedExts.join(", ")}`
        : `Unsupported file type. Allowed: ${allowedExts.join(", ")}.`;
    }
    const limitMb = matchedExt === ".pdf" ? maxLocalPdfMb : maxRawMb;
    if (file.size === 0) {
      return state.lang === "hi" ? "चुनी गई फ़ाइल खाली है।" : "The selected file is empty.";
    }
    if (file.size > limitMb * 1024 * 1024) {
      return state.lang === "hi"
        ? `फ़ाइल आकार ${limitMb} MB की सीमा से अधिक है। कृपया छोटी फ़ाइल चुनें या टेक्स्ट पेस्ट करें।`
        : `File exceeds the ${limitMb} MB limit. Please choose a smaller file or paste text directly.`;
    }
    return "";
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
      rBtn.textContent = t("retryBtn");
      rBtn.addEventListener("click", () => {
        showNotice("");
        onRetry();
      });
      row.appendChild(rBtn);
    }
    el.appendChild(row);
    el.classList.remove("hidden");
    if (type === "error") {
      showToast(msg, "error", onRetry);
    }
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
      btn.textContent = t("retryBtn");
      btn.addEventListener("click", onRetry);
      row.appendChild(btn);
    }
    el.appendChild(row);
    el.classList.remove("hidden");
    if (onRetry) showToast(msg, "error", onRetry);
  }

  function applyLanguage(lang, persist = true) {
    state.lang = lang === "hi" ? "hi" : "en";
    window.eMunshiLang = state.lang;
    document.documentElement.lang = state.lang;
    if (persist) {
      try { localStorage.setItem(LANG_STORAGE_KEY, state.lang); } catch (_) {}
    }

    document.querySelectorAll(".lang-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.lang === state.lang);
    });
    document.querySelectorAll("[data-i18n]").forEach((node) => {
      const key = node.dataset.i18n;
      const val = t(key);
      if (val) node.innerHTML = val;
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((node) => {
      const key = node.dataset.i18nPlaceholder;
      const val = t(key);
      if (val) node.placeholder = val;
    });

    // Update dynamic placeholders/labels
    setJudgmentMode(state.jdgMode);
    updateDraftFieldLabels();
    if (!state.jdgResults.length) {
      const listEl = $("jdgResultsList");
      if (listEl && (!listEl.children.length || listEl.querySelector(".empty-state"))) {
        listEl.innerHTML = `<div class="empty-state"><div class="empty-title">${escapeHtml(t("jdgEmptyTitle"))}</div><div class="empty-sub">${escapeHtml(t("jdgEmptySub"))}</div></div>`;
      }
    } else {
      renderJudgmentResults(state.jdgResults);
    }
    renderDiaryTable();

    window.dispatchEvent(new CustomEvent("emunshi:langchange", { detail: { lang: state.lang } }));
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

  function wakingAiMsg() {
    return state.lang === "hi"
      ? "AI इंजन जाग रहा है, कृपया प्रतीक्षा करें…"
      : "Waking up AI engine, please wait...";
  }

  function delay(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
  }

  // Prepare text (trimmed to 25,000 chars) or compact JPEG vision pages (first 6 pages @ ~600px)
  // directly in the browser. NEVER uploads raw PDF files to Render.
  async function preparePdfOrTextForInternAi(file, pastedText, onStatus) {
    const cleanPasted = (pastedText || "").trim();
    if (!file) {
      return {
        text: cleanPasted.slice(0, INTERN_MAX_TEXT_CHARS),
        images: [],
        sendRawFile: false,
        mode: "text",
      };
    }

    const name = (file.name || "").toLowerCase();
    if (name.endsWith(".txt")) {
      let fileText = "";
      try {
        fileText = (await file.text()).trim();
      } catch (_) {}
      const combined = cleanPasted ? `${cleanPasted}\n\n${fileText}`.trim() : fileText;
      return {
        text: combined.slice(0, INTERN_MAX_TEXT_CHARS),
        images: [],
        sendRawFile: false,
        mode: "text",
      };
    }

    if (!name.endsWith(".pdf")) {
      // Non-PDF (.docx etc.): keep existing lightweight upload path
      return {
        text: cleanPasted.slice(0, INTERN_MAX_TEXT_CHARS),
        images: [],
        sendRawFile: true,
        mode: "file",
      };
    }

    const pdfjs = window.pdfjsLib;
    if (!pdfjs) {
      throw new Error(
        state.lang === "hi"
          ? "ब्राउज़र PDF रीडर लोड नहीं हो पाया। कृपया पेज रिफ्रेश करें या टेक्स्ट पेस्ट करें।"
          : "Browser PDF reader (pdf.js) is not ready yet. Please refresh or paste text directly."
      );
    }
    if (!pdfjs.GlobalWorkerOptions.workerSrc) {
      pdfjs.GlobalWorkerOptions.workerSrc = PDFJS_WORKER_URL;
    }

    if (typeof onStatus === "function") {
      onStatus(
        state.lang === "hi"
          ? "ब्राउज़र में PDF से टेक्स्ट निकाला जा रहा है…"
          : "Extracting text locally in your browser…"
      );
    }

    let pdfDoc = null;
    try {
      const buf = await file.arrayBuffer();
      pdfDoc = await pdfjs.getDocument({ data: buf }).promise;
      const totalPages = pdfDoc.numPages || 0;
      const textLimit = Math.min(totalPages, 80);
      const chunks = [];
      let totalChars = 0;

      for (let p = 1; p <= textLimit; p++) {
        try {
          const page = await pdfDoc.getPage(p);
          const tc = await page.getTextContent();
          const line = tc.items.map((it) => it.str || "").join(" ").replace(/\s+/g, " ").trim();
          if (line) {
            chunks.push(line);
            totalChars += line.length + 2;
            if (totalChars >= INTERN_MAX_TEXT_CHARS + 500) break;
          }
        } catch (_) {}
      }

      const extracted = chunks.join("\n\n").trim();
      if (extracted.length >= INTERN_SCANNED_TEXT_THRESHOLD) {
        const combined = cleanPasted ? `${cleanPasted}\n\n${extracted}` : extracted;
        return {
          text: combined.slice(0, INTERN_MAX_TEXT_CHARS),
          images: [],
          sendRawFile: false,
          mode: "text",
        };
      }

      // Scanned image PDF: render only the first 6 pages as ~600px wide JPEG base64 images
      const visionPages = Math.min(totalPages, INTERN_VISION_MAX_PAGES);
      if (typeof onStatus === "function") {
        onStatus(
          state.lang === "hi"
            ? `स्कैन की गई PDF मिली — पहले ${visionPages} पन्ने AI Vision के लिए तैयार हो रहे हैं…`
            : `Scanned PDF detected — rendering first ${visionPages} page(s) for AI Vision…`
        );
      }

      const images = [];
      for (let p = 1; p <= visionPages; p++) {
        try {
          const page = await pdfDoc.getPage(p);
          const baseVp = page.getViewport({ scale: 1 });
          const scale = Math.min(2.0, Math.max(0.25, INTERN_VISION_THUMB_WIDTH / Math.max(1, baseVp.width)));
          const vp = page.getViewport({ scale });
          const canvas = document.createElement("canvas");
          canvas.width = Math.max(1, Math.round(vp.width));
          canvas.height = Math.max(1, Math.round(vp.height));
          const ctx = canvas.getContext("2d", { alpha: false });
          ctx.fillStyle = "#FFFFFF";
          ctx.fillRect(0, 0, canvas.width, canvas.height);
          await page.render({ canvasContext: ctx, viewport: vp }).promise;
          images.push(canvas.toDataURL("image/jpeg", INTERN_VISION_JPEG_QUALITY));
          canvas.width = 0;
          canvas.height = 0;
        } catch (_) {}
      }

      if (!images.length && !cleanPasted) {
        throw new Error(
          state.lang === "hi"
            ? "इस PDF के पन्ने पढ़े नहीं जा सके। कृपया दूसरा PDF चुनें या टेक्स्ट पेस्ट करें।"
            : "Could not read pages from this scanned PDF. Please try another file or paste text directly."
        );
      }

      return {
        text: cleanPasted.slice(0, INTERN_MAX_TEXT_CHARS),
        images,
        sendRawFile: false,
        mode: images.length ? "vision" : "text",
      };
    } catch (err) {
      if (err && err.message && !/pdf\.js|Could not read pages/i.test(err.message)) {
        throw new Error(
          state.lang === "hi"
            ? "PDF ब्राउज़र में खोली नहीं जा सकी (पासवर्ड-सुरक्षित या खराब फाइल हो सकती है)।"
            : "Could not open this PDF in the browser (it may be encrypted or corrupted)."
        );
      }
      throw err;
    } finally {
      if (pdfDoc && typeof pdfDoc.destroy === "function") {
        try { await pdfDoc.destroy(); } catch (_) {}
      }
    }
  }

  // ---------- Cold-Start Resilient Health Check ----------
  async function loadHealth() {
    const dot = $("aiStatusDot");
    const txt = $("aiStatusText");
    const setStatusPill = (kind, label) => {
      if (!dot || !txt) return;
      dot.classList.remove("ok", "fallback");
      if (kind) dot.classList.add(kind);
      txt.textContent = label;
    };

    for (let attempt = 0; attempt <= HEALTH_MAX_RETRIES; attempt++) {
      try {
        const pingRes = await apiFetch(`${API_BASE}/health`, {}, HEALTH_PING_TIMEOUT_MS);
        if (!pingRes.ok) throw new Error(`HTTP ${pingRes.status}`);

        // /health succeeded; now fetch full AI/capability status
        const res = await apiFetch(`${API_BASE}/api/health`, {}, HEALTH_PING_TIMEOUT_MS);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        state.backendReady = true;
        state.ocrAvailable = Boolean(data.ocr && data.ocr.available);
        const pill = $("aiStatusPill");
        if (pill && data.ai && data.ai.message) pill.title = data.ai.message;
        if (data.ai && data.ai.configured) {
          setStatusPill("ok", "Gemini AI Active");
        } else {
          setStatusPill("fallback", "Local Desk Ready");
        }
        return;
      } catch (_) {
        if (attempt < HEALTH_MAX_RETRIES) {
          setStatusPill("fallback", state.lang === "hi" ? "AI जाग रहा है…" : "Waking AI…");
          await delay(HEALTH_RETRY_DELAY_MS);
        }
      }
    }
    setStatusPill("fallback", "Local Mode Ready");
  }

  // ---------- Primary Tab Switching ----------
  function switchMainTab(tab) {
    const isSort = tab === "sort";
    const isKit = tab === "kit";
    const isJdg = tab === "judgments";
    const isInt = tab === "intern";
    const isFile = !isSort && !isKit && !isJdg && !isInt;
    $("tabFilingDesk").classList.toggle("active", isFile);
    if ($("tabSmartSort")) $("tabSmartSort").classList.toggle("active", isSort);
    if ($("tabFilingKit")) $("tabFilingKit").classList.toggle("active", isKit);
    $("tabJudgmentFinder").classList.toggle("active", isJdg);
    $("tabInternDesk").classList.toggle("active", isInt);
    $("step1Section").classList.toggle("hidden", !isFile);
    if ($("smartSortSection")) $("smartSortSection").classList.toggle("hidden", !isSort);
    if ($("filingKitSection")) $("filingKitSection").classList.toggle("hidden", !isKit);
    $("judgmentsSection").classList.toggle("hidden", !isJdg);
    $("internSection").classList.toggle("hidden", !isInt);
    showNotice("");
  }

  // ---------- Universal Smart Auto-Sort & Auto-Index ----------
  async function runLegalSortAnalyze() {
    if (state.inFlight.has("lsAnalyze")) return;
    const input = $("lsFilesInput");
    const files = Array.from((input && input.files) || []);
    const notice = $("lsNotice");
    if (!files.length) {
      showNotice("Please select at least one PDF or image file to analyze.", "info");
      return;
    }
    if (files.length > 30) {
      showNotice("Maximum 30 files per sorting bundle.", "error");
      return;
    }
    for (const f of files) {
      const err = validateInternFile(f, [".pdf", ".jpg", ".jpeg", ".png", ".webp"], 25, 25);
      if (err) {
        showNotice(`${f.name}: ${err}`, "error");
        return;
      }
    }

    const btn = $("btnLsAnalyze");
    state.inFlight.add("lsAnalyze");
    setBtnBusy(btn, true, state.lang === "hi" ? "विश्लेषण जारी है…" : "Analyzing…");
    if (notice) notice.classList.add("hidden");

    try {
      const form = new FormData();
      form.append("use_ai", $("lsOptAi").checked ? "true" : "false");
      form.append("annexure_style", $("lsAnnexStyle").value || "P");
      files.forEach((f) => form.append("files", f));
      const res = await apiFetch(`${API_BASE}/api/legal-sort/analyze`, { method: "POST", body: form }, API_TIMEOUT_MS);
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Could not analyze filing bundle.");

      state.lsJobId = data.job_id;
      state.lsItems = Array.isArray(data.items) ? data.items : [];
      state.lsWarnings = Array.isArray(data.warnings) ? data.warnings : [];
      if ($("lsCourtName")) $("lsCourtName").value = data.court_name || "";
      if ($("lsCaseTitle")) $("lsCaseTitle").value = data.case_title || "";
      const modeBadge = $("lsModeBadge");
      if (modeBadge) {
        const dupCnt = Array.isArray(data.duplicates) ? data.duplicates.length : 0;
        const missCnt = Array.isArray(data.missing_items) ? data.missing_items.length : 0;
        const modeTxt = data.mode === "index_first" ? "Mode: index_first (INDEX moved to Page 1)" : "Mode: hierarchy_auto_index";
        modeBadge.textContent = `${modeTxt} · ${data.ai_used ? "AI" : "Rules"} · Missing: ${missCnt} · Dupes: ${dupCnt}`;
      }
      renderLegalSortAudit();
      $("lsAuditWrap").classList.remove("hidden");
    } catch (err) {
      if (notice) showInlineNoticeWithRetry(notice, err.message, () => runLegalSortAnalyze());
      else showNotice(err.message, "error", () => runLegalSortAnalyze());
    } finally {
      state.inFlight.delete("lsAnalyze");
      setBtnBusy(btn, false, "", "Analyze & Auto-Sort Bundle");
    }
  }

  function renderLegalSortAudit() {
    const wBox = $("lsWarningsBox");
    if (wBox) {
      if (!state.lsWarnings.length) {
        wBox.innerHTML = "";
        wBox.classList.add("hidden");
      } else {
        wBox.innerHTML = state.lsWarnings
          .map((w) => {
            const sev = w.severity === "error" ? "error" : (w.severity === "info" ? "info" : "");
            return `<div class="ls-warn-item ${sev}">${escapeHtml(w.message)}</div>`;
          })
          .join("");
        wBox.classList.remove("hidden");
      }
    }

    const tbody = $("lsItemsBody");
    if (!tbody) return;
    tbody.innerHTML = state.lsItems
      .map(
        (it, idx) => `
        <tr data-gid="${escapeHtml(it.group_id)}">
          <td>
            <div class="ls-move-btns">
              <button type="button" class="btn btn-ghost btn-xs ls-up" data-idx="${idx}" ${idx === 0 ? "disabled" : ""} aria-label="Move up">▲</button>
              <button type="button" class="btn btn-ghost btn-xs ls-dn" data-idx="${idx}" ${idx === state.lsItems.length - 1 ? "disabled" : ""} aria-label="Move down">▼</button>
            </div>
          </td>
          <td><span class="ek-size-badge ${it.is_extra ? "warn" : "ok"}">${escapeHtml(it.role_label || it.role)}</span></td>
          <td><input type="text" class="text-input text-sm ls-title-inp" data-idx="${idx}" value="${escapeHtml(it.title)}" /></td>
          <td><input type="text" class="text-input text-sm ls-annex-inp" data-idx="${idx}" value="${escapeHtml(it.annexure_label || "")}" placeholder="—" /></td>
          <td><span class="field-hint">${escapeHtml(it.page_range || "")}</span></td>
        </tr>`
      )
      .join("");

    tbody.querySelectorAll(".ls-up").forEach((b) => {
      b.addEventListener("click", () => {
        const i = Number(b.dataset.idx);
        if (i <= 0) return;
        const tmp = state.lsItems[i - 1];
        state.lsItems[i - 1] = state.lsItems[i];
        state.lsItems[i] = tmp;
        renderLegalSortAudit();
      });
    });
    tbody.querySelectorAll(".ls-dn").forEach((b) => {
      b.addEventListener("click", () => {
        const i = Number(b.dataset.idx);
        if (i >= state.lsItems.length - 1) return;
        const tmp = state.lsItems[i + 1];
        state.lsItems[i + 1] = state.lsItems[i];
        state.lsItems[i] = tmp;
        renderLegalSortAudit();
      });
    });
    tbody.querySelectorAll(".ls-title-inp").forEach((inp) => {
      inp.addEventListener("input", () => {
        const i = Number(inp.dataset.idx);
        if (state.lsItems[i]) state.lsItems[i].title = inp.value;
      });
    });
    tbody.querySelectorAll(".ls-annex-inp").forEach((inp) => {
      inp.addEventListener("input", () => {
        const i = Number(inp.dataset.idx);
        if (state.lsItems[i]) state.lsItems[i].annexure_label = inp.value;
      });
    });
  }

  async function runLegalSortBuild() {
    if (!state.lsJobId || state.inFlight.has("lsBuild")) return;
    const btn = $("btnLsBuildPdf");
    state.inFlight.add("lsBuild");
    setBtnBusy(btn, true, state.lang === "hi" ? "PDF तैयार हो रही है…" : "Building PDF…");
    try {
      const overrides = {};
      state.lsItems.forEach((it) => {
        overrides[it.group_id] = { title: it.title, annexure_label: it.annexure_label || "" };
      });
      const res = await apiFetch(
        `${API_BASE}/api/legal-sort/build`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            job_id: state.lsJobId,
            court_name: ($("lsCourtName") && $("lsCourtName").value.trim()) || "",
            case_title: ($("lsCaseTitle") && $("lsCaseTitle").value.trim()) || "",
            item_order: state.lsItems.map((it) => it.group_id),
            overrides,
            skip_duplicates: Boolean($("lsOptSkipDupes") && $("lsOptSkipDupes").checked),
            enable_pagination: Boolean($("lsOptPaginate") && $("lsOptPaginate").checked),
            replace_index: Boolean($("lsOptReplaceIdx") && $("lsOptReplaceIdx").checked),
          }),
        },
        API_TIMEOUT_MS
      );
      if (!res.ok) {
        let detail = "Could not build sorted PDF.";
        try {
          const j = await res.json();
          if (j && j.detail) detail = j.detail;
        } catch (_) {}
        throw new Error(detail);
      }
      const totalPgs = res.headers.get("X-Total-Pages") || "";
      const blob = await res.blob();
      triggerDownload(blob, "Sorted_Court_Filing.pdf");
      state.lsJobId = null; // Temp job deleted server-side immediately!
      showToast(`Sorted_Court_Filing.pdf (${totalPgs} pages) ready & server copy deleted.`, "info");
      showNotice(`Sorted Court PDF downloaded${totalPgs ? ` (${totalPgs} pages)` : ""}. Temporary server files permanently deleted.`, "info");
    } catch (err) {
      showNotice(err.message, "error", () => runLegalSortBuild());
    } finally {
      state.inFlight.delete("lsBuild");
      setBtnBusy(btn, false, "", "⬇ Generate Sorted Court PDF");
    }
  }

  // ---------- Phase 1: e-Filing Ready Kit ----------
  const EK_SLOT_NAMES = {
    index: "01_Index.pdf",
    plaint_memo: "02_Plaint_Memo.pdf",
    vakalatnama: "03_Vakalatnama.pdf",
    affidavit: "04_Affidavit.pdf",
    annexures: "05_Annexures.pdf",
  };
  const EK_MAX_FILES = 15;
  const EK_WARN_MB = 15;
  const EK_HIGH_MB = 20;
  const EK_SERVER_MAX_MB = 25;

  function ekSanitizeStem(rawName, fallback) {
    const base = String(rawName || "").split(/[\\/]/).pop() || "";
    const stem = base.replace(/\.[^.]+$/, "");
    const cleaned = stem.replace(/[^A-Za-z0-9_-]+/g, "_").replace(/^[._-]+|[._-]+$/g, "").replace(/_+/g, "_").slice(0, 50);
    return cleaned || fallback;
  }

  function ekInferSlot(name) {
    const low = String(name || "").split(/[\\/]/).pop().toLowerCase();
    if (/index|toc|table_of_content/.test(low)) return "index";
    if (/vakalat/.test(low)) return "vakalatnama";
    if (/affidavit|verif/.test(low)) return "affidavit";
    if (/plaint|memo|petition|writ|suit|complaint|appeal|bail/.test(low)) return "plaint_memo";
    if (/annex|exhibit|fir|dar|mlc|evidence/.test(low)) return "annexures";
    return "custom";
  }

  function ekResolveBundleName(slot, originalName, seq, used) {
    let key = (slot || "auto").toLowerCase();
    if (key === "auto" || !key) key = ekInferSlot(originalName);
    const candidate = EK_SLOT_NAMES[key] || `${String(seq).padStart(2, "0")}_${ekSanitizeStem(originalName, `Document_${seq}`)}.pdf`;
    if (!used.has(candidate)) {
      used.add(candidate);
      return candidate;
    }
    const base = candidate.replace(/\.pdf$/i, "");
    let n = 2;
    while (used.has(`${base}_${n}.pdf`)) n++;
    const unique = `${base}_${n}.pdf`;
    used.add(unique);
    return unique;
  }

  function copyWithFeedback(text, btn) {
    const val = String(text || "").trim();
    if (!val) {
      showToast(state.lang === "hi" ? "कॉपी करने के लिए फ़ील्ड खाली है।" : "Nothing to copy — field is empty.", "info");
      return;
    }
    const done = () => {
      if (!btn) return;
      const orig = btn.dataset.origLabel || btn.textContent;
      btn.dataset.origLabel = orig;
      btn.textContent = state.lang === "hi" ? "कॉपी हुआ ✓" : "Copied ✓";
      btn.classList.add("copied");
      setTimeout(() => {
        btn.textContent = orig;
        btn.classList.remove("copied");
      }, 1500);
    };
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(val).then(done).catch(() => ekFallbackCopy(val, done));
    } else {
      ekFallbackCopy(val, done);
    }
  }

  function ekFallbackCopy(text, onDone) {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.left = "-9999px";
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    try { document.execCommand("copy"); } catch (_) {}
    ta.remove();
    onDone();
  }

  function switchEkSubtab(tab) {
    document.querySelectorAll(".ek-subtab-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.ektab === tab);
    });
    const map = { parties: "ekPaneParties", case: "ekPaneCase", prayer: "ekPanePrayer" };
    Object.entries(map).forEach(([k, id]) => {
      const pane = $(id);
      if (pane) pane.classList.toggle("hidden", k !== tab);
    });
  }

  function collectEkMetadata() {
    const g = (id) => ($(id) ? $(id).value.trim() : "");
    return {
      petitioner_name: g("ekPetName"),
      petitioner_age: g("ekPetAge"),
      petitioner_relation: g("ekPetRel"),
      petitioner_address: g("ekPetAddr"),
      petitioner_mobile: g("ekPetMobile"),
      petitioner_email: g("ekPetEmail"),
      respondent_name: g("ekResName"),
      respondent_age: g("ekResAge"),
      respondent_relation: g("ekResRel"),
      respondent_address: g("ekResAddr"),
      respondent_mobile: g("ekResMobile"),
      respondent_email: g("ekResEmail"),
      case_type: g("ekCaseType"),
      state_district: g("ekStateDist"),
      court_complex: g("ekCourtComplex"),
      act_sections: g("ekActSections"),
      police_station_fir: g("ekPoliceFir"),
      cause_of_action: g("ekCause"),
      valuation: g("ekValuation"),
      prayer: g("ekPrayer"),
    };
  }

  function buildEkPartyBlock() {
    const m = collectEkMetadata();
    const lines = [];
    if (m.petitioner_name || m.petitioner_address || m.petitioner_mobile) {
      lines.push("PETITIONER / PLAINTIFF:");
      if (m.petitioner_name) lines.push(`Name: ${m.petitioner_name}`);
      if (m.petitioner_age) lines.push(`Age: ${m.petitioner_age}`);
      if (m.petitioner_relation) lines.push(`Relation: ${m.petitioner_relation}`);
      if (m.petitioner_address) lines.push(`Address: ${m.petitioner_address}`);
      if (m.petitioner_mobile) lines.push(`Mobile: ${m.petitioner_mobile}`);
      if (m.petitioner_email) lines.push(`Email: ${m.petitioner_email}`);
    }
    if (m.respondent_name || m.respondent_address || m.respondent_mobile) {
      if (lines.length) lines.push("");
      lines.push("RESPONDENT / DEFENDANT:");
      if (m.respondent_name) lines.push(`Name: ${m.respondent_name}`);
      if (m.respondent_age) lines.push(`Age: ${m.respondent_age}`);
      if (m.respondent_relation) lines.push(`Relation: ${m.respondent_relation}`);
      if (m.respondent_address) lines.push(`Address: ${m.respondent_address}`);
      if (m.respondent_mobile) lines.push(`Mobile: ${m.respondent_mobile}`);
      if (m.respondent_email) lines.push(`Email: ${m.respondent_email}`);
    }
    return lines.join("\n");
  }

  function buildEkSummaryBlock() {
    const m = collectEkMetadata();
    const lines = [];
    if (m.case_type) lines.push(`Case Type: ${m.case_type}`);
    if (m.court_complex || m.state_district) lines.push(`Court: ${[m.court_complex, m.state_district].filter(Boolean).join(", ")}`);
    if (m.act_sections) lines.push(`Acts & Sections: ${m.act_sections}`);
    if (m.police_station_fir) lines.push(`PS / FIR: ${m.police_station_fir}`);
    if (m.cause_of_action) lines.push(`\nCause of Action:\n${m.cause_of_action}`);
    if (m.valuation) lines.push(`\nValuation / Court Fee: ${m.valuation}`);
    if (m.prayer) lines.push(`\nPrayer / Relief Sought:\n${m.prayer}`);
    return lines.join("\n").trim();
  }

  function handleEkFiles(fileListObj) {
    const incoming = Array.from(fileListObj || []);
    if (!incoming.length) return;
    const notice = $("ekBundleNotice");
    const errs = [];
    for (const f of incoming) {
      if (state.ekFiles.length >= EK_MAX_FILES) {
        errs.push(`Maximum ${EK_MAX_FILES} PDFs per bundle.`);
        break;
      }
      const err = validateInternFile(f, [".pdf"], EK_SERVER_MAX_MB, EK_SERVER_MAX_MB);
      if (err) {
        errs.push(`${f.name}: ${err}`);
        continue;
      }
      if (state.ekFiles.some((x) => x.file.name === f.name && x.file.size === f.size && x.file.lastModified === f.lastModified)) {
        continue;
      }
      state.ekFiles.push({ file: f, slot: "auto" });
    }
    renderEkChecklist();
    if (errs.length && notice) {
      notice.textContent = errs.join(" ");
      notice.classList.remove("hidden");
      showToast(errs[0], "error");
    } else if (notice) {
      notice.classList.add("hidden");
    }
  }

  function renderEkChecklist() {
    const emptyEl = $("ekChecklistEmpty");
    const wrapEl = $("ekChecklistWrap");
    const bodyEl = $("ekChecklistBody");
    const dlBtn = $("btnDownloadEfilingZip");
    if (!emptyEl || !wrapEl || !bodyEl || !dlBtn) return;

    if (!state.ekFiles.length) {
      emptyEl.classList.remove("hidden");
      wrapEl.classList.add("hidden");
      bodyEl.innerHTML = "";
      dlBtn.disabled = true;
      return;
    }

    emptyEl.classList.add("hidden");
    wrapEl.classList.remove("hidden");
    dlBtn.disabled = false;

    const used = new Set(["00_Filing_Checklist.txt"]);
    const slotOptions = [
      ["auto", "Auto-Detect"],
      ["index", "01_Index.pdf"],
      ["plaint_memo", "02_Plaint_Memo.pdf"],
      ["vakalatnama", "03_Vakalatnama.pdf"],
      ["affidavit", "04_Affidavit.pdf"],
      ["annexures", "05_Annexures.pdf"],
    ];

    bodyEl.innerHTML = state.ekFiles
      .map((entry, idx) => {
        const bundleName = ekResolveBundleName(entry.slot, entry.file.name, idx + 1, used);
        const mb = entry.file.size / (1024 * 1024);
        const mbLabel = mb < 0.1 ? `${Math.max(1, Math.round(entry.file.size / 1024))} KB` : `${mb.toFixed(2)} MB`;
        let badgeCls = "ok";
        let badgeTxt = `${mbLabel} · OK`;
        if (mb > EK_HIGH_MB) {
          badgeCls = "high";
          badgeTxt = `${mbLabel} · >20 MB Compress`;
        } else if (mb > EK_WARN_MB) {
          badgeCls = "warn";
          badgeTxt = `${mbLabel} · >15 MB Check limit`;
        }
        const opts = slotOptions
          .map(([val, lbl]) => `<option value="${val}"${entry.slot === val ? " selected" : ""}>${lbl}</option>`)
          .join("");
        return `
          <tr>
            <td>${escapeHtml(entry.file.name)}</td>
            <td><select class="select-input select-sm ek-slot-sel" data-idx="${idx}">${opts}</select></td>
            <td><code>${escapeHtml(bundleName)}</code></td>
            <td><span class="ek-size-badge ${badgeCls}">${escapeHtml(badgeTxt)}</span></td>
            <td><button type="button" class="btn btn-ghost btn-xs ek-rm-file" data-idx="${idx}" aria-label="Remove file">✕</button></td>
          </tr>`;
      })
      .join("");

    bodyEl.querySelectorAll(".ek-slot-sel").forEach((sel) => {
      sel.addEventListener("change", () => {
        const i = Number(sel.dataset.idx);
        if (state.ekFiles[i]) {
          state.ekFiles[i].slot = sel.value;
          renderEkChecklist();
        }
      });
    });
    bodyEl.querySelectorAll(".ek-rm-file").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.ekFiles.splice(Number(btn.dataset.idx), 1);
        renderEkChecklist();
      });
    });
  }

  async function downloadEfilingZip() {
    if (!state.ekFiles.length || state.inFlight.has("ekZip")) return;
    const btn = $("btnDownloadEfilingZip");
    const notice = $("ekBundleNotice");
    state.inFlight.add("ekZip");
    setBtnBusy(btn, true, state.lang === "hi" ? "ZIP तैयार हो रहा है…" : "Building ZIP…");
    if (notice) notice.classList.add("hidden");

    try {
      const form = new FormData();
      form.append("metadata_json", JSON.stringify(collectEkMetadata()));
      form.append("slots_json", JSON.stringify(state.ekFiles.map((x) => x.slot)));
      state.ekFiles.forEach((x) => form.append("files", x.file));

      const res = await apiFetch(`${API_BASE}/api/efiling-kit/bundle`, { method: "POST", body: form }, API_TIMEOUT_MS);
      if (!res.ok) {
        let detail = "Failed to create e-Filing ZIP bundle.";
        try {
          const j = await res.json();
          if (j && j.detail) detail = j.detail;
        } catch (_) {}
        throw new Error(detail);
      }
      const oversized = Number(res.headers.get("X-Oversized-Count") || "0");
      const count = Number(res.headers.get("X-Bundle-File-Count") || state.ekFiles.length);
      const blob = await res.blob();
      triggerDownload(blob, "eFiling_Ready_Kit.zip");

      const msg =
        oversized > 0
          ? `Downloaded eFiling_Ready_Kit.zip (${count} PDFs + checklist). ${oversized} file(s) exceed 15 MB — check 00_Filing_Checklist.txt before uploading to eCourts. Temp copy deleted instantly.`
          : `Downloaded eFiling_Ready_Kit.zip (${count} PDFs + 00_Filing_Checklist.txt). Temporary server copy permanently deleted.`;
      if (notice) {
        notice.textContent = msg;
        notice.classList.remove("hidden");
      }
      showToast(oversized > 0 ? `ZIP ready — ${oversized} oversized PDF(s) flagged.` : "e-Filing ZIP ready & temp files deleted.", "info");
    } catch (err) {
      if (notice) showInlineNoticeWithRetry(notice, err.message || "Could not prepare ZIP bundle.", () => downloadEfilingZip());
      else showNotice(err.message || "Could not prepare ZIP bundle.", "error", () => downloadEfilingZip());
    } finally {
      state.inFlight.delete("ekZip");
      setBtnBusy(btn, false, "", t("ekDownloadZip"));
      btn.disabled = !state.ekFiles.length;
    }
  }

  // ---------- Judgment Finder ----------
  function setJudgmentMode(mode) {
    state.jdgMode = mode === "name" ? "name" : "facts";
    $("jdgModeFacts").classList.toggle("active", state.jdgMode === "facts");
    $("jdgModeName").classList.toggle("active", state.jdgMode === "name");
    $("jdgQueryInput").placeholder = state.jdgMode === "name" ? t("jdgNamePh") : t("jdgFactsPh");
  }

  async function runJudgmentSearch(e) {
    if (e && typeof e.preventDefault === "function") e.preventDefault();
    const query = $("jdgQueryInput").value.trim();
    const noticeBar = $("jdgNoticeBar");
    const metaBar = $("jdgMetaBar");
    const listEl = $("jdgResultsList");
    if (!query) {
      listEl.innerHTML = `<div class="empty-state"><div class="empty-title">${escapeHtml(t("jdgEmptyTitle"))}</div><div class="empty-sub">${escapeHtml(t("jdgEmptySub"))}</div></div>`;
      noticeBar.classList.add("hidden");
      metaBar.classList.add("hidden");
      return;
    }

    if (state.inFlight.has("jdg")) return;
    state.inFlight.add("jdg");
    const btn = $("btnSearchJudgments");
    const spin = $("jdgSpinner");
    btn.disabled = true;
    btn.classList.add("is-loading");
    btn.setAttribute("aria-busy", "true");
    spin.classList.remove("hidden");
    noticeBar.classList.add("hidden");
    metaBar.classList.add("hidden");
    renderJudgmentSkeletons(3);
    const wakeTimer = setTimeout(() => {
      if (metaBar && btn.disabled) {
        metaBar.textContent = wakingAiMsg();
        metaBar.classList.remove("hidden");
      }
    }, state.backendReady ? 3000 : 150);

    try {
      const res = await apiFetch(
        `${API_BASE}/api/judgments/search`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ query, mode: state.jdgMode }),
        },
        API_TIMEOUT_MS
      );
      clearTimeout(wakeTimer);
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Search failed.");
      state.backendReady = true;

      state.jdgResults = data.results || [];
      if (data.engine === "gemini_grounded") {
        metaBar.innerHTML = `Engine: <code>Gemini AI + Google Search Grounding</code>`;
        metaBar.classList.remove("hidden");
      } else if (data.engine === "gemini_knowledge") {
        metaBar.innerHTML = `Engine: <code>Gemini AI</code>`;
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
      clearTimeout(wakeTimer);
      metaBar.classList.add("hidden");
      listEl.innerHTML = "";
      showInlineNoticeWithRetry(noticeBar, err.message || "Could not complete judgment search.", () => runJudgmentSearch());
    } finally {
      clearTimeout(wakeTimer);
      state.inFlight.delete("jdg");
      btn.disabled = false;
      btn.classList.remove("is-loading");
      btn.setAttribute("aria-busy", "false");
      spin.classList.add("hidden");
    }
  }

  function renderJudgmentResults(results) {
    const listEl = $("jdgResultsList");
    listEl.innerHTML = "";
    if (!results.length) {
      listEl.innerHTML = `<div class="empty-state"><div class="empty-title">${escapeHtml(t("jdgNoMatchTitle"))}</div><div class="empty-sub">${escapeHtml(t("jdgNoMatchSub"))}</div></div>`;
      return;
    }

    results.forEach((item, idx) => {
      const card = document.createElement("article");
      card.className = "jdg-card";
      const courtLine = [item.court, item.year].filter(Boolean).join(" · ");
      const citationBadge = item.citation ? `<span class="jdg-citation-pill">${escapeHtml(item.citation)}</span>` : "";
      const pts =
        Array.isArray(item.key_points) && item.key_points.length
          ? `<ul class="jdg-points">${item.key_points.map((pt) => `<li>${escapeHtml(pt)}</li>`).join("")}</ul>`
          : "";
      card.innerHTML = `
        <h3 class="jdg-card-title">${escapeHtml(item.title)}</h3>
        <div class="jdg-card-court">${escapeHtml(courtLine || "Supreme Court of India")}${citationBadge}</div>
        <p class="jdg-card-summary">${escapeHtml(item.ratio || "")}</p>
        ${pts}
        <div class="jdg-card-actions">
          <button type="button" class="btn btn-primary btn-sm btn-jdg-pdf" data-idx="${idx}">${escapeHtml(t("jdgPdfBtn"))}</button>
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
    btn.textContent = state.lang === "hi" ? "PDF तैयार हो रही है…" : "Preparing PDF…";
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
      showNotice(err.message || "Error exporting judgment PDF.", "error", () => downloadJudgmentPdf(idx, btn));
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
    if (name === "law" && !state.lawLoadedOnce) {
      state.lawLoadedOnce = true;
      runLawConvert(null, true);
    }
  }

  function updateDraftFieldLabels() {
    const isRti = $("drfType") && $("drfType").value === "rti";
    const advLbl = $("drfAdvLabel");
    if (advLbl) advLbl.textContent = isRti ? t("drfApplicantLbl") : t("drfAdvLbl");
    const advInp = $("drfAdvocate");
    if (advInp) advInp.placeholder = isRti ? "Full Name & Mobile / Email" : "e.g., Adv. Prem Mishra (D/1234/2024)";
  }

  async function runCaseBrief() {
    if (state.inFlight.has("brief")) return;
    const btn = $("btnGenBrief");
    const file = $("cbFile").files[0];
    const text = $("cbText").value.trim();
    const el = $("cbResult");
    if (!file && !text) {
      showNotice("Please upload a judgment PDF/TXT or paste text.", "info");
      return;
    }
    const fileErr = validateInternFile(file, [".pdf", ".docx", ".txt"]);
    if (fileErr) {
      showNotice(fileErr, "error");
      return;
    }
    state.inFlight.add("brief");
    setBtnBusy(btn, true, state.lang === "hi" ? "तैयार हो रहा है…" : "Generating…");
    el.innerHTML = `
      <div class="field-hint" id="cbWaitHint" style="margin-bottom:10px;">${escapeHtml(state.backendReady ? (state.lang === "hi" ? "केस ब्रीफ तैयार हो रहा है…" : "Preparing case brief…") : wakingAiMsg())}</div>
      <div class="skeleton skel-line lg w-60" style="margin-bottom:12px;"></div>
      <div class="skeleton skel-line" style="margin-bottom:8px;"></div>
      <div class="skeleton skel-line w-85" style="margin-bottom:8px;"></div>
      <div class="skeleton skel-line w-40" style="margin-bottom:8px;"></div>
      <div class="skeleton skel-line"></div>
    `;
    el.classList.remove("hidden");
    const wakeTimer = setTimeout(() => {
      const hint = $("cbWaitHint");
      if (hint) hint.textContent = wakingAiMsg();
    }, state.backendReady ? 3000 : 150);
    try {
      const prep = await preparePdfOrTextForInternAi(file, text, (msg) => {
        const hint = $("cbWaitHint");
        if (hint) hint.textContent = msg;
      });
      const hint = $("cbWaitHint");
      if (hint) {
        hint.textContent = state.backendReady
          ? (prep.mode === "vision"
              ? (state.lang === "hi" ? `Gemini Vision ${prep.images.length} स्कैन पन्ने पढ़ रहा है…` : `Reading ${prep.images.length} scanned page(s) with Gemini Vision…`)
              : (state.lang === "hi" ? "AI विश्लेषण जारी है…" : "Analyzing judgment text…"))
          : wakingAiMsg();
      }
      const form = new FormData();
      if (prep.sendRawFile && file) form.append("file", file);
      form.append("text", prep.text);
      if (prep.images.length) form.append("images_json", JSON.stringify(prep.images));
      const res = await apiFetch(`${API_BASE}/api/intern/case-brief`, { method: "POST", body: form }, API_TIMEOUT_MS);
      clearTimeout(wakeTimer);
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Case brief failed.");
      state.backendReady = true;
      state.lastBrief = data.brief;
      const b = data.brief;
      el.innerHTML = `
        <div class="row-between">
          <strong style="font-family:var(--font-serif);font-size:15px;">${escapeHtml(b.title_citation || "Case Brief")}</strong>
          <div class="inline-actions" style="margin:0;">
            <button type="button" class="btn btn-secondary btn-sm" id="btnCbDocx">${escapeHtml(t("exportDocx"))}</button>
            <button type="button" class="btn btn-primary btn-sm" id="btnCbPdf">${escapeHtml(t("exportPdf"))}</button>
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
      showNotice(data.notice || "", "info");
    } catch (err) {
      clearTimeout(wakeTimer);
      el.classList.add("hidden");
      showNotice(err.message, "error", () => runCaseBrief());
    } finally {
      clearTimeout(wakeTimer);
      state.inFlight.delete("brief");
      setBtnBusy(btn, false, "", t("cbBtn"));
    }
  }

  async function exportCaseBrief(format) {
    if (!state.lastBrief || state.inFlight.has("briefExport")) return;
    state.inFlight.add("briefExport");
    const btn = format === "pdf" ? $("btnCbPdf") : $("btnCbDocx");
    const idleLabel = format === "pdf" ? t("exportPdf") : t("exportDocx");
    setBtnBusy(btn, true, state.lang === "hi" ? "डाउनलोड हो रहा है…" : "Preparing…");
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
    } finally {
      state.inFlight.delete("briefExport");
      setBtnBusy(btn, false, "", idleLabel);
    }
  }

  async function runLawConvert(e, force = false) {
    if (e && typeof e.preventDefault === "function") e.preventDefault();
    if (state.inFlight.has("law")) return;
    const query = $("lawQuery").value.trim();
    if (!force && state.lastLawQuery === query) return;
    state.inFlight.add("law");
    const btn = $("btnLawConvert");
    setBtnBusy(btn, true, state.lang === "hi" ? "खोज रहे हैं…" : "Converting…");
    state.lastLawQuery = query;
    const notice = $("lawNotice");
    const tbody = $("lawTableBody");
    notice.classList.add("hidden");
    renderTableSkeletons(tbody, 4, 4);
    try {
      const res = await apiFetch(
        `${API_BASE}/api/intern/law-convert`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ query }),
        },
        API_TIMEOUT_MS
      );
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Conversion lookup failed.");
      tbody.innerHTML = "";
      const rows = data.results || [];
      if (!rows.length) {
        tbody.innerHTML = `<tr><td colspan="4" style="text-align:center;color:var(--text-soft);padding:18px;">${escapeHtml(t("lawEmpty"))}</td></tr>`;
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
    } finally {
      state.inFlight.delete("law");
      setBtnBusy(btn, false, "", t("lawBtn"));
    }
  }

  async function runListOfDates() {
    if (state.inFlight.has("dates")) return;
    const btn = $("btnGenDates");
    const file = $("lodFile").files[0];
    const text = $("lodText").value.trim();
    const wrap = $("lodResultWrap");
    const tbody = $("lodTableBody");
    if (!file && !text) {
      showNotice("Please upload a PDF/document or paste text with dates.", "info");
      return;
    }
    const fileErr = validateInternFile(file, [".pdf", ".docx", ".txt"]);
    if (fileErr) {
      showNotice(fileErr, "error");
      return;
    }
    state.inFlight.add("dates");
    setBtnBusy(btn, true, state.lang === "hi" ? "निकाला जा रहा है…" : "Extracting…");
    wrap.classList.remove("hidden");
    renderTableSkeletons(tbody, 2, 4);
    const wakeTimer = setTimeout(() => {
      if (btn.disabled) {
        showNotice(wakingAiMsg(), "info");
      }
    }, state.backendReady ? 3000 : 150);
    try {
      const prep = await preparePdfOrTextForInternAi(file, text, (msg) => {
        showNotice(msg, "info");
      });
      if (prep.mode === "vision" && state.backendReady) {
        showNotice(
          state.lang === "hi"
            ? `Gemini Vision ${prep.images.length} स्कैन पन्ने पढ़ रहा है…`
            : `Reading ${prep.images.length} scanned page(s) with Gemini Vision…`,
          "info"
        );
      }
      const form = new FormData();
      if (prep.sendRawFile && file) form.append("file", file);
      form.append("text", prep.text);
      if (prep.images.length) form.append("images_json", JSON.stringify(prep.images));
      const res = await apiFetch(`${API_BASE}/api/intern/list-of-dates`, { method: "POST", body: form }, API_TIMEOUT_MS);
      clearTimeout(wakeTimer);
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Extraction failed.");
      state.backendReady = true;
      state.lastDates = data.events || [];
      tbody.innerHTML = "";
      if (!state.lastDates.length) {
        tbody.innerHTML = `<tr><td colspan="2" style="text-align:center;color:var(--text-soft);padding:18px;">${escapeHtml(data.notice || "No dates detected in the uploaded text.")}</td></tr>`;
      } else {
        state.lastDates.forEach((ev) => {
          const tr = document.createElement("tr");
          tr.innerHTML = `<td><strong>${escapeHtml(ev.date)}</strong></td><td>${escapeHtml(ev.event)}</td>`;
          tbody.appendChild(tr);
        });
      }
      $("btnLodDocx").classList.toggle("hidden", !state.lastDates.length);
      $("btnLodPdf").classList.toggle("hidden", !state.lastDates.length);
      showNotice(data.notice || (state.lastDates.length ? "" : "No dates detected in the text."), "info");
    } catch (err) {
      clearTimeout(wakeTimer);
      wrap.classList.add("hidden");
      showNotice(err.message, "error", () => runListOfDates());
    } finally {
      clearTimeout(wakeTimer);
      state.inFlight.delete("dates");
      setBtnBusy(btn, false, "", t("lodBtn"));
    }
  }

  async function exportListOfDates(format) {
    if (!state.lastDates.length || state.inFlight.has("datesExport")) return;
    state.inFlight.add("datesExport");
    const btn = format === "pdf" ? $("btnLodPdf") : $("btnLodDocx");
    const idleLabel = format === "pdf" ? t("exportPdf") : t("exportDocx");
    setBtnBusy(btn, true, state.lang === "hi" ? "डाउनलोड हो रहा है…" : "Preparing…");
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
    } finally {
      state.inFlight.delete("datesExport");
      setBtnBusy(btn, false, "", idleLabel);
    }
  }

  async function downloadInternDraft() {
    if (state.inFlight.has("draft")) return;
    state.inFlight.add("draft");
    const btn = $("btnDownloadDraft");
    setBtnBusy(btn, true, state.lang === "hi" ? "तैयार हो रहा है…" : "Preparing .docx…");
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
      if (!res.ok) {
        const err = await res.json();
        throw new Error(err.detail || "Draft generation failed.");
      }
      const blob = await res.blob();
      triggerDownload(blob, `${payload.draft_type}_draft.docx`);
    } catch (err) {
      showNotice(err.message, "error", () => downloadInternDraft());
    } finally {
      state.inFlight.delete("draft");
      setBtnBusy(btn, false, "", t("drfBtn"));
    }
  }

  async function formatMemorial() {
    if (state.inFlight.has("memorial")) return;
    const btn = $("btnFormatMemorial");
    const file = $("memFile").files[0];
    const text = $("memText").value.trim();
    if (!file && !text) {
      showNotice("Please upload a draft file or paste raw text.", "info");
      return;
    }
    const fileErr = validateInternFile(file, [".docx", ".txt", ".pdf"], 25, 25);
    if (fileErr) {
      showNotice(fileErr, "error");
      return;
    }
    state.inFlight.add("memorial");
    setBtnBusy(btn, true, state.lang === "hi" ? "फॉर्मेट हो रहा है…" : "Formatting…");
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
      state.inFlight.delete("memorial");
      setBtnBusy(btn, false, "", t("memBtn"));
    }
  }

  // ---------- Internship Diary (Profile + Entries persisted in localStorage) ----------
  function loadDiary() {
    try {
      const raw = localStorage.getItem(DIARY_STORAGE_KEY);
      state.diaryEntries = raw ? JSON.parse(raw) : [];
    } catch (_) {
      state.diaryEntries = [];
    }
    try {
      const pRaw = localStorage.getItem(DIARY_PROFILE_KEY);
      if (pRaw) {
        const prof = JSON.parse(pRaw);
        if (prof.student && $("dryStudent")) $("dryStudent").value = prof.student;
        if (prof.college && $("dryCollege")) $("dryCollege").value = prof.college;
        if (prof.chamber && $("dryChamber")) $("dryChamber").value = prof.chamber;
        if (prof.period && $("dryPeriod")) $("dryPeriod").value = prof.period;
      }
    } catch (_) {}
    renderDiaryTable();
  }

  function saveDiaryProfile() {
    try {
      localStorage.setItem(
        DIARY_PROFILE_KEY,
        JSON.stringify({
          student: $("dryStudent") ? $("dryStudent").value : "",
          college: $("dryCollege") ? $("dryCollege").value : "",
          chamber: $("dryChamber") ? $("dryChamber").value : "",
          period: $("dryPeriod") ? $("dryPeriod").value : "",
        })
      );
    } catch (_) {}
  }

  function saveDiary() {
    try {
      localStorage.setItem(DIARY_STORAGE_KEY, JSON.stringify(state.diaryEntries));
    } catch (_) {}
  }

  function renderDiaryTable() {
    const tbody = $("dryTableBody");
    if (!tbody) return;
    tbody.innerHTML = "";
    if (!state.diaryEntries.length) {
      tbody.innerHTML = `<tr><td colspan="5" style="color:var(--text-soft);text-align:center;padding:16px;">${escapeHtml(t("dryEmpty"))}</td></tr>`;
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
    if (state.inFlight.has("diaryExport")) return;
    if (!state.diaryEntries.length) {
      showNotice("Add at least one diary entry before exporting.", "info");
      return;
    }
    state.inFlight.add("diaryExport");
    const btn = $("btnExportDiaryPdf");
    setBtnBusy(btn, true, state.lang === "hi" ? "PDF तैयार हो रही है…" : "Preparing PDF…");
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
    } finally {
      state.inFlight.delete("diaryExport");
      setBtnBusy(btn, false, "", t("dryExportBtn"));
    }
  }

  let lastLegalTrigger = null;

  function getLegalModalContent(kind) {
    const isHi = state.lang === "hi";
    if (kind === "terms") {
      return isHi
        ? {
            title: "शर्तें व अस्वीकरण (Terms & Disclaimer)",
            sub: "eMunshi · उत्पादकता एवं दस्तावेज़ फ़ॉर्मेटिंग उपकरण",
            html: `
              <h4>1. उपकरण का उद्देश्य</h4>
              <p>eMunshi एक लीगल-टेक उत्पादकता उपकरण है जिसे अधिवक्ताओं, कोर्ट क्लर्कों, विधि छात्रों और इंटर्नों की ई-फाइलिंग तैयारी और दस्तावेज़ फ़ॉर्मेटिंग में सहायता के लिए बनाया गया है।</p>
              <h4>2. कोई कानूनी सलाह नहीं</h4>
              <p>eMunshi द्वारा तैयार कोई भी सामग्री—जिसमें AI केस ब्रीफ, तिथियों की सूची, कानून धारा रूपांतरण, निर्णय सारांश या ड्राफ्ट टेम्पलेट शामिल हैं—<strong>कानूनी सलाह (legal advice) नहीं</strong> मानी जाएगी और इससे अधिवक्ता–मुवक्किल संबंध स्थापित नहीं होता।</p>
              <h4>3. अंतिम सत्यापन की ज़िम्मेदारी</h4>
              <p>किसी भी न्यायालय या न्यायाधिकरण में अंतिम फाइलिंग प्रस्तुत करने से पहले दस्तावेज़ों की सटीकता, साइटेशन, पेज नंबर, रिडक्शन, अनुलग्नक (Annexures) और न्यायालय के नियमों के अनुरूपता की जाँच करना पूरी तरह उपयोगकर्ता की ज़िम्मेदारी है।</p>
              <h4>4. संपर्क</h4>
              <p>सुझाव या सहायता के लिए संपर्क करें: <a href="mailto:premkumarmishra.legal@gmail.com">premkumarmishra.legal@gmail.com</a></p>
            `,
          }
        : {
            title: "Terms & Disclaimer",
            sub: "eMunshi · Legal-Tech Productivity & Document Preparation Tool",
            html: `
              <h4>1. Purpose of the Tool</h4>
              <p>eMunshi is a legal-tech productivity tool designed to assist advocates, court clerks, law students, and interns with e-filing preparation, PDF organization, and document formatting.</p>
              <h4>2. Not Legal Advice</h4>
              <p>Nothing provided or generated by eMunshi—including AI-assisted Case Briefs, Lists of Dates, IPC/CrPC/IEA ↔ BNS/BNSS/BSA mappings, judgment summaries, or draft templates—constitutes <strong>legal advice</strong> or creates an advocate–client relationship.</p>
              <h4>3. User Responsibility</h4>
              <p>Users are solely responsible for reviewing and verifying the accuracy, completeness, citations, page numbering, redactions, annexures, and registry compliance of all final court filings before submitting them to any court or tribunal.</p>
              <h4>4. Support &amp; Inquiries</h4>
              <p>For questions, feedback, or corrections, contact: <a href="mailto:premkumarmishra.legal@gmail.com">premkumarmishra.legal@gmail.com</a></p>
            `,
          };
    }
    return isHi
      ? {
          title: "गोपनीयता नीति (Privacy Policy)",
          sub: "eMunshi · ज़ीरो-रिटेंशन गोपनीयता आर्किटेक्चर",
          html: `
            <h4>1. स्थानीय ब्राउज़र प्रोसेसिंग</h4>
            <p>eMunshi की <strong>ज़ीरो-रिटेंशन (Zero-Retention)</strong> व्यवस्था के अंतर्गत PDF जोड़ना (merge), तिरछे स्कैन सीधे करना (deskew), स्थायी रिडक्शन (redaction), बुकमार्क और वॉल्यूम स्प्लिट सीधे आपके ब्राउज़र में ही होते हैं—आपकी फाइलें हमारे सर्वर पर अपलोड या सेव नहीं होतीं।</p>
            <h4>2. AI Vision व केस ब्रीफ प्रोसेसिंग</h4>
            <p>जब आप AI Vision Auto-Bookmarking, Case Brief, List of Dates या एक्सपोर्ट सुविधाओं का उपयोग करते हैं, तो केवल आवश्यक अस्थायी पृष्ठ/टेक्स्ट आपके अनुरोधित आउटपुट को तैयार करने के लिए प्रोसेस किए जाते हैं और <strong>स्थायी रूप से संग्रहित नहीं</strong> किए जाते।</p>
            <h4>3. ब्राउज़र स्टोरेज (localStorage)</h4>
            <p>भाषा प्राथमिकता और इंटर्नशिप डायरी की प्रविष्टियाँ केवल आपके अपने ब्राउज़र के <code>localStorage</code> में निजी रूप से सहेजी जाती हैं, जिन्हें आप कभी भी मिटा सकते हैं।</p>
            <h4>4. गोपनीयता व सहायता संपर्क</h4>
            <p>किसी भी गोपनीयता या सहायता अनुरोध के लिए ईमेल करें: <a href="mailto:premkumarmishra.legal@gmail.com">premkumarmishra.legal@gmail.com</a></p>
          `,
        }
      : {
          title: "Privacy Policy",
          sub: "eMunshi · Zero-Retention Privacy Architecture",
          html: `
            <h4>1. Local Browser Processing</h4>
            <p>Under eMunshi's <strong>Zero-Retention Privacy</strong> model, PDF assembly, merging, deskewing, permanent black-box redaction, annexure stamping, and volume splitting happen <strong>locally in your browser</strong>. Your full filing PDFs are never uploaded to or stored on our servers.</p>
            <h4>2. AI Vision, Case Brief &amp; Exports</h4>
            <p>When you choose AI Vision Auto-Bookmarking, Case Brief, List of Dates, or document export features, only the temporary pages or extracted text required to fulfill your request are processed solely to generate the requested output and are <strong>not permanently stored</strong>. Temporary server export directories are deleted immediately after delivery.</p>
            <h4>3. Browser Storage</h4>
            <p>Your language preference and Internship Diary entries are stored strictly in your own browser's <code>localStorage</code> so you retain control and can clear them at any time.</p>
            <h4>4. Privacy &amp; Support Contact</h4>
            <p>For privacy inquiries or support requests, contact: <a href="mailto:premkumarmishra.legal@gmail.com">premkumarmishra.legal@gmail.com</a></p>
          `,
        };
  }

  function openLegalModal(kind, triggerEl) {
    const modal = $("legalModal");
    if (!modal) return;
    lastLegalTrigger = triggerEl || document.activeElement;
    const data = getLegalModalContent(kind);
    $("legalModalTitle").textContent = data.title;
    $("legalModalSub").textContent = data.sub;
    $("legalModalBody").innerHTML = data.html;
    modal.classList.remove("hidden");
    document.body.style.overflow = "hidden";
    const closeBtn = $("btnCloseLegalModal");
    if (closeBtn) closeBtn.focus();
  }

  function closeLegalModal() {
    const modal = $("legalModal");
    if (!modal || modal.classList.contains("hidden")) return;
    modal.classList.add("hidden");
    document.body.style.overflow = "";
    if (lastLegalTrigger && typeof lastLegalTrigger.focus === "function") {
      lastLegalTrigger.focus();
    }
    lastLegalTrigger = null;
  }

  function goHome(e) {
    if (e) e.preventDefault();
    switchMainTab("filing");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function init() {
    let savedLang = "en";
    try { savedLang = localStorage.getItem(LANG_STORAGE_KEY) || "en"; } catch (_) {}
    loadHealth();
    loadDiary();
    applyLanguage(savedLang, false);

    // Top-left Home logo button
    const homeBtn = $("home-btn");
    if (homeBtn) homeBtn.addEventListener("click", goHome);

    // Global Footer Legal Modals
    const btnPrivacy = $("btnOpenPrivacy");
    const btnTerms = $("btnOpenTerms");
    if (btnPrivacy) btnPrivacy.addEventListener("click", () => openLegalModal("privacy", btnPrivacy));
    if (btnTerms) btnTerms.addEventListener("click", () => openLegalModal("terms", btnTerms));
    ["btnCloseLegalModal", "btnCloseLegalModalFoot", "legalModalBackdrop"].forEach((id) => {
      const node = $(id);
      if (node) node.addEventListener("click", closeLegalModal);
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeLegalModal();
    });

    // Primary desk tabs
    $("tabFilingDesk").addEventListener("click", () => switchMainTab("filing"));
    if ($("tabSmartSort")) $("tabSmartSort").addEventListener("click", () => switchMainTab("sort"));
    if ($("tabFilingKit")) $("tabFilingKit").addEventListener("click", () => switchMainTab("kit"));
    if ($("btnLsAnalyze")) $("btnLsAnalyze").addEventListener("click", runLegalSortAnalyze);
    if ($("btnLsBuildPdf")) $("btnLsBuildPdf").addEventListener("click", runLegalSortBuild);
    if ($("btnLsReset")) {
      $("btnLsReset").addEventListener("click", () => {
        state.lsJobId = null;
        state.lsItems = [];
        state.lsWarnings = [];
        if ($("lsFilesInput")) $("lsFilesInput").value = "";
        if ($("lsAuditWrap")) $("lsAuditWrap").classList.add("hidden");
        if ($("lsNotice")) $("lsNotice").classList.add("hidden");
      });
    }
    $("tabJudgmentFinder").addEventListener("click", () => switchMainTab("judgments"));
    $("tabInternDesk").addEventListener("click", () => switchMainTab("intern"));
    window.addEventListener("emunshi:openkit", () => {
      switchMainTab("kit");
      window.scrollTo({ top: 0, behavior: "smooth" });
    });

    // Phase 1: e-Filing Ready Kit wiring
    document.querySelectorAll(".ek-subtab-btn").forEach((b) => {
      b.addEventListener("click", () => switchEkSubtab(b.dataset.ektab));
    });
    document.querySelectorAll(".ek-copy-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = $(btn.dataset.copyTarget);
        copyWithFeedback(target ? target.value : "", btn);
      });
    });
    document.querySelectorAll(".ek-dual-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const box = $("ekActSections");
        if (!box) return;
        const tag = chip.dataset.tag || "";
        const cur = box.value.trim();
        if (!cur.includes(tag)) {
          box.value = cur ? `${cur}, ${tag}` : tag;
        }
        box.focus();
      });
    });
    if ($("btnCopyPartyBlock")) {
      $("btnCopyPartyBlock").addEventListener("click", (e) => copyWithFeedback(buildEkPartyBlock(), e.currentTarget));
    }
    if ($("btnCopySummaryBlock")) {
      $("btnCopySummaryBlock").addEventListener("click", (e) => copyWithFeedback(buildEkSummaryBlock(), e.currentTarget));
    }
    if ($("ekPdfInput")) {
      $("ekPdfInput").addEventListener("change", (e) => {
        handleEkFiles(e.target.files);
        e.target.value = "";
      });
    }
    if ($("btnDownloadEfilingZip")) {
      $("btnDownloadEfilingZip").addEventListener("click", downloadEfilingZip);
    }
    if ($("btnClearEkFiles")) {
      $("btnClearEkFiles").addEventListener("click", () => {
        state.ekFiles = [];
        renderEkChecklist();
        if ($("ekBundleNotice")) $("ekBundleNotice").classList.add("hidden");
      });
    }

    // Language toggle
    document.querySelectorAll(".lang-btn").forEach((btn) => {
      btn.addEventListener("click", () => applyLanguage(btn.dataset.lang, true));
    });

    // Intern Desk sub-tabs & actions (with 300ms debounce on IPC/BNS converter)
    document.querySelectorAll(".subtab-btn").forEach((b) => {
      b.addEventListener("click", () => switchInternSubtab(b.dataset.subtab));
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
    $("drfType").addEventListener("change", updateDraftFieldLabels);
    $("btnDownloadDraft").addEventListener("click", downloadInternDraft);
    $("btnFormatMemorial").addEventListener("click", formatMemorial);

    ["dryStudent", "dryCollege", "dryChamber", "dryPeriod"].forEach((id) => {
      const inp = $(id);
      if (inp) inp.addEventListener("input", saveDiaryProfile);
    });
    $("btnAddDiaryEntry").addEventListener("click", addDiaryEntry);
    $("btnExportDiaryPdf").addEventListener("click", exportDiaryPdf);
    $("btnClearDiary").addEventListener("click", () => {
      state.diaryEntries = [];
      saveDiary();
      renderDiaryTable();
    });

    // Judgment Finder (with 300ms debounce for >= 3 chars)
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
  }

  document.addEventListener("DOMContentLoaded", init);
})();
