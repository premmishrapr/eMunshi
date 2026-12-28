"""
Unit tests for backend/legal_sorter.py covering:
  1. Mode B (Civil Suit, NO Index -> auto-generated clickable INDEX + 1:1 TOC + chronological annexures)
  2. Mode A WITH numbering (replace_index=True AND replace_index=False with search_for() overlay ->
     strict Index-only TOC preserving exact prefixes, missing row omitted, extra doc excluded, 1:1 LINK_GOTO sync)
  3. Mode A WITHOUT numbering (unnumbered INDEX -> strict order, ZERO invented 1./2. prefixes, 1:1 LINK_GOTO sync)
  4. Offline deterministic fallback mode (GEMINI_API_KEY unset) + FastAPI TestClient round-trip
"""

from __future__ import annotations

import io
import os
import re
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
import pymupdf as fitz

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.legal_sorter import (
    analyze_legal_bundle,
    build_sorted_filing_pdf,
    compress_pdf_to_target,
    extract_reference_ids,
    sanitize_pdf_filename,
)
from backend.main import JOBS, app


def _make_text_pdf(path: str, pages_text: list[str]) -> str:
    doc = fitz.open()
    for txt in pages_text:
        p = doc.new_page(width=595.28, height=841.89)
        p.insert_textbox(fitz.Rect(50, 60, 545, 790), txt, fontsize=11, fontname="tiro")
    doc.save(path)
    doc.close()
    return path


def _make_scan_pdf(path: str, seed_text: str, brightness_shift: int = 0) -> str:
    bg = max(200, min(255, 250 + brightness_shift))
    img = Image.new("RGB", (600, 840), (bg, bg, bg))
    d = ImageDraw.Draw(img)
    for i in range(6):
        y = 120 + i * 95
        d.rectangle([60, y, 520 - (i % 2) * 80, y + 18], fill=(20, 20, 20))
    d.text((60, 60), seed_text, fill=(0, 0, 0))
    doc = fitz.open()
    p = doc.new_page(width=595.28, height=841.89)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    p.insert_image(fitz.Rect(20, 20, 575, 820), stream=buf.getvalue())
    doc.save(path)
    doc.close()
    return path


def _goto_targets(doc: fitz.Document, page_index: int = 0) -> set[int]:
    """Return 1-based target pages of all fitz.LINK_GOTO links on the Index page."""
    return {
        lk["page"] + 1
        for lk in doc[page_index].get_links()
        if lk.get("kind") == fitz.LINK_GOTO and isinstance(lk.get("page"), int)
    }


def test_mode_b_auto_index_links_and_toc_sync() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        entries = [
            {
                "filename": "speed_post_receipt.pdf",
                "path": _make_text_pdf(os.path.join(tmp, "speed_post_receipt.pdf"), [
                    "INDIA POST SPEED POST RECEIPT\nConsignment No. ED123456789IN\nTrack Consignment proof of service dated 20.08.2024",
                ]),
            },
            {
                "filename": "legal_notice.pdf",
                "path": _make_text_pdf(os.path.join(tmp, "legal_notice.pdf"), [
                    "LEGAL NOTICE\nDated: 15.08.2024\nTo Shri Mohan Lal, demand notice calling upon repayment of dues.",
                ]),
            },
            {
                "filename": "sale_deed.pdf",
                "path": _make_text_pdf(os.path.join(tmp, "sale_deed.pdf"), [
                    "SALE DEED\nDated: 10.02.2022\nRegistered sale deed executed between ABC and XYZ for Plot No. 14.",
                ]),
            },
            {
                "filename": "vakalatnama.pdf",
                "path": _make_text_pdf(os.path.join(tmp, "vakalatnama.pdf"), [
                    "VAKALATNAMA\nIn the Court of Civil Judge, Saket\nI hereby appoint Adv. Rajesh Sharma as counsel.",
                ]),
            },
            {
                "filename": "affidavit.pdf",
                "path": _make_text_pdf(os.path.join(tmp, "affidavit.pdf"), [
                    "SUPPORTING AFFIDAVIT\nI, Ramesh Kumar, do hereby solemnly affirm and declare on oath that the plaint is true.",
                ]),
            },
            {
                "filename": "civil_plaint.pdf",
                "path": _make_text_pdf(os.path.join(tmp, "civil_plaint.pdf"), [
                    "IN THE COURT OF CIVIL JUDGE, SAKET\nRamesh Kumar v. Mohan Lal\nPLAINT\nSuit for recovery of possession and mesne profits. Page 1 content.",
                    "Facts continued: Defendant defaulted despite repeated demands. Verification follows.",
                ]),
            },
        ]

        report = analyze_legal_bundle(entries, use_ai=False, annexure_style="P")
        assert report["mode"] == "hierarchy_auto_index"
        roles = [it["role"] for it in report["items"]]
        # Part 1 canonical FILING_SEQUENCE_ORDER places AUTHORIZATION (Vakalatnama) after ANNEXURE
        assert roles == [
            "MAIN_PLEADING",
            "VERIFICATION_OR_AFFIDAVIT",
            "ANNEXURE",
            "ANNEXURE",
            "ANNEXURE",
            "AUTHORIZATION",
        ], f"Unexpected order: {roles}"

        annexes = [it for it in report["items"] if it["role"] == "ANNEXURE"]
        assert annexes[0]["date_iso"] == "2022-02-10" and annexes[0]["annexure_label"] == "Annexure P-1"
        assert annexes[1]["date_iso"] == "2024-08-15" and annexes[1]["annexure_label"] == "Annexure P-2"
        assert annexes[2]["date_iso"] == "2024-08-20" and annexes[2]["annexure_label"] == "Annexure P-3"

        out_pdf = os.path.join(tmp, "out_civil.pdf")
        meta = build_sorted_filing_pdf(
            report["_groups"], out_pdf,
            court_name=report["court_name"], case_title=report["case_title"],
            mode=report["mode"],
        )
        assert meta["total_pages"] == 8

        doc = fitz.open(out_pdf)
        try:
            idx_text = doc[0].get_text("text")
            assert "INDEX" in idx_text
            # 1. Standard Indian Court Convention: INDEX page MUST be unnumbered!
            assert "Page 1 of" not in idx_text, f"INDEX page must NOT have Page 1 stamp: {idx_text}"
            # 2. First body page after INDEX is Page 1 of M (M = 8 - 1 = 7)
            assert "Page 1 of 7" in doc[1].get_text("text")
            assert "Page 7 of 7" in doc[7].get_text("text")
            # 3. INDEX table displays post-Index body page numbers (1–2 for Complaint, 7 for Speed Post)
            assert "1–2" in idx_text
            assert "\n7\n" in idx_text or idx_text.rstrip().endswith("7") or " 7" in idx_text
            # 4. Transparent page number stamp: NO opaque/white filled rect behind top-right corner
            p_w = doc[1].rect.width
            top_right_fills = [
                dr for dr in doc[1].get_drawings()
                if dr.get("fill") is not None
                and dr["rect"].y0 <= 25
                and dr["rect"].x1 >= p_w - 140
            ]
            assert not top_right_fills, f"Unexpected filled rectangle behind page number: {top_right_fills}"

            toc = doc.get_toc()
            links = doc[0].get_links()
            link_targets = _goto_targets(doc, 0)
            toc_body_pages = {t[2] for t in toc[1:]}
            print("Mode B TOC:", toc)
            print("Mode B link targets:", sorted(link_targets), f"({len(links)} link rects)")

            # Every generated body row has BOTH a bookmark AND clickable LINK_GOTO rects pointing to physical pages
            assert toc[0][1] == "Index" and toc[0][2] == 1
            assert len(toc) == 1 + len(report["items"])  # 1:1 flat, no extra parent node
            assert link_targets == toc_body_pages == {2, 4, 5, 6, 7, 8}
            # 3 core rows (part+page) + 3 annex rows (part+annex+page) = 15 link rects
            assert len(links) == (3 * 2) + (3 * 3)
        finally:
            doc.close()
    print("MODE_B_AUTO_INDEX_LINKS_AND_TOC_OK")


def test_mode_a_numbered_index_strict_toc_and_links() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        scan1 = _make_scan_pdf(os.path.join(tmp, "scan_letter_1.pdf"), "SCANNED LETTER REF 441")
        scan2 = _make_scan_pdf(os.path.join(tmp, "scan_letter_copy.pdf"), "SCANNED LETTER REF 441", brightness_shift=-4)
        mixed_pdf = _make_text_pdf(os.path.join(tmp, "mixed_bundle.pdf"), [
            "CONSUMER COMPLAINT\nComplaint under Section 35 of Consumer Protection Act.\nComplainant A v. Builder B.",
            "INDEX\nS.No. | Particulars | Annexure | Page No.\n"
            "1. Consumer Complaint\n"
            "2. Agreement to Sell | Annexure A\n"
            "3. Grievance Portal Record | Annexure B\n"
            "4. Speed Post Receipt\n",
        ])
        portal_1 = _make_text_pdf(os.path.join(tmp, "portal_part1.pdf"), [
            "GRIEVANCE PORTAL PRINTOUT\nGrievance No. PGC-2025-881\nSubmitted online regarding defective flat.",
        ])
        portal_2 = _make_text_pdf(os.path.join(tmp, "portal_part2.pdf"), [
            "GRIEVANCE PORTAL PRINTOUT\nGrievance No. PGC-2025-881\nStatus update: Escalated to Nodal Officer.",
        ])
        postal = _make_text_pdf(os.path.join(tmp, "postal.pdf"), [
            "SPEED POST RECEIPT\nConsignment No. RK987654321IN\nProof of service to Opposite Party.",
        ])

        report = analyze_legal_bundle([
            {"filename": "mixed_bundle.pdf", "path": mixed_pdf},
            {"filename": "scan_letter_1.pdf", "path": scan1},
            {"filename": "scan_letter_copy.pdf", "path": scan2},
            {"filename": "portal_part1.pdf", "path": portal_1},
            {"filename": "portal_part2.pdf", "path": portal_2},
            {"filename": "postal.pdf", "path": postal},
        ], use_ai=False)

        assert report["mode"] == "index_first"
        assert report["items"][0]["role"] == "INDEX"
        assert any(d["reason"] == "perceptual_image" for d in report["duplicates"])
        assert any("Annexure A" in m.get("annexure", "") for m in report["missing_items"])
        assert any(w["code"] == "EXTRA_DOCUMENT" for w in report["warnings"])

        # Sub-test 2a: replace_index=True (clean updated court INDEX with navy underlined LINK_GOTO)
        out_replaced = os.path.join(tmp, "out_mode_a_replaced.pdf")
        meta1 = build_sorted_filing_pdf(
            report["_groups"], out_replaced,
            court_name=report["court_name"], case_title=report["case_title"],
            missing_items=report["missing_items"], skip_duplicates=True,
            replace_index=True, mode=report["mode"],
        )
        assert meta1["total_pages"] == 6  # 1 Index + 1 Complaint + 2 Portal + 1 Postal + 1 Extra Scan
        doc1 = fitz.open(out_replaced)
        try:
            toc1 = doc1.get_toc()
            links1 = _goto_targets(doc1, 0)
            print("Mode A (numbered, replaced) TOC:", toc1)
            print("Mode A (numbered, replaced) link targets:", sorted(links1))
            # Rule 3 (Zero Silent Orphan Pages): Index + 3 matched rows in exact order + E1 extra evidence annexure
            # Missing row 2 omitted from TOC, NO "Annexures" parent node!
            assert len(toc1) == 5, f"Expected 5 TOC entries (Index + 3 matched + E1 extra), got {toc1}"
            assert toc1[0] == [1, "Index", 1]
            assert toc1[1][1].startswith("1. ") and toc1[1][2] == 2
            assert toc1[2][1].startswith("3. ") and "ANNEXURE B" in toc1[2][1].upper() and toc1[2][2] == 3
            assert toc1[3][1].startswith("4. ") and toc1[3][2] == 5
            assert toc1[4][1].startswith("E1. ") and "ANNEXURE ADDL-1" in toc1[4][1].upper() and toc1[4][2] == 6
            assert not any("Annexures" == t[1] for t in toc1)
            assert not any("Agreement" in t[1] for t in toc1)
            assert links1 == {t[2] for t in toc1[1:]} == {2, 3, 5, 6}
            assert "ANNEXURE ADDL-1" in doc1[5].get_text("text")
            assert any(m.get("needs_review") and m.get("annexure_code") == "ANNEXURE ADDL-1" for m in meta1["manifest_items"])
            assert "MISSING" in doc1[0].get_text("text")
        finally:
            doc1.close()

        # Sub-test 2b: replace_index=False (preserve original uploaded INDEX + search_for() invisible LINK_GOTO overlay)
        out_orig = os.path.join(tmp, "out_mode_a_orig.pdf")
        meta2 = build_sorted_filing_pdf(
            report["_groups"], out_orig,
            missing_items=report["missing_items"], skip_duplicates=True,
            replace_index=False, mode=report["mode"],
        )
        doc2 = fitz.open(out_orig)
        try:
            toc2 = doc2.get_toc()
            links2 = _goto_targets(doc2, 0)
            print("Mode A (numbered, original overlay) link targets:", sorted(links2), f"({len(doc2[0].get_links())} rects)")
            assert toc2 == toc1
            # Original uploaded Index only has text for the 3 matched rows (extra E1 wasn't in original Index text)
            assert links2 == {2, 3, 5}
            assert meta2["index_links_count"] >= 3
        finally:
            doc2.close()
    print("MODE_A_NUMBERED_INDEX_STRICT_TOC_AND_LINKS_OK")


