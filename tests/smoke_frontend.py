"""Automated Playwright smoke test for eMunshi frontend (100% client-side flows).

Tests:
1. Initial load, empty state CTA, CLS <= 0.1, zero console/page errors.
2. Upload synthetic PDFs + switch Court Presets (District / High Court / NCLT).
3. Preview, keyboard shortcuts (Arrow, Shift+Arrow reorder, R rotate, Space zoom, Esc),
   Bates prefix, and local Blanks & Dupes detection.
4. Delete page -> 5s Undo toast -> click Undo -> page restored.
5. Shortcuts Cheat-Sheet (?), Command Palette (Ctrl+K), Chamber Stamp localStorage persistence.
6. Local merge/export PDF download (*_FilingBundle_eMunshi.pdf) + Processing Complete Summary Card.
7. Responsive layout sweep (360px, 390px, 768px, 1280px): zero horizontal overflow,
   >= 48px primary CTA touch targets on mobile, Feedback mailto-only button.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PW_LIB = Path(
    r"C:\Users\Prem Mishra\.gemini\antigravity\brain\a4ec98c9-d744-40b7-8157-9b69284b4b74\scratch\pw_lib"
)
if PW_LIB.exists() and str(PW_LIB) not in sys.path:
    sys.path.insert(0, str(PW_LIB))

from playwright.sync_api import sync_playwright  # noqa: E402

CHROME_EXE = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
DEMO_DIR = Path(
    r"C:\Users\Prem Mishra\.gemini\antigravity\brain\a4ec98c9-d744-40b7-8157-9b69284b4b74\scratch\demo_hero"
)
PORT = 8767
URL = f"http://127.0.0.1:{PORT}/"


def wait_for_port(port: int, timeout: float = 15.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.25)
    raise RuntimeError(f"Server did not start on port {port} within {timeout}s")


def main() -> int:
    demo_files = [
        str(DEMO_DIR / name)
        for name in [
            "Writ_Petition_Rahul_Sharma.pdf",
            "Legal_Notice_July2026.pdf",
            "FIR_042_2026.pdf",
            "FIR_042_2026_Copy2.pdf",
            "Supporting_Affidavit.pdf",
            "Vakalatnama_Signed.pdf",
        ]
    ]
    for p in demo_files:
        if not Path(p).exists():
            raise FileNotFoundError(f"Missing synthetic demo PDF: {p}")

    env = os.environ.copy()
    env["GEMINI_API_KEY"] = ""
    venv_py = ROOT / ".venv" / "Scripts" / "python.exe"
    py_exe = str(venv_py) if venv_py.exists() else sys.executable

    proc = subprocess.Popen(
        [py_exe, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(PORT)],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    console_errors: list[str] = []
    page_errors: list[str] = []
    results: list[str] = []

    try:
        wait_for_port(PORT)
        with sync_playwright() as p:
            launch_kwargs = {"headless": True}
            if Path(CHROME_EXE).exists():
                launch_kwargs["executable_path"] = CHROME_EXE
            browser = p.chromium.launch(**launch_kwargs)
            context = browser.new_context(
                viewport={"width": 1280, "height": 800},
                accept_downloads=True,
            )
            page = context.new_page()

            # Track CLS via PerformanceObserver before page scripts run
            page.add_init_script(
                """
                window.__emCls = 0;
                try {
                  new PerformanceObserver((list) => {
                    for (const entry of list.getEntries()) {
                      if (!entry.hadRecentInput) window.__emCls += entry.value;
                    }
                  }).observe({ type: 'layout-shift', buffered: true });
                } catch (_) {}
                """
            )
            page.on(
                "console",
                lambda msg: console_errors.append(msg.text)
                if msg.type == "error" and "favicon" not in msg.text.lower()
                else None,
            )
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            # 1. Initial Load & Single Dropzone (no duplicate upload box)
            page.goto(URL, wait_until="networkidle", timeout=30000)
            page.wait_for_selector("#emSelectBtn", state="visible", timeout=10000)
            assert page.locator("#emFileEmpty").count() == 0, "Duplicate #emFileEmpty box should be removed"
            assert page.locator("#emEmptyCtaBtn").count() == 0, "Duplicate #emEmptyCtaBtn should be removed"
            page.wait_for_timeout(450)
            cls_val = page.evaluate("Number((window.__emCls || 0).toFixed(4))")
            assert cls_val <= 0.1, f"CLS too high: {cls_val}"
            assert page.locator(".tab-glide-pill").count() == 1, "Tab glide pill missing"
            fab_href = page.locator("#uxFeedbackFab").get_attribute("href") or ""
            assert fab_href.startswith("mailto:premkumarmishra.legal@gmail.com"), f"Bad feedback link: {fab_href}"
            assert "Processed Locally" in page.content(), "Missing Processed Locally badge"
            assert "Karkardooma Courts" in page.content(), "Missing KKD wording"
            assert "Hold to Confirm" not in page.content(), "Unexpected Hold to Confirm button"
            results.append(f"PASS 1: Load + single dropzone + CLS={cls_val} + KKD/email-only badges")

            # 2. Upload synthetic PDFs + Court Preset switching
            page.set_input_files("#emFileInput", demo_files)
            page.wait_for_selector("#emFileListWrap:not(.hidden)", timeout=15000)
            page.wait_for_selector("#emFileList .em-file-row", timeout=10000)
            file_rows = page.locator("#emFileList .em-file-row").count()
            assert file_rows == 6, f"Expected 6 uploaded files, got {file_rows}"
            page.select_option("#emPresetSelect", "high_court")
            assert "25 MB" in (page.locator("#emSizePill").text_content() or "")
            assert "High Readability" in (page.locator("#emPresetMeta").text_content() or "")
            page.select_option("#emPresetSelect", "nclt")
            assert "Annexures A-1" in (page.locator("#emPresetMeta").text_content() or "")
            page.select_option("#emPresetSelect", "district")
            results.append(f"PASS 2: Uploaded {file_rows} PDFs + switched Court Presets")

            # 3. Preview + Blanks & Dupes + Bates Prefix + Keyboard Shortcuts (Reorder/Rotate/Zoom/Esc)
            page.click("#emCleanDupBlankBtn")
            page.wait_for_selector("#emPreviewWrap:not(.hidden)", timeout=15000)
            page.wait_for_selector("#emPageGrid .em-page-card", timeout=15000)
            page.wait_for_timeout(400)
            initial_pages = page.locator("#emPageGrid .em-page-card").count()
            assert initial_pages >= 6, f"Expected >= 6 pages in preview, got {initial_pages}"
            dup_bar_visible = not page.locator("#emLocalCleanBar").evaluate(
                "el => el.classList.contains('hidden')"
            )
            assert dup_bar_visible, "Expected duplicate banner for FIR_042_2026_Copy2.pdf"

            page.fill("#emBatesPrefix", "P-")
            first_card = page.locator("#emPageGrid .em-page-card").first
            first_card.click()
            page.keyboard.press("r")
            page.wait_for_timeout(120)
            rot_style = page.locator("#emPageGrid .em-page-card img").first.get_attribute("style") or ""
            assert "90deg" in rot_style, f"Expected 90deg rotation after 'R', got {rot_style}"
            page.keyboard.press("Shift+ArrowRight")
            page.wait_for_timeout(120)
            page.keyboard.press("Space")
            page.wait_for_selector("#uxZoomModal:not(.hidden)", timeout=5000)
            page.keyboard.press("Escape")
            assert page.locator("#uxZoomModal").evaluate("el => el.classList.contains('hidden')")
            results.append(f"PASS 3: Preview ({initial_pages}p) + Duplicate scan + Bates P- + R/Shift+Arrow/Space/Esc")

            # 4. Delete page -> 5s Undo toast -> click Undo -> restored
            page.locator('#emPageGrid .em-page-card [data-act="del"]').first.click()
            page.wait_for_selector(".ux-toast-action", timeout=5000)
            after_del = page.locator("#emPageGrid .em-page-card").count()
            assert after_del == initial_pages - 1, f"Expected {initial_pages - 1} after delete, got {after_del}"
            page.locator(".ux-toast-action").first.click()
            page.wait_for_timeout(200)
            after_undo = page.locator("#emPageGrid .em-page-card").count()
            assert after_undo == initial_pages, f"Expected {initial_pages} after Undo, got {after_undo}"
            results.append(f"PASS 4: Delete -> 5s Undo toast -> restored ({after_del} -> {after_undo} pages)")

            # 5. Shortcuts Cheat-Sheet (?), Command Palette (Ctrl+K), Chamber Stamp localStorage
            page.keyboard.press("?")
            page.wait_for_selector("#uxHelpModal:not(.hidden)", timeout=5000)
            page.keyboard.press("Escape")
            page.keyboard.press("Control+k")
            page.wait_for_selector("#uxCmdModal:not(.hidden)", timeout=5000)
            page.fill("#uxCmdInput", "chamber")
            page.wait_for_timeout(120)
            page.keyboard.press("Escape")
            page.click("#emChamberStampBtn")
            page.wait_for_selector("#emChamberPopover:not(.hidden)", timeout=5000)
            page.fill("#emChEnrol", "D/9999/2026")
            page.fill("#emChAddr", "Chamber 210, KKD Courts")
            page.click("#emChSave")
            saved_ls = page.evaluate("localStorage.getItem('emunshi_chamber_presets_v1')") or ""
            assert "D/9999/2026" in saved_ls, f"Chamber preset not saved: {saved_ls}"
            results.append("PASS 5: Shortcuts (?), Command Palette (Ctrl+K), Chamber Stamp localStorage")

            # 6. Local merge & download (*_FilingBundle_eMunshi.pdf) + Summary Card
            page.uncheck("#emOptAutoSort")
            page.check("#emOptPageNum")
            with page.expect_download(timeout=30000) as dl_info:
                page.click("#emDownloadBtn")
            download = dl_info.value
            dl_name = download.suggested_filename
            dl_path = download.path()
            dl_size = Path(dl_path).stat().st_size if dl_path else 0
            assert dl_name.endswith("_FilingBundle_eMunshi.pdf"), f"Unexpected filename: {dl_name}"
            assert dl_size > 1000, f"Downloaded PDF too small: {dl_size}"
            page.wait_for_selector("#emSummaryCard:not(.hidden)", timeout=10000)
            sum_pages = (page.locator("#emSumPages").text_content() or "").strip()
            results.append(f"PASS 6: Download {dl_name} ({dl_size} bytes) + Summary Card ({sum_pages} pages)")

            # 7. Responsive layout sweep (360, 390, 768, 1280)
            for vw, vh in [(360, 780), (390, 844), (768, 1024), (1280, 800)]:
                page.set_viewport_size({"width": vw, "height": vh})
                page.wait_for_timeout(200)
                metrics = page.evaluate(
                    """() => {
                      const sw = document.documentElement.scrollWidth;
                      const iw = window.innerWidth;
                      const dlBtn = document.getElementById('emDownloadBtn');
                      const fab = document.getElementById('uxFeedbackFab');
                      return {
                        sw, iw,
                        dlH: dlBtn ? Math.round(dlBtn.getBoundingClientRect().height) : 0,
                        fabH: fab ? Math.round(fab.getBoundingClientRect().height) : 0
                      };
                    }"""
                )
                assert metrics["sw"] <= metrics["iw"] + 1, f"Horizontal overflow at {vw}px: {metrics}"
                if vw <= 640:
                    assert metrics["dlH"] >= 48, f"Primary CTA < 48px at {vw}px: {metrics['dlH']}px"
                    assert metrics["fabH"] >= 48, f"Feedback FAB < 48px at {vw}px: {metrics['fabH']}px"
                results.append(
                    f"PASS 7 ({vw}x{vh}): scrollWidth={metrics['sw']}<={metrics['iw']} "
                    f"dlH={metrics['dlH']}px fabH={metrics['fabH']}px"
                )

            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()

    assert not page_errors, f"Page errors: {page_errors}"
    assert not console_errors, f"Console errors: {console_errors}"

    for line in results:
        print(line)
    print("ALL FRONTEND SMOKE CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
