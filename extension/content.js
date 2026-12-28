/* eMunshi e-Courts Auto-Fill — Content Script (Manifest V3)
   Runs STRICTLY on https://filing.ecourts.gov.in/* (e-Filing 3.0: /pdedev/)
   - Never touches password, OTP, or captcha fields
   - Never auto-submits forms or transmits data to any server
   - Reads __EMUNSHI_EFILING_V1__ JSON from clipboard (or chrome.storage.local fallback) */

(function () {
  "use strict";
  if (location.hostname !== "filing.ecourts.gov.in") return;
  if (document.getElementById("emunshi-af-pill")) return;

  const PAYLOAD_TAG = "__EMUNSHI_EFILING_V1__";
  const STORAGE_KEY = "emunshi_efiling_payload";

  // Ignore login/captcha/security fields unconditionally
  const FORBIDDEN_RE = /password|passwd|pwd|otp|captcha|pin\s*code\s*verify|csrf|token/i;

  // Ordered matching rules (specific party prefixes before generic address/mobile/email)
  const FIELD_RULES = [
    { key: "advocate_email", re: /advocate.*e[\s\-]?mail|counsel.*e[\s\-]?mail/i },
    { key: "advocate_mobile", re: /advocate.*(?:mob|phone|contact)|counsel.*(?:mob|phone|contact)/i },
    { key: "enrollment_no", re: /enrol{1,2}ment|bar\s*reg|bar\s*council\s*(?:no|id)/i },
    { key: "advocate_name", re: /advocate\s*name|counsel\s*name|name\s*of\s*(?:advocate|counsel)/i },

    { key: "petitioner_email", re: /(?:petitioner|complainant|plaintiff|appellant|applicant|litigant).*e[\s\-]?mail/i },
    { key: "petitioner_mobile", re: /(?:petitioner|complainant|plaintiff|appellant|applicant|litigant).*(?:mob|phone|contact)/i },
    { key: "petitioner_address", re: /(?:petitioner|complainant|plaintiff|appellant|applicant).*(?:addr|residen)/i },
    { key: "petitioner_name", re: /(?:petitioner|complainant|plaintiff|appellant|applicant).*(?:name|$)|party\s*name/i },

    { key: "respondent_address", re: /(?:respondent|accused|defendant|opposite).*(?:addr|residen)/i },
    { key: "respondent_name", re: /(?:respondent|accused|defendant|opposite).*(?:name|$)/i },

    { key: "prayer_summary", re: /prayer|relief\s*sought/i },
    { key: "acts_sections", re: /\bacts?\b.*\bsections?\b|\bunder\s*section\b|\bsections?\b|\bacts?\b/i },
    { key: "subject", re: /subject|cause\s*of\s*action|brief\s*facts|matter\s*title/i },
    { key: "case_type", re: /case\s*type|nature\s*of\s*(?:case|suit)/i },
    { key: "court_name", re: /court\s*name|establishment|forum/i },

    // Generic fallbacks (only when the field isn't clearly marked respondent/advocate/login)
    { key: "petitioner_mobile", re: /\b(?:mobile|mob\.?\s*no|phone\s*no)\b/i },
    { key: "petitioner_email", re: /\be[\s\-]?mail\b/i },
    { key: "petitioner_address", re: /\baddress\b/i },
  ];

  function isLoginOrCaptchaField(el) {
    if (!el || el.disabled || el.readOnly) return true;
    const type = String(el.type || "").toLowerCase();
    if (["password", "hidden", "file", "submit", "button", "checkbox", "radio", "image", "reset"].includes(type)) {
      return true;
    }
    const meta = `${el.name || ""} ${el.id || ""} ${el.placeholder || ""} ${el.getAttribute("aria-label") || ""} ${el.autocomplete || ""}`;
    return FORBIDDEN_RE.test(meta);
  }

  function getFieldLabelText(el) {
    const parts = [];
    if (el.id) {
      try {
        const lbl = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
        if (lbl && lbl.innerText) parts.push(lbl.innerText);
      } catch (_) {}
    }
    const wrapLbl = el.closest("label");
    if (wrapLbl && wrapLbl.innerText) parts.push(wrapLbl.innerText);

    const row = el.closest(".form-group, .row, tr, td, .field, .col, .col-sm-6, .col-md-6, .col-md-4");
    if (row) {
      const lblEl = row.querySelector("label, th, .control-label");
      if (lblEl && lblEl.innerText) parts.push(lblEl.innerText);
      else if (el.tagName !== "TEXTAREA") {
        const prev = el.previousElementSibling;
        if (prev && prev.innerText) parts.push(prev.innerText);
      }
    }
    parts.push(el.getAttribute("aria-label") || "");
    parts.push(el.placeholder || "");
    parts.push(el.name || "");
    parts.push(el.id || "");
    return parts.join(" ").replace(/\s+/g, " ").trim().slice(0, 220);
  }

  function setNativeValue(el, value) {
    const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    const desc = Object.getOwnPropertyDescriptor(proto, "value");
    if (desc && typeof desc.set === "function") {
      desc.set.call(el, value);
    } else {
      el.value = value;
    }
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
    el.dispatchEvent(new Event("blur", { bubbles: true }));
  }

  function parsePayload(raw) {
    if (!raw || typeof raw !== "string") return null;
    try {
      const obj = JSON.parse(raw.trim());
      if (obj && obj.__type === PAYLOAD_TAG && obj.fields && typeof obj.fields === "object") {
        return obj.fields;
      }
      if (obj && obj.marker === PAYLOAD_TAG && obj.data && typeof obj.data === "object") {
        return obj.data;
      }
    } catch (_) {}
    return null;
  }

  async function loadPayload() {
    // 1. Prefer latest clipboard JSON (copied straight from eMunshi)
    try {
      if (navigator.clipboard && navigator.clipboard.readText) {
        const txt = await navigator.clipboard.readText();
        const parsed = parsePayload(txt);
        if (parsed) return parsed;
      }
    } catch (_) {}
    // 2. Fallback: payload pasted into the extension popup (stored locally only)
    try {
      if (typeof chrome !== "undefined" && chrome.storage && chrome.storage.local) {
        const stored = await chrome.storage.local.get([STORAGE_KEY]);
        if (stored && stored[STORAGE_KEY]) {
          const parsed = parsePayload(stored[STORAGE_KEY]);
          if (parsed) return parsed;
        }
      }
    } catch (_) {}
    return null;
  }

  function showToast(msg, isError) {
    let t = document.getElementById("emunshi-af-toast");
    if (!t) {
      t = document.createElement("div");
      t.id = "emunshi-af-toast";
      t.style.cssText = [
        "position:fixed", "right:20px", "bottom:74px", "z-index:2147483647",
        "max-width:310px", "padding:10px 14px", "border-radius:10px",
        "font:600 13px/1.35 system-ui,-apple-system,sans-serif",
        "box-shadow:0 10px 26px rgba(15,23,42,.28)",
        "border:1px solid #C8A25A", "transition:opacity .2s ease",
      ].join(";");
      document.body.appendChild(t);
    }
    t.style.background = isError ? "#7F1D1D" : "#0F172A";
    t.style.color = "#FFFFFF";
    t.textContent = msg;
    t.style.opacity = "1";
    clearTimeout(t.__timer);
    t.__timer = setTimeout(() => { t.style.opacity = "0"; }, 4200);
  }

  async function runAutoFill() {
    const fields = await loadPayload();
    if (!fields) {
      showToast("No eMunshi payload found. Click 'Copy Payload & Open e-Filing 3.0' on eMunshi first (or paste it in the extension popup).", true);
      return;
    }

    const inputs = Array.from(document.querySelectorAll("input, textarea"));
    let filledCount = 0;

    for (const el of inputs) {
      if (isLoginOrCaptchaField(el)) continue;
      // Do not overwrite user-typed values already present unless empty
      if (el.value && el.value.trim().length > 0) continue;
      // Skip non-visible elements
      const rect = el.getBoundingClientRect();
      if (rect.width === 0 || rect.height === 0) continue;

      const labelText = getFieldLabelText(el);
      if (!labelText || FORBIDDEN_RE.test(labelText)) continue;

      let matchedKey = null;
      for (const rule of FIELD_RULES) {
        if (rule.re.test(labelText) && fields[rule.key]) {
          matchedKey = rule.key;
          break;
        }
      }
      if (!matchedKey) continue;

      const val = String(fields[matchedKey] || "").trim();
      if (!val) continue;

      setNativeValue(el, val);
      el.style.outline = "2px solid #059669";
      el.style.outlineOffset = "1px";
      filledCount++;
    }

    if (filledCount > 0) {
      showToast(`Filled ${filledCount} field${filledCount === 1 ? "" : "s"}. Please review & submit.`, false);
    } else {
      showToast("No matching empty fields found on this step. Navigate to a filing tab and try again.", true);
    }
  }

  function createFloatingButton() {
    const btn = document.createElement("button");
    btn.id = "emunshi-af-pill";
    btn.type = "button";
    btn.textContent = "⚡ eMunshi Auto-Fill";
    btn.title = "Drag to move · Click to fill form fields from your eMunshi payload";
    btn.style.cssText = [
      "position:fixed", "right:20px", "bottom:22px", "z-index:2147483647",
      "padding:10px 16px", "border-radius:999px",
      "background:#0F172A", "color:#FFFFFF",
      "border:1.5px solid #C8A25A",
      "font:600 13px/1 system-ui,-apple-system,sans-serif",
      "cursor:grab", "box-shadow:0 8px 22px rgba(15,23,42,.3)",
      "user-select:none", "touch-action:none",
    ].join(";");

    let dragStart = null;
    let moved = false;

    btn.addEventListener("pointerdown", (e) => {
      dragStart = { x: e.clientX, y: e.clientY, left: btn.getBoundingClientRect().left, top: btn.getBoundingClientRect().top };
      moved = false;
      btn.setPointerCapture(e.pointerId);
      btn.style.cursor = "grabbing";
    });
    btn.addEventListener("pointermove", (e) => {
      if (!dragStart) return;
      const dx = e.clientX - dragStart.x;
      const dy = e.clientY - dragStart.y;
      if (Math.abs(dx) > 4 || Math.abs(dy) > 4) moved = true;
      if (moved) {
        const nx = Math.max(8, Math.min(window.innerWidth - btn.offsetWidth - 8, dragStart.left + dx));
        const ny = Math.max(8, Math.min(window.innerHeight - btn.offsetHeight - 8, dragStart.top + dy));
        btn.style.left = `${nx}px`;
        btn.style.top = `${ny}px`;
        btn.style.right = "auto";
        btn.style.bottom = "auto";
      }
    });
    btn.addEventListener("pointerup", () => {
      btn.style.cursor = "grab";
      const wasDrag = moved;
      dragStart = null;
      moved = false;
      if (!wasDrag) runAutoFill();
    });

    document.body.appendChild(btn);
  }

  // Only show floating pill once user is past login (or whenever inputs beyond password exist)
  function maybeMount() {
    const hasLoginOnly = document.querySelectorAll('input[type="password"]').length > 0
      && document.querySelectorAll("input:not([type='password']):not([type='hidden']), textarea").length <= 3;
    if (!hasLoginOnly && !document.getElementById("emunshi-af-pill")) {
      createFloatingButton();
    }
  }

  maybeMount();
  setTimeout(maybeMount, 2000);
})();