def test_mode_a_unnumbered_index_no_invented_prefixes() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        idx_pdf = _make_text_pdf(os.path.join(tmp, "index_unnumbered.pdf"), [
            "INDEX\n"
            "Consumer Complaint\n"
            "Grievance Portal Record | Annexure B\n"
            "Speed Post Receipt\n",
        ])
        comp_pdf = _make_text_pdf(os.path.join(tmp, "complaint.pdf"), [
            "CONSUMER COMPLAINT\nComplaint under Section 35 of Consumer Protection Act.",
        ])
        portal_pdf = _make_text_pdf(os.path.join(tmp, "portal.pdf"), [
            "GRIEVANCE PORTAL PRINTOUT\nGrievance No. PGC-2025-999\nDetails of grievance.",
        ])
        postal_pdf = _make_text_pdf(os.path.join(tmp, "postal.pdf"), [
            "SPEED POST RECEIPT\nConsignment No. EE112233445IN\nProof of service.",
        ])

        report = analyze_legal_bundle([
            {"filename": "postal.pdf", "path": postal_pdf},
            {"filename": "index_unnumbered.pdf", "path": idx_pdf},
            {"filename": "portal.pdf", "path": portal_pdf},
            {"filename": "complaint.pdf", "path": comp_pdf},
        ], use_ai=False)
        assert report["mode"] == "index_first"

        out_pdf = os.path.join(tmp, "out_unnumbered.pdf")
        build_sorted_filing_pdf(
            report["_groups"], out_pdf,
            missing_items=report["missing_items"],
            replace_index=True, mode=report["mode"],
        )
        doc = fitz.open(out_pdf)
        try:
            toc = doc.get_toc()
            links = _goto_targets(doc, 0)
            print("Mode A (unnumbered) TOC:", toc)
            assert len(toc) == 4
            assert toc[0] == [1, "Index", 1]
            # Strictly NO invented "1.", "2.", "3." prefixes on unnumbered Index rows!
            for _, title, _ in toc[1:]:
                assert not re.match(r"^\d+[\.\)\s]", title), f"Invented numbering prefix found in '{title}'"
            assert toc[1][1] == "Consumer Complaint" and toc[1][2] == 2
            assert toc[2][1] == "ANNEXURE B: Grievance Portal Record" and toc[2][2] == 3
            assert toc[3][1] == "Speed Post Receipt" and toc[3][2] == 4
            assert links == {2, 3, 4} == {t[2] for t in toc[1:]}
        finally:
            doc.close()
    print("MODE_A_UNNUMBERED_INDEX_OK")


def test_offline_fallback_and_api_roundtrip() -> None:
    old_key = os.environ.pop("GEMINI_API_KEY", None)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            p1 = _make_text_pdf(os.path.join(tmp, "bail_app.pdf"), [
                "BEFORE THE HON'BLE HIGH COURT OF DELHI\nState v. Arun Kumar\nBAIL APPLICATION\nApplication under Section 482 BNSS (438 CrPC).",
            ])
            p2 = _make_text_pdf(os.path.join(tmp, "misc_doc.pdf"), [
                "Random supplementary note with no legal label inside.",
            ])
            report = analyze_legal_bundle(
                [{"filename": "misc_doc.pdf", "path": p2}, {"filename": "bail_app.pdf", "path": p1}],
                use_ai=True,
            )
            assert report["ai_used"] is False
            assert report["items"][0]["role"] == "MAIN_PLEADING"
            assert report["items"][1]["role"] == "MISC_UNCLASSIFIED"

            tc = TestClient(app)
            with open(p1, "rb") as f1, open(p2, "rb") as f2:
                ra = tc.post(
                    "/api/legal-sort/analyze",
                    data={"use_ai": "false"},
                    files=[
                        ("files", ("misc_doc.pdf", f2.read(), "application/pdf")),
                        ("files", ("bail_app.pdf", f1.read(), "application/pdf")),
                    ],
                )
            assert ra.status_code == 200, ra.text
            adata = ra.json()
            jid = adata["job_id"]
            assert jid in JOBS
            gids = [it["group_id"] for it in adata["items"]]
            rb = tc.post(
                "/api/legal-sort/build",
                json={"job_id": jid, "item_order": gids, "skip_duplicates": True, "enable_pagination": True},
            )
            assert rb.status_code == 200
            assert rb.headers.get("X-Zero-Retention-Deleted") == "true"
            assert rb.content.startswith(b"%PDF-")
            assert jid not in JOBS
    finally:
        if old_key is not None:
            os.environ["GEMINI_API_KEY"] = old_key
    print("OFFLINE_FALLBACK_AND_API_ROUNDTRIP_OK")


def test_spaced_digit_id_grouping() -> None:
    """Handwritten/OCR scans with spaces inside numeric IDs (e.g. '400 94260013388') group under their tracker row."""
    with tempfile.TemporaryDirectory() as tmp:
        idx_pdf = _make_text_pdf(os.path.join(tmp, "index.pdf"), [
            "INDEX\n"
            "1. Formal Complaint\n"
            "2. Grievance No. 40094260013388 Tracker & Endorsements | Annexure E\n",
        ])
        comp_pdf = _make_text_pdf(os.path.join(tmp, "complaint.pdf"), [
            "BEFORE THE HON'BLE COMMISSION\nFORMAL COMPLAINT\nMain pleading body.",
        ])
        tracker_pdf = _make_text_pdf(os.path.join(tmp, "tracker.pdf"), [
            "Complaint Code : 40094260013388\nStatus: Under examination.",
        ])
        endorse_pdf = _make_text_pdf(os.path.join(tmp, "handwritten_slip.pdf"), [
            "Endorsement Slip\nRef: 400 94260013388\nForwarded to JE/EE for inspection.",
        ])
        report = analyze_legal_bundle([
            {"filename": "handwritten_slip.pdf", "path": endorse_pdf},
            {"filename": "index.pdf", "path": idx_pdf},
            {"filename": "tracker.pdf", "path": tracker_pdf},
            {"filename": "complaint.pdf", "path": comp_pdf},
        ], use_ai=False)
        assert report["mode"] == "index_first"
        annex_e = [it for it in report["items"] if "Annexure E" in (it.get("annexure_label") or "")]
        # Distinct formats (Portal Tracker vs Endorsement Slip) stay SEPARATE Annexures right in Annexure E's slot!
        assert len(annex_e) == 2, f"Expected 2 separate Annexure E items (tracker + endorsement slip), got {report['items']}"
        assert sum(it["kept_pages"] for it in annex_e) == 2
        assert any("handwritten_slip.pdf" in it["source_names"] for it in annex_e)
        assert not any(it.get("is_extra") for it in report["items"]), f"Slip should not fall to extra: {report['items']}"
    print("SPACED_DIGIT_ID_GROUPING_OK")


