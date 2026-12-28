# eMunshi e-Courts Auto-Fill (Chrome Extension — Manifest V3)

Lightweight, privacy-first helper that reads your **`__EMUNSHI_EFILING_V1__`** JSON payload from the clipboard (or pasted locally in the popup) and fills empty form inputs on **`https://filing.ecourts.gov.in/pdedev/*`** in one click.

## Privacy & Safety Guarantees
- **Strict host scope:** Runs **only** on `https://filing.ecourts.gov.in/pdedev/*` (and `https://filing.ecourts.gov.in/*` for login redirects).
- **Zero backend / zero tracking:** Data stays strictly in your clipboard or browser `chrome.storage.local`.
- **Never touches credentials:** Password, OTP, and captcha fields are explicitly skipped.
- **Never auto-submits:** Filled fields receive a subtle green outline so you can review everything before submitting.

## 3-Step Unpacked Installation
1. Open **`chrome://extensions`** in Google Chrome (or Edge: `edge://extensions`).
2. Toggle **Developer mode** ON (top-right corner).
3. Click **Load unpacked** and select this **`extension/`** folder inside `eMunshi`.

## Usage
1. On **eMunshi** (`https://emunshi-in.web.app/`), upload your filing PDFs and click **`⚡ File on e-Courts (Auto-Fill)`**.
2. Review/edit extracted fields, then click **`Copy Payload & Open e-Filing 3.0`**.
3. Log in to **`https://filing.ecourts.gov.in/pdedev/`**, open a filing form tab, and click the draggable **`⚡ eMunshi Auto-Fill`** button at the bottom-right.
   - If your browser blocks clipboard read, open the extension popup, paste the JSON payload, click **Save Locally**, and click **`⚡ eMunshi Auto-Fill`** again.
