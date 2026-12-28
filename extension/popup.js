(function () {
  "use strict";
  const PAYLOAD_TAG = "__EMUNSHI_EFILING_V1__";
  const STORAGE_KEY = "emunshi_efiling_payload";
  const input = document.getElementById("payloadInput");
  const status = document.getElementById("status");
  const saveBtn = document.getElementById("saveBtn");
  const clearBtn = document.getElementById("clearBtn");

  function setStatus(msg, ok) {
    status.textContent = msg;
    status.style.color = ok ? "#047857" : "#991B1B";
  }

  chrome.storage.local.get([STORAGE_KEY], (res) => {
    if (res && res[STORAGE_KEY]) {
      input.value = res[STORAGE_KEY];
      setStatus("Saved payload ready for e-Courts.", true);
    }
  });

  saveBtn.addEventListener("click", () => {
    const raw = (input.value || "").trim();
    if (!raw) {
      setStatus("Paste an eMunshi JSON payload first.", false);
      return;
    }
    try {
      const parsed = JSON.parse(raw);
      if (parsed.__type !== PAYLOAD_TAG || !parsed.fields || typeof parsed.fields !== "object") {
        setStatus("Invalid payload marker. Copy again from eMunshi.", false);
        return;
      }
      chrome.storage.local.set({ [STORAGE_KEY]: raw }, () => {
        setStatus("Saved locally. Click ⚡ eMunshi Auto-Fill on e-Courts.", true);
      });
    } catch (_) {
      setStatus("Invalid JSON format.", false);
    }
  });

  clearBtn.addEventListener("click", () => {
    input.value = "";
    chrome.storage.local.remove([STORAGE_KEY], () => {
      setStatus("Cleared local payload.", true);
    });
  });
})();