def test_six_efiling_features() -> None:
    # 1. Sanitizer checks
    assert sanitize_pdf_filename('A/B:C*D?"E<F>G|H v/s I') == "A B C D E F G H vs I.pdf"
    long_fn = sanitize_pdf_filename("X" * 120 + " vs " + "Y" * 50)
    assert long_fn.endswith(".pdf") and len(long_fn) <= 80

    with tempfile.TemporaryDirectory() as tmp:
        # 2. Two-party boilerplate stripping -> "Ramesh Kumar vs Mohan Lal.pdf"
        case_pdf = _make_text_pdf(os.path.join(tmp, "case.pdf"), [
            "BEFORE THE HON'BLE HIGH COURT OF DELHI\n"
            "Shri Ramesh Kumar, S/o Late Ram Lal, R/o House 12, Delhi ... Petitioner\n"
            "Versus\n"
            "M/s Mohan Lal Enterprises, Through its Director, Mumbai ... Respondent\n"
            "WRIT PETITION\nPrayer: Allow petition.\nVerification: Verified at Delhi.",
        ])
        blank_img = Image.new("RGB", (600, 840), (255, 255, 255))
        blank_pdf = os.path.join(tmp, "blank.pdf")
        bdoc = fitz.open()
        bp = bdoc.new_page(width=595.28, height=841.89)
        bbuf = io.BytesIO()
        blank_img.save(bbuf, format="JPEG", quality=80)
        bp.insert_image(fitz.Rect(0, 0, 595.28, 841.89), stream=bbuf.getvalue())
        bdoc.save(blank_pdf)
        bdoc.close()

        # Landscape suspect page
        land_pdf = os.path.join(tmp, "landscape.pdf")
        ldoc = fitz.open()
        lp = ldoc.new_page(width=841.89, height=595.28)
        lp.insert_textbox(fitz.Rect(40, 40, 800, 550), "ANNEXURE P-1\nSITE PLAN MAP\nDated 12.05.2025", fontsize=12)
        ldoc.save(land_pdf)
        ldoc.close()

        rep = analyze_legal_bundle([
            {"filename": "case.pdf", "path": case_pdf},
            {"filename": "blank.pdf", "path": blank_pdf},
            {"filename": "landscape.pdf", "path": land_pdf},
        ], use_ai=False)
        fm = rep["filing_meta"]
        assert fm["output_filename"] == "Ramesh Kumar vs Mohan Lal Enterprises.pdf", f"Got {fm}"
        assert fm["petitioner_name"] == "Ramesh Kumar"
        assert fm["respondent_name"] == "Mohan Lal Enterprises"

        comp = rep["compliance"]
        assert len(comp["blank_pages"]) == 1, f"Expected 1 blank page: {comp}"
        assert len(comp["rotated_suspect_pages"]) == 1, f"Expected 1 landscape suspect: {comp}"
        assert comp["has_verification_cue"] is True

        # 3. Single-party doc -> "Sunil Verma Affidavit.pdf"
        aff_pdf = _make_text_pdf(os.path.join(tmp, "aff.pdf"), [
            "AFFIDAVIT\nI, Sunil Verma, S/o Shri Raj Verma, aged 35 years, residing at Delhi, do hereby solemnly affirm on oath.",
        ])
        rep_sp = analyze_legal_bundle([{"filename": "aff.pdf", "path": aff_pdf}], use_ai=False)
        assert rep_sp["filing_meta"]["output_filename"] == "Sunil Verma Affidavit.pdf", f"Got {rep_sp['filing_meta']}"

        # 4. Fallback filename when no party/doc pattern & AI off
        misc_pdf = _make_text_pdf(os.path.join(tmp, "misc.pdf"), [
            "Some random notes with no dispute title or instrument type anywhere inside.",
        ])
        rep_fb = analyze_legal_bundle([{"filename": "misc.pdf", "path": misc_pdf}], use_ai=False)
        assert rep_fb["filing_meta"]["output_filename"] == "sorted_court_filing.pdf"

        # 5. Build with blank removal, auto-rotate, bulk annexure stamp (R-1), case header & OCR graceful check
        out_path = os.path.join(tmp, "out_features.pdf")
        blank_uid = comp["blank_pages"][0]["page_uid"]
        rot_uid = comp["rotated_suspect_pages"][0]["page_uid"]
        meta = build_sorted_filing_pdf(
            rep["_groups"],
            out_path,
            court_name=rep["court_name"],
            case_title=rep["case_title"],
            remove_page_uids=[blank_uid],
            rotate_pages={rot_uid: 90},
            stamp_annexures=True,
            annexure_prefix="R",
            case_header="WP (C) 456/2026",
            enable_ocr=True,
            mode=rep["mode"],
        )
        # Blank removed -> 1 Index + 1 case + 1 landscape = 3 pages
        assert meta["total_pages"] == 3, f"Expected 3 pages after blank removal, got {meta['total_pages']}"
        assert meta["stamped_annexures_count"] == 1
        d_out = fitz.open(out_path)
        try:
            body_text_all = "\n".join(d_out[i].get_text("text") for i in range(1, len(d_out)))
            assert "WP (C) 456/2026" in body_text_all
            assert "ANNEXURE R-1" in body_text_all
        finally:
            d_out.close()

        # 6. Compression helper on a heavy noisy raster PDF
        heavy_pdf = os.path.join(tmp, "heavy.pdf")
        rng_img = Image.effect_noise((1800, 2400), 40).convert("RGB")
        hdoc = fitz.open()
        hp = hdoc.new_page(width=595.28, height=841.89)
        hbuf = io.BytesIO()
        rng_img.save(hbuf, format="PNG")
        hp.insert_image(fitz.Rect(0, 0, 595.28, 841.89), stream=hbuf.getvalue())
        hdoc.save(heavy_pdf)
        hdoc.close()
        orig_sz = os.path.getsize(heavy_pdf)
        did_comp, final_mb, note = compress_pdf_to_target(heavy_pdf, target_mb=0.35)
        new_sz = os.path.getsize(heavy_pdf)
        assert did_comp and new_sz < orig_sz, f"Expected compression: {orig_sz} -> {new_sz} ({note})"

        # 7. FastAPI TestClient exposes X-Output-Filename + Content-Disposition with smart name
        tc = TestClient(app)
        with open(case_pdf, "rb") as f:
            ra = tc.post(
                "/api/legal-sort/analyze",
                data={"use_ai": "false"},
                files=[("files", ("case.pdf", f.read(), "application/pdf"))],
                headers={"Origin": "https://emunshi-in.web.app"},
            )
        assert ra.status_code == 200
        adata = ra.json()
        assert adata["filing_meta"]["output_filename"] == "Ramesh Kumar vs Mohan Lal Enterprises.pdf"
        rb = tc.post(
            "/api/legal-sort/build",
            json={
                "job_id": adata["job_id"],
                "enable_ocr": True,
                "case_header": "WP (C) 456/2026",
            },
            headers={"Origin": "https://emunshi-in.web.app"},
        )
        assert rb.status_code == 200
        assert rb.headers.get("x-output-filename") == "Ramesh Kumar vs Mohan Lal Enterprises.pdf"
        assert "Ramesh Kumar vs Mohan Lal Enterprises.pdf" in (rb.headers.get("content-disposition") or "")
        assert "X-Output-Filename" in (rb.headers.get("access-control-expose-headers") or "")
        assert rb.headers.get("x-zero-retention-deleted") == "true"
        assert "Content-Length" in (rb.headers.get("access-control-expose-headers") or "")
        assert int(rb.headers.get("content-length") or 0) == len(rb.content)

    print("SIX_EFILING_FEATURES_OK")


def test_advocate_pleading_vs_annexure_and_manifest_sync() -> None:
    """Assert core pleadings are NEVER stamped, all evidence types are annexures, and Index/TOC/Stamp match 1:1."""
    from backend.legal_sorter import CORE_PLEADING_ROLES, classify_text_role

    core_samples = [
        ("INDEX\nS.No. | Particulars | Annexure | Page No.", "index.pdf", "INDEX"),
        ("URGENCY APPLICATION\nApplication for urgent hearing.", "urgent.pdf", "URGENCY_APPLICATION"),
        ("MEMO OF PARTIES\nA v. B", "memo.pdf", "MEMO_OF_PARTIES"),
        ("E-COURT FEE RECEIPT\nSHCIL Stamp Duty paid Rs. 500", "court_fee.pdf", "COURT_FEE_STAMP"),
        ("SYNOPSIS AND LIST OF DATES\nDates and events", "synopsis.pdf", "LIST_OF_DATES_SYNOPSIS"),
        ("WRIT PETITION\nPetitioner states Aadhaar & Legal Notice are enclosed herewith as Annexure P-1.", "petition.pdf", "MAIN_PLEADING"),
        ("SUPPORTING AFFIDAVIT\nI solemnly affirm on oath.", "affidavit.pdf", "VERIFICATION_OR_AFFIDAVIT"),
        ("VERIFICATION\nVerified at New Delhi on this day.", "verification.pdf", "VERIFICATION_OR_AFFIDAVIT"),
        ("VAKALATNAMA\nI hereby appoint Counsel.", "vakalatnama.pdf", "AUTHORIZATION"),
        ("PROCESS FEE FORM\nTalbana paid for summons.", "process_fee.pdf", "PROCESS_FEE"),
    ]
    for txt, fn, expected in core_samples:
        role, _ = classify_text_role(txt, fn)
        assert role == expected and role in CORE_PLEADING_ROLES, f"Core sample '{fn}' got {role}, expected {expected}"

    evidence_samples = [
        ("UNIQUE IDENTIFICATION AUTHORITY OF INDIA\nAadhaar Card No. XXXX", "id1.pdf"),
        ("INCOME TAX DEPARTMENT\nPAN Card", "pan_card.pdf"),
        ("ELECTION COMMISSION OF INDIA\nVoter ID / EPIC Card", "epic.pdf"),
        ("PASSPORT\nRepublic of India", "passport.pdf"),
        ("BSES Electricity Bill for Month of Nov 2026", "elec_bill.pdf"),
        ("Bank Statement for Account ending 4421", "bank_stmt.pdf"),
        ("RENT AGREEMENT\nExecuted between Landlord and Tenant", "rent.pdf"),
        ("LEGAL NOTICE\nDated 12.10.2026 demanding dues", "notice.pdf"),
        ("INDIA POST SPEED POST RECEIPT\nConsignment No. ED999999999IN", "postal.pdf"),
        ("DISCHARGE SUMMARY\nApollo Hospital Medical Report & Bill", "med.pdf"),
        ("FIRST INFORMATION REPORT\nFIR No. 112/2026 PS Saket", "fir.pdf"),
        ("DD Entry No. 45 dated 01.09.2026", "dd.pdf"),
        ("CHARGE SHEET / Final Report u/s 193 BNSS", "cs.pdf"),
        ("Certified Copy of Lower Court Order dated 15.08.2026", "order.pdf"),
        ("Salary Slip for September 2026", "salary.pdf"),
        ("WhatsApp Chat screenshot between parties", "chat.pdf"),
        ("Certificate under Section 63 BSA / 65B IEA", "cert.pdf"),
        ("Document enclosed herewith regarding site visit", "misc_enc.pdf"),
    ]
    for txt, fn in evidence_samples:
        role, _ = classify_text_role(txt, fn)
        assert role == "ANNEXURE", f"Evidence sample '{fn}' got {role}, expected ANNEXURE"

    # End-to-end 1:1 manifest test (Core Pleadings unstamped, Annexures stamped P-1..P-3)
    with tempfile.TemporaryDirectory() as tmp:
        entries = [
            {"filename": "urgency.pdf", "path": _make_text_pdf(os.path.join(tmp, "urgency.pdf"), ["URGENCY APPLICATION\nRequest for urgent listing."])},
            {"filename": "memo.pdf", "path": _make_text_pdf(os.path.join(tmp, "memo.pdf"), ["MEMO OF PARTIES\nAsha Devi v. Rajendra Singh"])},
            {"filename": "petition.pdf", "path": _make_text_pdf(os.path.join(tmp, "petition.pdf"), ["WRIT PETITION\nAsha Devi v. Rajendra Singh\nCopy of Aadhaar enclosed herewith as Annexure P-1."])},
            {"filename": "affidavit.pdf", "path": _make_text_pdf(os.path.join(tmp, "affidavit.pdf"), ["SUPPORTING AFFIDAVIT\nI solemnly affirm."])},
            {"filename": "vakalatnama.pdf", "path": _make_text_pdf(os.path.join(tmp, "vakalatnama.pdf"), ["VAKALATNAMA\nCounsel appointed."])},
            {"filename": "process_fee.pdf", "path": _make_text_pdf(os.path.join(tmp, "process_fee.pdf"), ["PROCESS FEE FORM\nTalbana attached."])},
            {"filename": "notice.pdf", "path": _make_text_pdf(os.path.join(tmp, "notice.pdf"), ["LEGAL NOTICE\nDated 12.10.2026\nDemand notice."])},
            {"filename": "aadhaar.pdf", "path": _make_text_pdf(os.path.join(tmp, "aadhaar.pdf"), ["AADHAAR CARD\nDated 01.01.2020\nID Proof copy."])},
            {"filename": "bank.pdf", "path": _make_text_pdf(os.path.join(tmp, "bank.pdf"), ["BANK STATEMENT\nDated 05.11.2026\nStatement copy."])},
        ]
        rep = analyze_legal_bundle(entries, use_ai=False, annexure_style="P")
        out_pdf = os.path.join(tmp, "manifest_sync.pdf")
        meta = build_sorted_filing_pdf(
            rep["_groups"], out_pdf,
            court_name=rep["court_name"], case_title=rep["case_title"],
            stamp_annexures=True, annexure_prefix="P", mode=rep["mode"],
        )
        manifest = meta["manifest_items"]
        assert meta["stamped_annexures_count"] == 3
        doc = fitz.open(out_pdf)
        try:
            idx_text = " ".join(doc[0].get_text("text").split())
            toc = doc.get_toc()
            toc_map = {t[2]: t[1] for t in toc[1:]}
            for mi in manifest:
                # Bookmark label matches manifest exact_label verbatim
                assert toc_map[mi["start_page"]] == mi["exact_label"], f"TOC mismatch: {toc_map[mi['start_page']]} != {mi['exact_label']}"
                # Index row contains canonical title & annexure code
                assert mi["title"][:28] in idx_text, f"Missing title in Index: {mi['title']}"
                if mi["is_core_pleading"]:
                    pg_txt = doc[mi["start_page"] - 1].get_text("text")
                    assert "ANNEXURE P-" not in pg_txt and "ANNEXURE R-" not in pg_txt, f"Core pleading stamped! {mi}"
                elif mi["is_annexure"]:
                    assert mi["annexure_code"] in idx_text
                    assert mi["annexure_code"] in doc[mi["stamp_page_idx0"]].get_text("text")
        finally:
            doc.close()

    print("ADVOCATE_CLASSIFICATION_AND_MANIFEST_SYNC_OK")


def test_distinct_annexure_splitting_and_auth_reorder() -> None:
    """
    Regression test for real 22-page filing bugs:
      1. Official ATR Letter and Handwritten JE/EE endorsement slips sharing a Complaint ID
         MUST become separate Annexures with their own stamps, Index rows & Bookmarks.
      2. Letter of Authorization uploaded at the very end moves to S.No. 2 & is never marked Missing.
      3. Wrapped Index text line like '(NE)-II ATR Letter (dated 14/10/2026)' folds into parent row.
    """
    from backend.legal_sorter import parse_index_rows

    parsed = parse_index_rows(
        "INDEX\n"
        "1. Formal Complaint\n"
        "2. Letter of Authorization signed by Applicant | Annexure A\n"
        "3. CM Jan Sunwai Grievance No. 40094260013199 Tracker & ZRO\n"
        "(NE)-II ATR Letter (dated 14/10/2026) | Annexure D\n"
    )
    assert len(parsed) == 3, f"Wrapped line created phantom blank-S.No. row: {parsed}"
    assert "(NE)-II ATR Letter" in parsed[2]["particulars"] and parsed[2]["s_no"] == "3"

    with tempfile.TemporaryDirectory() as tmp:
        # Build shuffled single merged PDF: Tracker1, ATR Letter, Tracker2, Slip1 (scan), Slip2 (scan),
        # Complaint, Index, Letter of Authorization at the VERY END!
        slip1_pdf = _make_text_pdf(os.path.join(tmp, "slip1.pdf"), [
            "Endorsement Slip\nComplaint No- 40094260013388\nJE field inspection 15/10/2026",
        ])
        slip2_pdf = _make_text_pdf(os.path.join(tmp, "slip2.pdf"), [
            "Endorsement Slip\nComplaint No- 40094260013388\nEE remarks 16/10/2026",
        ])
        d_s1, d_s2 = fitz.open(slip1_pdf), fitz.open(slip2_pdf)

        bundle = fitz.open()
        for txt in [
            "Complaint Code : 40094260013199\nStatus: Forwarded\nhttps://example.gov.in/ComplaintTracker\n1/2",
            "it is sent to the higher authority for review.\nhttps://example.gov.in/ComplaintTracker\n2/2",
            "GOVT OF NCT OF DELHI\nOFFICE OF THE EXECUTIVE ENGINEER\nNO. DEPT/ATR/2026/101\nDt.-14-10-2026\nAction Taken Report for Grievance 40094260013199",
            "Complaint Code : 40094260013388\nStatus: Under inspection\n1/2",
            "it is forwarded to field JE.\n2/2",
        ]:
            pg = bundle.new_page(width=595.28, height=841.89)
            pg.insert_textbox(fitz.Rect(50, 60, 545, 780), txt, fontsize=11, fontname="tiro")
        bundle.insert_pdf(d_s1)
        bundle.insert_pdf(d_s2)
        d_s1.close()
        d_s2.close()
        for txt in [
            "BEFORE THE HON'BLE PUBLIC GRIEVANCES COMMISSION\nFORMAL COMPLAINT\nPrayer: Direct water connection.",
            "INDEX\nS.No. | Particulars | Annexure | Page No.\n"
            "1. Formal Complaint\n"
            "2. Letter of Authorization signed by Applicant | Annexure A\n"
            "3. Grievance No. 40094260013199 Tracker & Official ATR Letter | Annexure D\n"
            "4. Grievance No. 40094260013388 Tracker & Handwritten Slips | Annexure E\n",
            "LETTER OF AUTHORIZATION\nI, Applicant Name, hereby authorize my son to appear before the Commission.",
        ]:
            pg = bundle.new_page(width=595.28, height=841.89)
            pg.insert_textbox(fitz.Rect(50, 60, 545, 780), txt, fontsize=11, fontname="tiro")
        bundle_path = os.path.join(tmp, "bundle.pdf")
        bundle.save(bundle_path)
        bundle.close()

        rep = analyze_legal_bundle([{"filename": "bundle.pdf", "path": bundle_path}], use_ai=False, annexure_style="P")
        assert len(rep["missing_items"]) == 0, f"Letter of Authorization was wrongly marked Missing: {rep['missing_items']}"
        assert rep["items"][0]["role"] == "INDEX"
        assert rep["items"][1]["role"] == "MAIN_PLEADING"
        assert rep["items"][2]["role"] == "AUTHORIZATION", f"Authorization did not move to S.No. 2: {rep['items']}"

        out_pdf = os.path.join(tmp, "out_split.pdf")
        meta = build_sorted_filing_pdf(
            rep["_groups"], out_pdf,
            court_name=rep["court_name"], case_title=rep["case_title"],
            missing_items=rep["missing_items"], skip_duplicates=True,
            enable_pagination=True, replace_index=True,
            stamp_annexures=True, annexure_prefix="P", mode=rep["mode"],
        )
        # Expect: Index + Formal Complaint + Authorization + Tracker1 + ATR Letter + Tracker2 + Slip1 + Slip2 = 8 rows total (5 Annexures!)
        annex_items = [m for m in meta["manifest_items"] if m["is_annexure"]]
        assert len(annex_items) == 5, f"Expected 5 separate Annexures (T1, ATR, T2, Slip1, Slip2), got {annex_items}"
        assert [a["annexure_code"] for a in annex_items] == [
            "ANNEXURE P-1", "ANNEXURE P-2", "ANNEXURE P-3", "ANNEXURE P-4", "ANNEXURE P-5",
        ]
        # Also verify Keep Index Labels mode ('A') emits UNIQUE sub-labels (D-1, D-2, E-1, E-2, E-3) — ZERO duplicates!
        out_alpha = os.path.join(tmp, "out_alpha.pdf")
        meta_a = build_sorted_filing_pdf(
            rep["_groups"], out_alpha,
            court_name=rep["court_name"], case_title=rep["case_title"],
            missing_items=rep["missing_items"], skip_duplicates=True,
            enable_pagination=True, replace_index=True,
            stamp_annexures=True, annexure_prefix="A", mode=rep["mode"],
        )
        codes_a = [m["annexure_code"] for m in meta_a["manifest_items"] if m["is_annexure"]]
        assert len(codes_a) == len(set(codes_a)) == 5, f"Duplicate Annexure labels in Keep Index mode: {codes_a}"
        assert codes_a == ["ANNEXURE D-1", "ANNEXURE D-2", "ANNEXURE E-1", "ANNEXURE E-2", "ANNEXURE E-3"], f"Got {codes_a}"

        doc = fitz.open(out_pdf)
        try:
            toc = doc.get_toc()
            assert toc[2][1].startswith("2. ") and "Authorization" in toc[2][1] and toc[2][2] == 3
            for a in annex_items:
                top_right = doc[a["stamp_page_idx0"]].get_text(
                    "text", clip=fitz.Rect(doc[a["stamp_page_idx0"]].rect.width - 180, 0, doc[a["stamp_page_idx0"]].rect.width, 45)
                )
                assert a["annexure_code"] in top_right, f"Missing stamp {a['annexure_code']} on page {a['stamp_page_idx0'] + 1}"
            # Authorization page (phys p.3) must NOT be stamped
            auth_tr = doc[2].get_text("text", clip=fitz.Rect(doc[2].rect.width - 180, 0, doc[2].rect.width, 45))
            assert "ANNEXURE" not in auth_tr.upper()
            # Every body page (phys p.2..end) MUST have Page X of M
            body_m = len(doc) - 1
            for bp in range(1, len(doc)):
                assert f"Page {bp} of {body_m}" in doc[bp].get_text("text"), f"Missing Page {bp} of {body_m} on phys p.{bp+1}"
        finally:
            doc.close()

    print("DISTINCT_ANNEXURE_SPLITTING_AND_AUTH_REORDER_OK")


def test_audit_strict_id_rotated_scan_and_rti_order() -> None:
    """
    Mandatory audit assertions:
      1. 40094260013388 slips sit directly after Grievance 40094260013388, NEVER under ARN 207801778889.
      2. Zero duplicate ANNEXURE labels across Index rows & on-page stamps.
      3. 90-degree rotated image-only scanned slip STILL receives Page X of M & ANNEXURE stamp visually.
      4. RTI Request Form 1/2 & 2/2 stay strictly consecutive ahead of Action History & Status Report.
      5. Rendered Index table has clean 1:1 rows with zero orphan blank S.No. rows.
    """
    with tempfile.TemporaryDirectory() as tmp:
        idx_pdf = _make_text_pdf(os.path.join(tmp, "idx.pdf"), [
            "INDEX\nS.No. | Particulars | Annexure | Page No.\n"
            "1. Formal Complaint\n"
            "2. RMS Rejection Receipt (ARN: 207801778889) | Annexure B\n"
            "3. CM Jan Sunwai Grievance No. 40094260013388 Tracker & Slips | Annexure E\n"
            "4. Online RTI Request (DLJBD/R/2026/62396) | Annexure F\n",
        ])
        comp_pdf = _make_text_pdf(os.path.join(tmp, "comp.pdf"), [
            "BEFORE THE HON'BLE COMMISSION\nFORMAL COMPLAINT\nPrayer: Direct action.",
        ])
        arn_pdf = _make_text_pdf(os.path.join(tmp, "arn.pdf"), [
            "Details Of Application Status:\nARN: 207801778889\nRejected.",
        ])
        # Unrelated zero-ID scan placed RIGHT AFTER ARN 207801778889 MUST NOT attach to Annexure B!
        rot_scan_path = os.path.join(tmp, "rot90_scan.pdf")
        rimg = Image.new("RGB", (600, 840), (242, 242, 242))
        rd = ImageDraw.Draw(rimg)
        rd.rectangle([50, 90, 520, 140], fill=(30, 30, 30))
        rd.rectangle([50, 200, 480, 240], fill=(30, 30, 30))
        rdoc = fitz.open()
        rpg = rdoc.new_page(width=595.28, height=841.89)
        rbuf = io.BytesIO()
        rimg.save(rbuf, format="JPEG", quality=85)
        rpg.insert_image(fitz.Rect(10, 10, 585, 830), stream=rbuf.getvalue())
        rpg.set_rotation(90)
        rdoc.save(rot_scan_path)
        rdoc.close()

        # Slip with explicit 40094260013388 placed right after ARN to prove strict ID-based placement!
        slip_a = _make_text_pdf(os.path.join(tmp, "slip_a.pdf"), [
            "Handwritten Endorsement\nComplaint No- 40094260013388\nNote 1",
        ])
        slip_b = _make_text_pdf(os.path.join(tmp, "slip_b.pdf"), [
            "Handwritten Endorsement\nComplaint No- 40094260013388\nNote 2",
        ])
        grv_pdf = _make_text_pdf(os.path.join(tmp, "grv.pdf"), [
            "Complaint Code : 40094260013388\nStatus: Active\n1/2",
        ])
        # Out-of-order RTI pages: Action History & Status FIRST, then Form 1/2, then Form 2/2!
        rti_hist = _make_text_pdf(os.path.join(tmp, "rti_hist.pdf"), [
            "Action History of RTI Request No. DLJBD/R/2026/62396\nForwarded to PIO",
        ])
        rti_stat = _make_text_pdf(os.path.join(tmp, "rti_stat.pdf"), [
            "RTI Online\nOnline RTI Application Status Form\nRegistration Number\nDLJBD/R/2026/62396",
        ])
        rti_form = _make_text_pdf(os.path.join(tmp, "rti_form.pdf"), [
            "Online RTI Request Form Details\nRegistration Number\nDLJBD/R/2026/62396\n1/2",
            "5. Please provide official rules and guidelines.\nOnline RTI Information System\n2/2",
        ])

        rep = analyze_legal_bundle([
            {"filename": "idx.pdf", "path": idx_pdf},
            {"filename": "comp.pdf", "path": comp_pdf},
            {"filename": "arn.pdf", "path": arn_pdf},
            {"filename": "rot90_scan.pdf", "path": rot_scan_path},
            {"filename": "slip_a.pdf", "path": slip_a},
            {"filename": "slip_b.pdf", "path": slip_b},
            {"filename": "grv.pdf", "path": grv_pdf},
            {"filename": "rti_hist.pdf", "path": rti_hist},
            {"filename": "rti_stat.pdf", "path": rti_stat},
            {"filename": "rti_form.pdf", "path": rti_form},
        ], use_ai=False)

        out_pdf = os.path.join(tmp, "audit_out.pdf")
        meta = build_sorted_filing_pdf(
            rep["_groups"], out_pdf,
            court_name=rep["court_name"], case_title=rep["case_title"],
            missing_items=rep["missing_items"], skip_duplicates=True,
            enable_pagination=True, replace_index=True,
            stamp_annexures=True, annexure_prefix="A", mode=rep["mode"],
        )

        # 1. Both 40094260013388 slips sit directly after Grievance 40094260013388, NEVER under ARN 207801778889!
        manifest = meta["manifest_items"]
        annex_codes = [m["annexure_code"] for m in manifest if m["is_annexure"]]
        assert len(annex_codes) == len(set(annex_codes)), f"Duplicate ANNEXURE codes found: {annex_codes}"
        assert any(m["annexure_code"] == "ANNEXURE B" for m in manifest)
        # Zero-ID rot90_scan.pdf must NOT be attached under ANNEXURE B!
        arn_items = [m for m in manifest if "207801778889" in m["title"] or m["annexure_code"].startswith("ANNEXURE B")]
        assert len(arn_items) == 1, f"Zero-ID scan was wrongly attached under ARN 207801778889: {arn_items}"
        e_items = [m for m in manifest if m["annexure_code"].startswith("ANNEXURE E")]
        assert [m["annexure_code"] for m in e_items] == ["ANNEXURE E-1", "ANNEXURE E-2", "ANNEXURE E-3"], f"Got {e_items}"
        assert e_items[0]["s_no"] == "3a" and "Portal Tracker" in e_items[0]["title"]
        assert "Both Handwritten" not in e_items[0]["title"]

        # 2. Check rotated 90-degree scan (extra at end) got Page X of M visually in its rotated rect!
        doc = fitz.open(out_pdf)
        try:
            body_m = len(doc) - 1
            for bp in range(1, len(doc)):
                assert f"Page {bp} of {body_m}" in doc[bp].get_text("text"), f"Missing Page {bp} of {body_m} on phys p.{bp+1} (rot={doc[bp].rotation})"

            # 3. RTI Request Form 1/2 and 2/2 MUST be strictly consecutive ahead of Action History & Status Report!
            rti_entry = [m for m in manifest if "62396" in m["title"]][0]
            rti_pages = [doc[p - 1].get_text("text") for p in range(rti_entry["start_page"], rti_entry["end_page"] + 1)]
            assert len(rti_pages) == 4
            assert "Online RTI Request Form Details" in rti_pages[0]
            assert "5. Please provide official rules" in rti_pages[1]
            assert "Action History of RTI Request" in rti_pages[2]
            assert "Application Status Form" in rti_pages[3]

            # 4. Index table has clean 1:1 rows with zero orphan blank S.No. rows
            idx_tables = doc[0].find_tables()
            assert idx_tables.tables, "No table rendered on Index page"
            tbl_rows = idx_tables.tables[0].extract()
            for r in tbl_rows[1:]:
                assert (r[0] or "").strip(), f"Orphan row with blank S.No. found in Index table: {r}"
            assert len(tbl_rows) - 1 == len(manifest)
        finally:
            doc.close()

    print("AUDIT_STRICT_ID_ROTATED_SCAN_AND_RTI_ORDER_OK")


def _assert_generic_invariants(doc: fitz.Document, manifest: list[dict], expected_annex_count: int | None = None) -> None:
    """Assert universal filing invariants across ANY synthetic Indian court/tribunal fixture."""
    annex_codes = [m["annexure_code"] for m in manifest if m.get("is_annexure")]
    assert len(annex_codes) == len(set(annex_codes)), f"Duplicate ANNEXURE labels: {annex_codes}"
    if expected_annex_count is not None:
        assert len(annex_codes) == expected_annex_count, f"Expected {expected_annex_count} annexures, got {annex_codes}"
    # Every body page (phys p.2..end) must display Page X of M
    body_m = len(doc) - 1
    assert "Page 1 of" not in doc[0].get_text("text"), "INDEX page must stay unnumbered!"
    for bp in range(1, len(doc)):
        pg_txt = doc[bp].get_text("text")
        assert f"Page {bp} of {body_m}" in pg_txt, f"Missing Page {bp} of {body_m} on phys p.{bp + 1} (rot={doc[bp].rotation})"
    # Every annexure has an on-page stamp AND matching TOC bookmark
    toc_map = {t[2]: t[1] for t in doc.get_toc()[1:]}
    for mi in manifest:
        if mi.get("is_missing"):
            continue
        assert toc_map.get(mi["start_page"]) == mi["exact_label"], (
            f"TOC mismatch on p.{mi['start_page']}: {toc_map.get(mi['start_page'])} != {mi['exact_label']}"
        )
        if mi.get("is_annexure"):
            stamp_p = mi["stamp_page_idx0"]
            assert stamp_p is not None and mi["annexure_code"] in doc[stamp_p].get_text("text"), (
                f"Orphan/unstamped annexure {mi['annexure_code']} on phys p.{(stamp_p or 0) + 1}"
            )
        elif mi.get("is_core_pleading"):
            pg_tr = doc[mi["start_page"] - 1].get_text("text")
            assert "ANNEXURE P-" not in pg_tr and "ANNEXURE R-" not in pg_tr, (
                f"Core pleading erroneously stamped: {mi}"
            )


def test_extract_reference_ids_unit() -> None:
    """Direct unit checks on universal OCR-tolerant extract_reference_ids()."""
    ids_post = extract_reference_ids("Consignment No. ED 456\n789 012 IN booked at GPO")
    assert "ED456789012IN" in ids_post, f"Missing normalized postal tracking code: {ids_post}"
    assert "ED456" not in ids_post, f"Truncated half-token leaked: {ids_post}"

    ids_cnr = extract_reference_ids("Case Status\nCNR: DLCT010098762026\nNext Date: 01.02.2027")
    assert "DLCT010098762026" in ids_cnr, f"Missing CNR: {ids_cnr}"

    ids_cin = extract_reference_ids("Company Master Data\nCIN: U72200DL2020PTC123456")
    assert "U72200DL2020PTC123456" in ids_cin, f"Missing CIN: {ids_cin}"

    ids_slash = extract_reference_ids("Invoice Ref: INV / 2026 / 045\nTax payable")
    assert "INV/2026/045" in ids_slash, f"Missing OCR-spaced slash code: {ids_slash}"

    ids_nl = extract_reference_ids("Reference\nNumber\n\n987654\n321098\nVerified")
    assert "987654321098" in ids_nl, f"Missing newline-broken 12-digit ID: {ids_nl}"
    assert "987654" not in ids_nl, f"Truncated half of 12-digit ID leaked: {ids_nl}"

    # Bare 10-digit Indian mobile numbers must NOT be treated as document reference IDs
    ids_phone = extract_reference_ids("Contact Mobile: 98765 43210\nCall between 10am-5pm")
    assert "9876543210" not in ids_phone, f"Indian phone number mistakenly extracted as ID: {ids_phone}"

    print("EXTRACT_REFERENCE_IDS_UNIT_OK")


def test_fixture_civil_commercial_suit() -> None:
    """Fixture 1 (Civil / Commercial Court): Plaint + Vakalatnama + Affidavit + Invoice + Legal Notice + OCR-split Speed Post."""
    with tempfile.TemporaryDirectory() as tmp:
        idx_pdf = _make_text_pdf(os.path.join(tmp, "idx.pdf"), [
            "INDEX\nS.No. | Particulars | Annexure | Page No.\n"
            "1. Commercial Plaint\n"
            "2. Supporting Affidavit\n"
            "3. Vakalatnama\n"
            "4. Tax Invoice No. INV/2026/045 | Annexure P-1\n"
            "5. Legal Notice dated 05.09.2026 | Annexure P-2\n"
            "6. Speed Post Receipt (ED456789012IN) | Annexure P-3\n",
        ])
        post_pdf = _make_text_pdf(os.path.join(tmp, "post.pdf"), [
            "INDIA POST SPEED POST RECEIPT\nConsignment No.\nED 456\n789 012 IN\nDated: 06.09.2026\nProof of dispatch.",
        ])
        inv_pdf = _make_text_pdf(os.path.join(tmp, "inv.pdf"), [
            "TAX INVOICE\nInvoice No. INV / 2026 / 045\nDated: 12.08.2026\nAmount: Rs. 4,50,000/-",
        ])
        notice_pdf = _make_text_pdf(os.path.join(tmp, "notice.pdf"), [
            "LEGAL NOTICE\nDated: 05.09.2026\nCalling upon Defendant to clear outstanding invoice dues.",
        ])
        vak_pdf = _make_text_pdf(os.path.join(tmp, "vak.pdf"), [
            "VAKALATNAMA\nIn the Court of District Judge (Commercial), Patiala House\nAdvocate appointed.",
        ])
        aff_pdf = _make_text_pdf(os.path.join(tmp, "aff.pdf"), [
            "SUPPORTING AFFIDAVIT\nStatement of Truth solemnly affirmed by Authorized Representative.",
        ])
        plaint_pdf = _make_text_pdf(os.path.join(tmp, "plaint.pdf"), [
            "IN THE COURT OF DISTRICT JUDGE (COMMERCIAL), PATIALA HOUSE\n"
            "Apex Traders Pvt. Ltd. v. Metro Builders LLP\n"
            "COMMERCIAL PLAINT\nSuit for recovery of Rs. 4,50,000/- with interest.",
        ])

        rep = analyze_legal_bundle([
            {"filename": "post.pdf", "path": post_pdf},
            {"filename": "inv.pdf", "path": inv_pdf},
            {"filename": "vak.pdf", "path": vak_pdf},
            {"filename": "notice.pdf", "path": notice_pdf},
            {"filename": "idx.pdf", "path": idx_pdf},
            {"filename": "aff.pdf", "path": aff_pdf},
            {"filename": "plaint.pdf", "path": plaint_pdf},
        ], use_ai=False, annexure_style="P")
        assert rep["mode"] == "index_first"
        assert len(rep["missing_items"]) == 0, f"Unexpected missing items (OCR-split tracking failed?): {rep['missing_items']}"

        out_pdf = os.path.join(tmp, "civil_comm_out.pdf")
        meta = build_sorted_filing_pdf(
            rep["_groups"], out_pdf,
            court_name=rep["court_name"], case_title=rep["case_title"],
            missing_items=rep["missing_items"], skip_duplicates=True,
            enable_pagination=True, replace_index=True,
            stamp_annexures=True, annexure_prefix="P", mode=rep["mode"],
        )
        assert [m["annexure_code"] for m in meta["manifest_items"] if m["is_annexure"]] == [
            "ANNEXURE P-1", "ANNEXURE P-2", "ANNEXURE P-3",
        ]
        doc = fitz.open(out_pdf)
        try:
            _assert_generic_invariants(doc, meta["manifest_items"], expected_annex_count=3)
            # Confirm OCR-split Speed Post receipt matched row 6 (final body page)
            assert "ED 456" in doc[-1].get_text("text")
        finally:
            doc.close()
    print("FIXTURE_CIVIL_COMMERCIAL_SUIT_OK")


def test_fixture_criminal_bail_application() -> None:
    """Fixture 2 (Criminal Bail): Bail App + Memo of Parties + FIR + Medical Report + Custody Certificate (Mode B)."""
    with tempfile.TemporaryDirectory() as tmp:
        custody_pdf = _make_text_pdf(os.path.join(tmp, "custody.pdf"), [
            "CUSTODY CERTIFICATE\nDated: 20.11.2026\nIssued by Superintendent Central Jail regarding undertrial in FIR No. PS/FIR/2026/088.",
        ])
        med_pdf = _make_text_pdf(os.path.join(tmp, "med.pdf"), [
            "MEDICAL REPORT\nDated: 12.10.2026\nMLC Examination report of injured person.",
        ])
        fir_pdf = _make_text_pdf(os.path.join(tmp, "fir.pdf"), [
            "FIRST INFORMATION REPORT\nFIR No. PS/FIR/2026/088\nDated: 02.10.2026\nRegistered u/s 318 BNS.",
        ])
        memo_pdf = _make_text_pdf(os.path.join(tmp, "memo.pdf"), [
            "MEMO OF PARTIES\nVikram Singh v. State of NCT of Delhi",
        ])
        bail_pdf = _make_text_pdf(os.path.join(tmp, "bail.pdf"), [
            "BEFORE THE HON'BLE HIGH COURT OF DELHI\n"
            "Vikram Singh v. State of NCT of Delhi\n"
            "BAIL APPLICATION\nRegular Bail Application under Section 483 BNSS.",
        ])

        rep = analyze_legal_bundle([
            {"filename": "custody.pdf", "path": custody_pdf},
            {"filename": "med.pdf", "path": med_pdf},
            {"filename": "fir.pdf", "path": fir_pdf},
            {"filename": "memo.pdf", "path": memo_pdf},
            {"filename": "bail.pdf", "path": bail_pdf},
        ], use_ai=False, annexure_style="P")
        assert rep["mode"] == "hierarchy_auto_index"
        roles = [it["role"] for it in rep["items"]]
        assert roles == ["MEMO_OF_PARTIES", "MAIN_PLEADING", "ANNEXURE", "ANNEXURE", "ANNEXURE"], f"Got roles: {roles}"

        out_pdf = os.path.join(tmp, "bail_out.pdf")
        meta = build_sorted_filing_pdf(
            rep["_groups"], out_pdf,
            court_name=rep["court_name"], case_title=rep["case_title"],
            enable_pagination=True, replace_index=True,
            stamp_annexures=True, annexure_prefix="P", mode=rep["mode"],
        )
        doc = fitz.open(out_pdf)
        try:
            _assert_generic_invariants(doc, meta["manifest_items"], expected_annex_count=3)
            # Chronological annexure order: FIR (02.10) -> Medical (12.10) -> Custody (20.11)
            assert "PS/FIR/2026/088" in doc[3].get_text("text")
            assert "MEDICAL REPORT" in doc[4].get_text("text")
            assert "CUSTODY CERTIFICATE" in doc[5].get_text("text")
        finally:
            doc.close()
    print("FIXTURE_CRIMINAL_BAIL_APPLICATION_OK")


def test_fixture_mixed_rotated_scan_standalone_id() -> None:
    """Fixture 3 (Mixed Rotated Scan): 90-deg rotated evidence page with bare newline-split 12-digit ID."""
    with tempfile.TemporaryDirectory() as tmp:
        idx_pdf = _make_text_pdf(os.path.join(tmp, "idx.pdf"), [
            "INDEX\nS.No. | Particulars | Annexure | Page No.\n"
            "1. Writ Petition\n"
            "2. Representation No. 111122223333 | Annexure P-1\n"
            "3. Payment Receipt No. 987654321098 | Annexure P-2\n",
        ])
        wp_pdf = _make_text_pdf(os.path.join(tmp, "wp.pdf"), [
            "BEFORE THE HON'BLE HIGH COURT\nWRIT PETITION\nPetitioner v. Union of India.",
        ])
        rep_a = _make_text_pdf(os.path.join(tmp, "rep_a.pdf"), [
            "REPRESENTATION LETTER\nRef No. 111122223333\nSubmitted on 01.08.2026.",
        ])
        # Build a 90-degree rotated image-only PDF carrying an OCR text layer with bare standalone newline-split 12-digit ID
        # placed right after rep_a to prove Pass 1 ID match + strict negative guard moves it to Annexure P-2!
        rot_id_path = os.path.join(tmp, "rot90_receipt.pdf")
        img = Image.new("RGB", (600, 840), (245, 245, 245))
        draw = ImageDraw.Draw(img)
        draw.rectangle([50, 90, 540, 130], fill=(25, 25, 25))
        draw.rectangle([50, 180, 460, 215], fill=(40, 40, 40))
        rdoc = fitz.open()
        rpg = rdoc.new_page(width=595.28, height=841.89)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85)
        rpg.insert_image(fitz.Rect(10, 10, 585, 830), stream=buf.getvalue())
        rpg.insert_textbox(
            fitz.Rect(40, 40, 400, 300),
            "Reference\nNumber\n\n987654\n321098",
            fontsize=11,
            render_mode=3,  # invisible OCR text layer (image-only visual scan!)
        )
        rpg.set_rotation(90)
        rdoc.save(rot_id_path)
        rdoc.close()

        # Also add an unrelated zero-ID orphan scan to prove it NEVER gets dropped silently
        orphan_scan = _make_scan_pdf(os.path.join(tmp, "orphan_scan.pdf"), "UNLABELED SITE PHOTO")

        rep = analyze_legal_bundle([
            {"filename": "idx.pdf", "path": idx_pdf},
            {"filename": "wp.pdf", "path": wp_pdf},
            {"filename": "rep_a.pdf", "path": rep_a},
            {"filename": "rot90_receipt.pdf", "path": rot_id_path},
            {"filename": "orphan_scan.pdf", "path": orphan_scan},
        ], use_ai=False, annexure_style="P")
        assert len(rep["missing_items"]) == 0, f"Rotated 12-digit receipt failed to match row 3: {rep['missing_items']}"

        out_pdf = os.path.join(tmp, "rotated_mixed_out.pdf")
        meta = build_sorted_filing_pdf(
            rep["_groups"], out_pdf,
            court_name=rep["court_name"], case_title=rep["case_title"],
            missing_items=rep["missing_items"], skip_duplicates=True,
            enable_pagination=True, replace_index=True,
            stamp_annexures=True, annexure_prefix="P", mode=rep["mode"],
        )
        manifest = meta["manifest_items"]
        # Row 2 (P-1), Row 3 (P-2 = rotated scan), E1 (P-3 = orphan scan, needs_review=True) -> 3 unique annexures
        p2_item = [m for m in manifest if m["annexure_code"] == "ANNEXURE P-2"][0]
        assert "987654" in p2_item["title"] or p2_item["start_page"] == 4
        addl_item = [m for m in manifest if m["annexure_code"] == "ANNEXURE P-3"][0]
        assert addl_item["needs_review"] is True and addl_item["s_no"] == "E1"

        doc = fitz.open(out_pdf)
        try:
            _assert_generic_invariants(doc, manifest, expected_annex_count=3)
            # Confirm rot90 page stamps fall visually inside top-right visible bounds [0..rect.width] x [0..45]
            rpg_out = doc[p2_item["stamp_page_idx0"]]
            assert rpg_out.rotation == 90
            vw, vh = rpg_out.rect.width, rpg_out.rect.height
            # Map raw word bboxes through rotation_matrix to visual display coordinates
            found_vis_pn = False
            found_vis_ax = False
            for blk in rpg_out.get_text("dict")["blocks"]:
                for ln in blk.get("lines", []):
                    line_txt = "".join(sp["text"] for sp in ln.get("spans", []))
                    r_vis = fitz.Rect(ln["bbox"]) * rpg_out.rotation_matrix
                    if "Page 3 of 4" in line_txt:
                        assert 0 <= r_vis.x0 < r_vis.x1 <= vw + 2 and 0 <= r_vis.y0 < r_vis.y1 <= 45, (
                            f"Page number visually clipped on rot=90 page: {r_vis} vs {vw}x{vh}"
                        )
                        found_vis_pn = True
                    if "ANNEXURE P-2" in line_txt:
                        assert 0 <= r_vis.x0 < r_vis.x1 <= vw + 2 and 0 <= r_vis.y0 < r_vis.y1 <= 45, (
                            f"Annexure stamp visually clipped on rot=90 page: {r_vis} vs {vw}x{vh}"
                        )
                        found_vis_ax = True
            assert found_vis_pn and found_vis_ax, f"Missing visual stamps on rot=90 page (pn={found_vis_pn}, ax={found_vis_ax})"
        finally:
            doc.close()
    print("FIXTURE_MIXED_ROTATED_SCAN_STANDALONE_ID_OK")


def test_fixture_sec_138_ni_act_and_new_features() -> None:
    """
    Fixture 4 (Sec 138 NI Act) + Part 3 features:
      - Auto-detects sec_138_ni profile & reports missing Bank Return Memo when omitted
      - Full bundle passes checklist with zero missing required items
      - TRUE COPY stamp appears ONLY on Annexure pages, NEVER on Core Pleadings
      - Smart Bates numbering (NI-001, NI-002...) replaces 'Page X of M'
      - Auto-Fill Place & Today's Date on generated Index page
      - GET /api/court-taxonomy/profiles returns canonical profiles
    """
    from datetime import datetime
    with tempfile.TemporaryDirectory() as tmp:
        c138 = _make_text_pdf(os.path.join(tmp, "complaint_138.pdf"), [
            "IN THE COURT OF JMFC, DELHI\nRohan Mehta v. Arjun Enterprises\n"
            "COMPLAINT UNDER SECTION 138 OF NEGOTIABLE INSTRUMENTS ACT\nDishonour of cheque for legally enforceable debt.",
        ])
        cheque = _make_text_pdf(os.path.join(tmp, "cheque.pdf"), [
            "DISHONOURED CHEQUE\nCheque No. 554433\nDated: 01.07.2026\nAmount: Rs. 2,50,000/-",
        ])
        memo = _make_text_pdf(os.path.join(tmp, "return_memo.pdf"), [
            "BANK RETURN MEMO\nDated: 05.07.2026\nReason for return: Funds Insufficient.",
        ])
        notice = _make_text_pdf(os.path.join(tmp, "demand_notice.pdf"), [
            "LEGAL DEMAND NOTICE\nDated: 15.07.2026\nNotice u/s 138 NI Act demanding Rs. 2,50,000/- within 15 days.",
        ])
        postal = _make_text_pdf(os.path.join(tmp, "speed_post.pdf"), [
            "INDIA POST SPEED POST RECEIPT\nConsignment No. ED777888999IN\nDated: 16.07.2026\nProof of dispatch.",
        ])
        aff = _make_text_pdf(os.path.join(tmp, "evidence_affidavit.pdf"), [
            "EVIDENCE AFFIDAVIT\nPre-summoning evidence affidavit of Complainant Rohan Mehta solemnly affirmed on oath.",
        ])
        vak = _make_text_pdf(os.path.join(tmp, "vakalatnama.pdf"), [
            "VAKALATNAMA\nCounsel appointed for Complainant.",
        ])

        # 1. Missing-document checklist check (omit Bank Return Memo)
        rep_miss = analyze_legal_bundle([
            {"filename": "complaint_138.pdf", "path": c138},
            {"filename": "cheque.pdf", "path": cheque},
            {"filename": "demand_notice.pdf", "path": notice},
            {"filename": "speed_post.pdf", "path": postal},
            {"filename": "evidence_affidavit.pdf", "path": aff},
        ], use_ai=False)
        assert rep_miss["detected_case_type"]["id"] == "sec_138_ni", f"Got {rep_miss['detected_case_type']}"
        miss_labels = [m["label"] for m in rep_miss["case_checklist"]["missing_items"]]
        assert any("Return Memo" in lb for lb in miss_labels), f"Expected Bank Return Memo flagged missing: {miss_labels}"

        # 2. Full bundle with TRUE COPY + Bates (NI-) + Place & Date + Hindi OCR graceful fallback
        rep = analyze_legal_bundle([
            {"filename": "speed_post.pdf", "path": postal},
            {"filename": "vakalatnama.pdf", "path": vak},
            {"filename": "return_memo.pdf", "path": memo},
            {"filename": "complaint_138.pdf", "path": c138},
            {"filename": "demand_notice.pdf", "path": notice},
            {"filename": "evidence_affidavit.pdf", "path": aff},
            {"filename": "cheque.pdf", "path": cheque},
        ], use_ai=False, annexure_style="P")
        assert rep["mode"] == "hierarchy_auto_index"
        assert rep["detected_case_type"]["id"] == "sec_138_ni"
        assert len(rep["case_checklist"]["missing_items"]) == 0, f"Unexpected missing checklist items: {rep['case_checklist']}"
        assert [it["role"] for it in rep["items"]] == [
            "MAIN_PLEADING",
            "VERIFICATION_OR_AFFIDAVIT",
            "ANNEXURE", "ANNEXURE", "ANNEXURE", "ANNEXURE",
            "AUTHORIZATION",
        ]

        out_pdf = os.path.join(tmp, "sec138_out.pdf")
        meta = build_sorted_filing_pdf(
            rep["_groups"], out_pdf,
            court_name=rep["court_name"], case_title=rep["case_title"],
            enable_pagination=True, replace_index=True,
            stamp_annexures=True, annexure_prefix="P", mode=rep["mode"],
            stamp_true_copy=True, true_copy_style="corner",
            bates_prefix="NI-",
            fill_index_place_date=True, index_place="Mumbai",
            enable_ocr=True, ocr_lang="eng+hin",
        )
        assert meta["true_copy_stamped_pages"] == 4, f"Expected TRUE COPY strictly on 4 annexure pages, got {meta['true_copy_stamped_pages']}"
        today_str = datetime.now().strftime("%d/%m/%Y")
        doc = fitz.open(out_pdf)
        try:
            idx_txt = doc[0].get_text("text")
            assert "Place: Mumbai" in idx_txt and today_str in idx_txt, f"Missing Place/Date footer on Index: {idx_txt}"
            assert "NI-001" not in idx_txt, "Index must stay unnumbered!"
            # Bates numbering on body pages 1..7 (NI-001 .. NI-007)
            for bp in range(1, len(doc)):
                pg_txt = doc[bp].get_text("text")
                assert f"NI-{bp:03d}" in pg_txt, f"Missing Bates NI-{bp:03d} on phys p.{bp + 1}"
            # TRUE COPY ONLY on Annexures (phys p.4..7), NEVER on Core Pleadings (p.2, p.3, p.8)
            for mi in meta["manifest_items"]:
                pg_txt = doc[mi["start_page"] - 1].get_text("text")
                if mi["is_core_pleading"]:
                    assert "TRUE COPY" not in pg_txt, f"Core pleading wrongly got TRUE COPY: {mi}"
                elif mi["is_annexure"]:
                    assert "TRUE COPY" in pg_txt, f"Annexure missing TRUE COPY: {mi}"
        finally:
            doc.close()

        # 3. Taxonomy profiles endpoint & commercial Statement of Truth check
        tc = TestClient(app)
        rp = tc.get("/api/court-taxonomy/profiles")
        assert rp.status_code == 200
        pids = {p["id"] for p in rp.json()["profiles"]}
        assert {"sec_138_ni", "bail_application", "civil_suit", "commercial_suit", "high_court_writ", "consumer_complaint", "family_matter", "pgc_rti", "arbitration"}.issubset(pids)

    print("FIXTURE_SEC_138_NI_ACT_AND_NEW_FEATURES_OK")


def test_taxonomy_commercial_and_14digit_rotated_scan() -> None:
    """Verify commercial Statement of Truth detection + 14-digit newline-split ID on 90-deg rotated scan."""
    with tempfile.TemporaryDirectory() as tmp:
        plaint = _make_text_pdf(os.path.join(tmp, "plaint.pdf"), [
            "IN THE COURT OF DISTRICT JUDGE (COMMERCIAL)\nAlpha Corp v. Beta Ltd\nCOMMERCIAL PLAINT\nSuit for recovery.",
        ])
        rep_no_sot = analyze_legal_bundle([{"filename": "plaint.pdf", "path": plaint}], use_ai=False, case_profile="commercial_suit")
        assert any("Statement of Truth" in m["label"] for m in rep_no_sot["case_checklist"]["missing_items"])

        sot = _make_text_pdf(os.path.join(tmp, "sot.pdf"), [
            "STATEMENT OF TRUTH\nI, Authorized Signatory, verify contents of the commercial plaint.",
        ])
        rep_with_sot = analyze_legal_bundle([
            {"filename": "plaint.pdf", "path": plaint},
            {"filename": "sot.pdf", "path": sot},
        ], use_ai=False, case_profile="commercial_suit")
        assert not any("Statement of Truth" in m["label"] for m in rep_with_sot["case_checklist"]["missing_items"])

        # 14-digit newline-split ID with OCR noise lines between label and number
        idx = _make_text_pdf(os.path.join(tmp, "idx.pdf"), [
            "INDEX\n1. Writ Petition\n2. Grievance No. 40094260013388 | Annexure P-1\n",
        ])
        wp = _make_text_pdf(os.path.join(tmp, "wp.pdf"), ["WRIT PETITION\nPetitioner v. Respondent."])
        rot14 = os.path.join(tmp, "rot14.pdf")
        img = Image.new("RGB", (600, 840), (245, 245, 245))
        d = ImageDraw.Draw(img)
        d.rectangle([50, 90, 500, 130], fill=(20, 20, 20))
        rdoc = fitz.open()
        rpg = rdoc.new_page(width=595.28, height=841.89)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85)
        rpg.insert_image(fitz.Rect(10, 10, 585, 830), stream=buf.getvalue())
        rpg.insert_textbox(fitz.Rect(40, 40, 420, 320), "Complaint No-\nName\nVGR.\n400942\n60013388", fontsize=11, render_mode=3)
        rpg.set_rotation(90)
        rdoc.save(rot14)
        rdoc.close()

        rep14 = analyze_legal_bundle([
            {"filename": "idx.pdf", "path": idx},
            {"filename": "wp.pdf", "path": wp},
            {"filename": "rot14.pdf", "path": rot14},
        ], use_ai=False)
        assert len(rep14["missing_items"]) == 0, f"14-digit OCR-noisy rotated slip failed to match: {rep14['missing_items']}"
    print("TAXONOMY_COMMERCIAL_AND_14DIGIT_ROTATED_OK")


def test_audit_7_regression_fixes() -> None:
    """
    Regression tests for the 7 real-world audit fixes:
      1. 3-page MAIN_PLEADING mentioning 'Action History' / 'Status Report' in Enclosures stays strictly 1->2->3.
      2. Missing Enclosures cross-check flags Undertaking / Legal Notice / Speed Post Tracking.
      3. 12-row long-title Index fits on 1 single page with ZERO orphan blank S.No. rows.
      4. AUTHORIZATION core pleading Index row has blank index_annexure_col (no misleading ANNEXURE A).
      5. TRUE COPY corner stamp lifts above bottom-right footer URLs inside an opaque white pill box.
      6. Page X of M & ANNEXURE P-4 have clean vertical separation on scanned/rotated letterhead pages.
    """
    with tempfile.TemporaryDirectory() as tmp:
        idx_pdf = _make_text_pdf(os.path.join(tmp, "idx.pdf"), [
            "INDEX\nS.No. | Particulars | Annexure | Page No.\n"
            "1. Formal Complaint before Public Grievances Commission (PGC)\n"
            "2. Letter of Authorization signed by Applicant | Annexure A\n"
            "3. Application Rejection Receipt (ARN: 207801778889) | Annexure B\n"
            "4. Site Measurement Map | Annexure C\n"
            "5. Grievance Portal Record No. 40094260013199 Tracker & Official Letter (dated 14/10/2026) | Annexure D\n"
            "6. Grievance Portal Record No. 40094260013388 Tracker (dated 10/11/2026) | Annexure E\n"
            "7. Online RTI Request Form (DEPT/R/2026/10001) | Annexure F\n"
            "8. First Appeal Form (DEPT/A/2026/20002) | Annexure G\n",
        ])
        comp_pdf = _make_text_pdf(os.path.join(tmp, "comp.pdf"), [
            "BEFORE THE HON'BLE PUBLIC GRIEVANCES COMMISSION\nFORMAL COMPLAINT\nPAGE_MARKER_ONE\nOpening facts of complaint.",
            "PAGE_MARKER_TWO\nSubmissions and legal grounds continued on second page.",
            "PAGE_MARKER_THREE\nPRAYER: Direct appropriate action.\nLIST OF ENCLOSURES:\n"
            "1. Copy of Undertaking\n"
            "2. Legal Notice dated 01/10/2026\n"
            "3. Speed Post Tracking Receipt\n"
            "4. RTI Action History and Status Report (DEPT/R/2026/10001)\n",
        ])
        auth_pdf = _make_text_pdf(os.path.join(tmp, "auth.pdf"), [
            "LETTER OF AUTHORIZATION\nI hereby authorize my representative to appear before the Commission.",
        ])
        rej_pdf = _make_text_pdf(os.path.join(tmp, "rej.pdf"), [
            "Details Of Application Status:\nARN: 207801778889\nRejected.",
        ])
        map_pdf = _make_text_pdf(os.path.join(tmp, "map.pdf"), [
            "SITE PLAN MAP\nMeasure distance 15 meters from main road.",
        ])
        grv1_tr = _make_text_pdf(os.path.join(tmp, "grv1.pdf"), [
            "Complaint Code : 40094260013199\nStatus: Forwarded\n1/2",
            "it is forwarded for field verification.\n2/2",
        ])
        grv1_ltr = os.path.join(tmp, "grv1_ltr.pdf")
        ld = fitz.open()
        lp = ld.new_page(width=595.28, height=841.89)
        lp.insert_textbox(
            fitz.Rect(50, 22, 545, 780),
            "OFFICE OF THE EXECUTIVE ENGINEER\nDt.-14-10-2026\nAction Taken Report for Grievance 40094260013199\nDepartment response letter.",
            fontsize=11, fontname="tiro",
        )
        lp.set_rotation(90)
        ld.save(grv1_ltr)
        ld.close()

        grv2_tr = _make_text_pdf(os.path.join(tmp, "grv2.pdf"), [
            "Complaint Code : 40094260013388\nStatus: Closed on 10/11/2026\nhttps://example.gov.in/ComplaintTracker",
        ])
        # RTI doc with footer URL in bottom-right corner to verify TRUE COPY pill lifts cleanly above URL!
        rti_path = os.path.join(tmp, "rti.pdf")
        rd = fitz.open()
        rp = rd.new_page(width=595.28, height=841.89)
        rp.insert_textbox(fitz.Rect(50, 60, 545, 400), "Online RTI Request Form Details\nRegistration Number\nDEPT/R/2026/10001\nRequest details.", fontsize=11)
        rp.insert_text(fitz.Point(340, 822), "https://rtionline.delhi.gov.in/view?id=10001", fontsize=8.5, fontname="helv")
        rd.save(rti_path)
        rd.close()

        rti_app = _make_text_pdf(os.path.join(tmp, "rti_app.pdf"), [
            "Online RTI Appeal Form Details\nRegistration Number\nDEPT/A/2026/20002\nAppeal details.",
        ])

        rep = analyze_legal_bundle([
            {"filename": "idx.pdf", "path": idx_pdf},
            {"filename": "comp.pdf", "path": comp_pdf},
            {"filename": "auth.pdf", "path": auth_pdf},
            {"filename": "rej.pdf", "path": rej_pdf},
            {"filename": "map.pdf", "path": map_pdf},
            {"filename": "grv1.pdf", "path": grv1_tr},
            {"filename": "grv1_ltr.pdf", "path": grv1_ltr},
            {"filename": "grv2.pdf", "path": grv2_tr},
            {"filename": "rti.pdf", "path": rti_path},
            {"filename": "rti_app.pdf", "path": rti_app},
        ], use_ai=False, annexure_style="P")

        # 2. Missing Enclosures cross-check
        miss_enc = [m["label"].lower() for m in rep["compliance"]["missing_enclosures"]]
        assert any("undertaking" in x for x in miss_enc), f"Missing Undertaking not flagged: {miss_enc}"
        assert any("legal notice" in x for x in miss_enc), f"Missing Legal Notice not flagged: {miss_enc}"
        assert any("tracking" in x for x in miss_enc), f"Missing Speed Post Tracking not flagged: {miss_enc}"
        assert any(w["code"] == "MISSING_ENCLOSURE" for w in rep["warnings"])

        out_pdf = os.path.join(tmp, "audit7_out.pdf")
        meta = build_sorted_filing_pdf(
            rep["_groups"], out_pdf,
            court_name=rep["court_name"], case_title=rep["case_title"],
            missing_items=rep["missing_items"], skip_duplicates=True,
            enable_pagination=True, replace_index=True,
            stamp_annexures=True, annexure_prefix="P", mode=rep["mode"],
            stamp_true_copy=True, true_copy_style="corner",
        )
        # 3. Single-page Index (zero spillover!)
        assert meta["index_pages"] == 1, f"Expected 1-page Index, got {meta['index_pages']}"

        manifest = meta["manifest_items"]
        # 4. AUTHORIZATION row has NO misleading ANNEXURE A in Index column
        auth_mi = [m for m in manifest if m["role"] == "AUTHORIZATION"][0]
        assert auth_mi["index_annexure_col"] == "" and auth_mi["annexure_code"] == "", f"AUTH had misleading annexure col: {auth_mi}"

        doc = fitz.open(out_pdf)
        try:
            # 1. MAIN_PLEADING stays strictly 1 -> 2 -> 3 (NEVER 3 -> 1 -> 2!)
            assert "PAGE_MARKER_ONE" in doc[1].get_text("text")
            assert "PAGE_MARKER_TWO" in doc[2].get_text("text")
            assert "PAGE_MARKER_THREE" in doc[3].get_text("text")

            # 3b. Zero orphan continuation rows in rendered Index table
            tbls = doc[0].find_tables()
            assert tbls.tables, "No table detected on Index page"
            trows = tbls.tables[0].extract()
            for r in trows[1:]:
                assert (r[0] or "").strip(), f"Orphan row with blank S.No. found: {r}"

            # 5. TRUE COPY on RTI page lifts above bottom-right footer URL
            rti_mi = [m for m in manifest if "10001" in m["title"]][0]
            rti_pg = doc[rti_mi["start_page"] - 1]
            url_rect = None
            tc_rect = None
            for blk in rti_pg.get_text("dict")["blocks"]:
                for ln in blk.get("lines", []):
                    tx = "".join(sp["text"] for sp in ln["spans"])
                    if "rtionline.delhi.gov.in" in tx:
                        url_rect = fitz.Rect(ln["bbox"])
                    if "TRUE COPY" in tx:
                        tc_rect = fitz.Rect(ln["bbox"])
            assert url_rect is not None and tc_rect is not None, f"Missing URL or TRUE COPY: url={url_rect}, tc={tc_rect}"
            assert tc_rect.y1 <= url_rect.y0 + 1.0, f"TRUE COPY overlapped footer URL: tc={tc_rect}, url={url_rect}"

            # 6. Rotated official letter (ANNEXURE P-4) shows Page X of M cleanly above ANNEXURE P-4
            ltr_mi = [m for m in manifest if "Action Taken" in m["title"] or m["annexure_code"] == "ANNEXURE P-4"][0]
            lpg = doc[ltr_mi["stamp_page_idx0"]]
            body_m = len(doc) - 1
            expected_pn = f"Page {ltr_mi['body_start']} of {body_m}"
            pn_vr, ax_vr = None, None
            for blk in lpg.get_text("dict")["blocks"]:
                for ln in blk.get("lines", []):
                    tx = "".join(sp["text"] for sp in ln["spans"])
                    vr = fitz.Rect(ln["bbox"]) * lpg.rotation_matrix
                    if expected_pn in tx:
                        pn_vr = vr
                    if ltr_mi["annexure_code"] in tx:
                        ax_vr = vr
            assert pn_vr is not None and ax_vr is not None, f"Missing stamps on {ltr_mi['annexure_code']}: pn={pn_vr}, ax={ax_vr}"
            assert pn_vr.y1 < ax_vr.y0, f"Page number overlapped Annexure badge: pn={pn_vr}, ax={ax_vr}"
        finally:
            doc.close()

    print("AUDIT_7_REGRESSION_FIXES_OK")


if __name__ == "__main__":
    test_mode_b_auto_index_links_and_toc_sync()
    test_mode_a_numbered_index_strict_toc_and_links()
    test_mode_a_unnumbered_index_no_invented_prefixes()
    test_offline_fallback_and_api_roundtrip()
    test_spaced_digit_id_grouping()
    test_six_efiling_features()
    test_advocate_pleading_vs_annexure_and_manifest_sync()
    test_distinct_annexure_splitting_and_auth_reorder()
    test_audit_strict_id_rotated_scan_and_rti_order()
    test_extract_reference_ids_unit()
    test_fixture_civil_commercial_suit()
    test_fixture_criminal_bail_application()
    test_fixture_mixed_rotated_scan_standalone_id()
    test_fixture_sec_138_ni_act_and_new_features()
    test_taxonomy_commercial_and_14digit_rotated_scan()
    test_audit_7_regression_fixes()
    print("ALL_LEGAL_SORTER_TESTS_PASSED")
