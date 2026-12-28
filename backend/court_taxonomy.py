"""
eMunshi — Universal Indian Court Filing Taxonomy (Single Source of Truth)
Domain-agnostic catalog of Indian court/tribunal pleadings, interim applications,
supporting annexures, canonical filing sequence, and case-type checklist profiles.
Zero hardcoded single-case hacks.
"""

from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple


# -------------------- 1. Canonical Filing Sequence Order --------------------

FILING_SEQUENCE_ORDER: Tuple[str, ...] = (
    "INDEX",
    "COURT_FEE_STAMP",
    "FILING_MEMO",
    "URGENCY_APPLICATION",
    "LIST_OF_DATES_SYNOPSIS",
    "MEMO_OF_PARTIES",
    "MAIN_PLEADING",
    "VERIFICATION_OR_AFFIDAVIT",
    "INTERIM_APPLICATION",
    "LIST_OF_DOCUMENTS",
    "ANNEXURE",
    "AUTHORIZATION",
    "PROCESS_FEE",
    "PROOF_OF_SERVICE",
)

LEGAL_ROLES: Tuple[str, ...] = FILING_SEQUENCE_ORDER + ("MISC_UNCLASSIFIED",)

# Core Pleadings / Formal Filing Instruments: NEVER classified or stamped as Annexures!
CORE_PLEADING_ROLES: frozenset[str] = frozenset({
    "INDEX",
    "COURT_FEE_STAMP",
    "FILING_MEMO",
    "URGENCY_APPLICATION",
    "LIST_OF_DATES_SYNOPSIS",
    "MEMO_OF_PARTIES",
    "MAIN_PLEADING",
    "VERIFICATION_OR_AFFIDAVIT",
    "INTERIM_APPLICATION",
    "LIST_OF_DOCUMENTS",
    "AUTHORIZATION",
    "PROCESS_FEE",
    "PROOF_OF_SERVICE",
})

ROLE_HIERARCHY_RANK: Dict[str, int] = {
    role: idx for idx, role in enumerate(LEGAL_ROLES)
}

ROLE_DISPLAY_LABELS: Dict[str, str] = {
    "INDEX": "Index",
    "COURT_FEE_STAMP": "Court Fee / e-Stamp",
    "FILING_MEMO": "Filing Memo / Checklist",
    "URGENCY_APPLICATION": "Urgency Application",
    "LIST_OF_DATES_SYNOPSIS": "Synopsis & List of Dates",
    "MEMO_OF_PARTIES": "Memo of Parties",
    "MAIN_PLEADING": "Main Pleading / Petition",
    "VERIFICATION_OR_AFFIDAVIT": "Affidavit / Verification",
    "INTERIM_APPLICATION": "Interim Application (I.A.)",
    "LIST_OF_DOCUMENTS": "List of Documents / Witnesses",
    "ANNEXURE": "Annexure",
    "AUTHORIZATION": "Vakalatnama / Authorization",
    "PROCESS_FEE": "Process Fee",
    "PROOF_OF_SERVICE": "Proof of Service",
    "MISC_UNCLASSIFIED": "Additional Document",
}

ALL_COURT_CATEGORIES: Tuple[str, ...] = (
    "Civil",
    "Commercial",
    "Criminal",
    "HighCourt",
    "SupremeCourt",
    "Family",
    "Consumer",
    "Tribunal",
    "RTI_PGC",
)


# -------------------- 2. Document Catalog (Single Source of Truth) --------------------
# Each subtype maps to:
#   canonical_name: clean human-readable Indian legal label
#   role: one of LEGAL_ROLES
#   is_annexure: True ONLY for supporting proof/evidence; False for ALL core pleadings
#   keywords: heading-weighted lowercase phrases/terms
#   fname_keywords: filename tokens (word-bounded)
#   court_categories: applicable Indian forum types

DOCUMENT_CATALOG: Dict[str, Dict[str, Any]] = {
    # --- Core Filing & Pleadings (is_annexure = False) ---
    "index": {
        "canonical_name": "Index",
        "role": "INDEX",
        "is_annexure": False,
        "keywords": ("index", "table of contents"),
        "fname_keywords": ("index",),
        "court_categories": ALL_COURT_CATEGORIES,
    },
    "court_fee": {
        "canonical_name": "Court Fee / e-Stamp Receipt",
        "role": "COURT_FEE_STAMP",
        "is_annexure": False,
        "keywords": (
            "e-court fee", "court fee receipt", "court fee", "shcil",
            "treasury challan", "e-stamp", "stamp duty", "judicial stamp",
            "non-judicial stamp", "filing fee receipt",
        ),
        "fname_keywords": ("court_fee", "courtfee", "estamp", "challan"),
        "court_categories": ALL_COURT_CATEGORIES,
    },
    "filing_memo": {
        "canonical_name": "Filing Memo / Scrutiny Sheet",
        "role": "FILING_MEMO",
        "is_annexure": False,
        "keywords": (
            "filing memo", "memo of filing", "opening sheet", "check list",
            "checklist", "scrutiny sheet", "registry proforma", "e-filing acknowledgment",
        ),
        "fname_keywords": ("filing_memo", "opening_sheet", "scrutiny", "checklist"),
        "court_categories": ALL_COURT_CATEGORIES,
    },
    "urgency_app": {
        "canonical_name": "Urgency Application",
        "role": "URGENCY_APPLICATION",
        "is_annexure": False,
        "keywords": (
            "urgency application", "urgent application", "urgent hearing",
            "early hearing application", "listing application", "mentioning memo",
        ),
        "fname_keywords": ("urgency", "urgent"),
        "court_categories": ALL_COURT_CATEGORIES,
    },
    "synopsis_dates": {
        "canonical_name": "Synopsis & List of Dates",
        "role": "LIST_OF_DATES_SYNOPSIS",
        "is_annexure": False,
        "keywords": (
            "synopsis and list of dates", "list of dates and events",
            "list of dates", "dates and events", "synopsis", "chronology of events",
        ),
        "fname_keywords": ("synopsis", "list_of_dates", "lod"),
        "court_categories": ALL_COURT_CATEGORIES,
    },
    "memo_of_parties": {
        "canonical_name": "Memo of Parties",
        "role": "MEMO_OF_PARTIES",
        "is_annexure": False,
        "keywords": ("memo of parties", "memorandum of parties", "array of parties"),
        "fname_keywords": ("memo_of_parties", "memo_parties", "mop"),
        "court_categories": ALL_COURT_CATEGORIES,
    },
    "plaint": {
        "canonical_name": "Plaint",
        "role": "MAIN_PLEADING",
        "is_annexure": False,
        "keywords": ("commercial plaint", "plaint", "suit for", "civil suit"),
        "fname_keywords": ("plaint", "suit"),
        "court_categories": ("Civil", "Commercial"),
    },
    "written_statement": {
        "canonical_name": "Written Statement",
        "role": "MAIN_PLEADING",
        "is_annexure": False,
        "keywords": ("written statement", "reply on behalf of", "counter affidavit"),
        "fname_keywords": ("written_statement", "ws", "reply"),
        "court_categories": ("Civil", "Commercial", "HighCourt", "Consumer", "Tribunal"),
    },
    "replication": {
        "canonical_name": "Replication / Rejoinder",
        "role": "MAIN_PLEADING",
        "is_annexure": False,
        "keywords": ("replication", "rejoinder"),
        "fname_keywords": ("replication", "rejoinder"),
        "court_categories": ("Civil", "Commercial", "HighCourt", "Consumer", "Tribunal"),
    },
    "writ_petition": {
        "canonical_name": "Writ Petition",
        "role": "MAIN_PLEADING",
        "is_annexure": False,
        "keywords": ("writ petition", "petition under article 226", "petition under article 32", "pil"),
        "fname_keywords": ("writ", "wp", "petition"),
        "court_categories": ("HighCourt", "SupremeCourt"),
    },
    "slp": {
        "canonical_name": "Special Leave Petition (SLP)",
        "role": "MAIN_PLEADING",
        "is_annexure": False,
        "keywords": ("special leave petition", "slp (c)", "slp (crl)", "article 136"),
        "fname_keywords": ("slp",),
        "court_categories": ("SupremeCourt",),
    },
    "appeal": {
        "canonical_name": "Memorandum of Appeal",
        "role": "MAIN_PLEADING",
        "is_annexure": False,
        "keywords": ("memorandum of appeal", "criminal appeal", "civil appeal", "regular first appeal", "second appeal"),
        "fname_keywords": ("appeal",),
        "court_categories": ("Civil", "Commercial", "Criminal", "HighCourt", "SupremeCourt", "Consumer", "Tribunal"),
    },
    "revision": {
        "canonical_name": "Revision Petition",
        "role": "MAIN_PLEADING",
        "is_annexure": False,
        "keywords": ("revision petition", "criminal revision", "civil revision"),
        "fname_keywords": ("revision",),
        "court_categories": ("Civil", "Criminal", "HighCourt"),
    },
    "bail_app": {
        "canonical_name": "Bail Application",
        "role": "MAIN_PLEADING",
        "is_annexure": False,
        "keywords": ("bail application", "regular bail", "anticipatory bail", "section 483 bnss", "section 482 bnss", "439 crpc", "438 crpc"),
        "fname_keywords": ("bail",),
        "court_categories": ("Criminal", "HighCourt", "SupremeCourt"),
    },
    "complaint_138": {
        "canonical_name": "Complaint u/s 138 NI Act",
        "role": "MAIN_PLEADING",
        "is_annexure": False,
        "keywords": ("complaint under section 138", "complaint u/s 138", "138 ni act", "138 of negotiable instruments", "cheque bounce complaint"),
        "fname_keywords": ("138", "ni_act"),
        "court_categories": ("Criminal",),
    },
    "consumer_complaint": {
        "canonical_name": "Consumer Complaint",
        "role": "MAIN_PLEADING",
        "is_annexure": False,
        "keywords": ("consumer complaint", "complaint under section 35", "consumer protection act", "e-jagriti"),
        "fname_keywords": ("consumer_complaint",),
        "court_categories": ("Consumer",),
    },
    "family_petition": {
        "canonical_name": "Family / Matrimonial Petition",
        "role": "MAIN_PLEADING",
        "is_annexure": False,
        "keywords": ("divorce petition", "hindu marriage act", "maintenance petition", "section 144 bnss", "125 crpc", "domestic violence", "dv petition", "custody petition"),
        "fname_keywords": ("divorce", "maintenance", "dv_petition"),
        "court_categories": ("Family",),
    },
    "claim_statement": {
        "canonical_name": "Statement of Claim",
        "role": "MAIN_PLEADING",
        "is_annexure": False,
        "keywords": ("statement of claim", "claim statement", "arbitral claim"),
        "fname_keywords": ("claim", "soc"),
        "court_categories": ("Tribunal", "Commercial"),
    },
    "formal_complaint": {
        "canonical_name": "Formal Complaint / Application",
        "role": "MAIN_PLEADING",
        "is_annexure": False,
        "keywords": ("formal complaint", "original application", "complaint under section", "complaint u/s", "application under section", "public grievances commission"),
        "fname_keywords": ("complaint", "petition", "oa"),
        "court_categories": ("Civil", "Criminal", "Consumer", "Tribunal", "RTI_PGC"),
    },
    "statement_of_truth": {
        "canonical_name": "Statement of Truth",
        "role": "VERIFICATION_OR_AFFIDAVIT",
        "is_annexure": False,
        "keywords": ("statement of truth",),
        "fname_keywords": ("statement_of_truth", "sot"),
        "court_categories": ("Commercial", "Civil"),
    },
    "income_assets_affidavit": {
        "canonical_name": "Income & Assets Affidavit",
        "role": "VERIFICATION_OR_AFFIDAVIT",
        "is_annexure": False,
        "keywords": ("income and assets affidavit", "affidavit of assets and liabilities", "rajnesh v. neha"),
        "fname_keywords": ("income_affidavit", "assets_affidavit"),
        "court_categories": ("Family",),
    },
    "evidence_affidavit": {
        "canonical_name": "Evidence Affidavit",
        "role": "VERIFICATION_OR_AFFIDAVIT",
        "is_annexure": False,
        "keywords": ("evidence affidavit", "affidavit by way of evidence", "pre-summoning evidence", "affidavit of evidence"),
        "fname_keywords": ("evidence_affidavit", "pse_affidavit"),
        "court_categories": ("Civil", "Commercial", "Criminal", "Family", "Consumer", "Tribunal"),
    },
    "affidavit": {
        "canonical_name": "Supporting Affidavit",
        "role": "VERIFICATION_OR_AFFIDAVIT",
        "is_annexure": False,
        "keywords": ("supporting affidavit", "service affidavit", "affidavit", "solemnly affirm"),
        "fname_keywords": ("affidavit",),
        "court_categories": ALL_COURT_CATEGORIES,
    },
    "verification": {
        "canonical_name": "Verification",
        "role": "VERIFICATION_OR_AFFIDAVIT",
        "is_annexure": False,
        "keywords": ("verification", "verified at"),
        "fname_keywords": ("verification",),
        "court_categories": ALL_COURT_CATEGORIES,
    },
    "stay_app": {
        "canonical_name": "Application for Stay",
        "role": "INTERIM_APPLICATION",
        "is_annexure": False,
        "keywords": ("stay application", "application for stay", "interim stay"),
        "fname_keywords": ("stay_app", "stay"),
        "court_categories": ("Civil", "Commercial", "HighCourt", "SupremeCourt", "Tribunal"),
    },
    "order_39_app": {
        "canonical_name": "Injunction Application (Order 39 R1&2)",
        "role": "INTERIM_APPLICATION",
        "is_annexure": False,
        "keywords": ("order 39 rule 1", "order xxxix", "temporary injunction", "interim injunction"),
        "fname_keywords": ("order39", "injunction"),
        "court_categories": ("Civil", "Commercial", "HighCourt"),
    },
    "condonation_app": {
        "canonical_name": "Condonation of Delay Application",
        "role": "INTERIM_APPLICATION",
        "is_annexure": False,
        "keywords": ("condonation of delay", "section 5 of limitation", "u/s 5 limitation"),
        "fname_keywords": ("condonation", "delay_app"),
        "court_categories": ALL_COURT_CATEGORIES,
    },
    "exemption_app": {
        "canonical_name": "Exemption Application",
        "role": "INTERIM_APPLICATION",
        "is_annexure": False,
        "keywords": ("exemption application", "exemption from filing certified", "exemption from personal appearance"),
        "fname_keywords": ("exemption",),
        "court_categories": ALL_COURT_CATEGORIES,
    },
    "misc_ia": {
        "canonical_name": "Interlocutory / Misc. Application (I.A.)",
        "role": "INTERIM_APPLICATION",
        "is_annexure": False,
        "keywords": ("interlocutory application", "miscellaneous application", "i.a. no", "interim relief application"),
        "fname_keywords": ("ia", "interim_app"),
        "court_categories": ALL_COURT_CATEGORIES,
    },
    "list_of_documents": {
        "canonical_name": "List of Documents",
        "role": "LIST_OF_DOCUMENTS",
        "is_annexure": False,
        "keywords": ("list of documents", "list of relied upon documents", "order vii rule 14"),
        "fname_keywords": ("list_of_documents", "lodoc"),
        "court_categories": ("Civil", "Commercial", "Consumer", "Family", "Tribunal"),
    },
    "list_of_witnesses": {
        "canonical_name": "List of Witnesses",
        "role": "LIST_OF_DOCUMENTS",
        "is_annexure": False,
        "keywords": ("list of witnesses", "witness list"),
        "fname_keywords": ("list_of_witnesses", "witnesses"),
        "court_categories": ("Civil", "Commercial", "Criminal", "Family", "Tribunal"),
    },
    "vakalatnama": {
        "canonical_name": "Vakalatnama",
        "role": "AUTHORIZATION",
        "is_annexure": False,
        "keywords": ("vakalatnama", "memo of appearance"),
        "fname_keywords": ("vakalat", "vakalatnama"),
        "court_categories": ALL_COURT_CATEGORIES,
    },
    "letter_of_authorization": {
        "canonical_name": "Letter of Authorization",
        "role": "AUTHORIZATION",
        "is_annexure": False,
        "keywords": ("letter of authorization", "letter of authorisation", "authority letter"),
        "fname_keywords": ("authorization", "authorisation", "authority_letter"),
        "court_categories": ALL_COURT_CATEGORIES,
    },
    "board_resolution": {
        "canonical_name": "Board Resolution",
        "role": "AUTHORIZATION",
        "is_annexure": False,
        "keywords": ("board resolution", "certified true copy of the resolution"),
        "fname_keywords": ("board_resolution", "resolution"),
        "court_categories": ("Commercial", "Civil", "Tribunal", "Criminal", "Consumer"),
    },
    "poa": {
        "canonical_name": "Power of Attorney (GPA / SPA)",
        "role": "AUTHORIZATION",
        "is_annexure": False,
        "keywords": ("power of attorney", "general power of attorney", "special power of attorney"),
        "fname_keywords": ("poa", "gpa", "spa", "power_of_attorney"),
        "court_categories": ALL_COURT_CATEGORIES,
    },
    "process_fee": {
        "canonical_name": "Process Fee / Summons Copy",
        "role": "PROCESS_FEE",
        "is_annexure": False,
        "keywords": ("process fee", "pf form", "talbana", "summons copy", "notice copy for service"),
        "fname_keywords": ("process_fee", "talbana", "pf_form"),
        "court_categories": ("Civil", "Commercial", "Criminal", "Family", "Consumer", "HighCourt"),
    },
    "advance_service_proof": {
        "canonical_name": "Proof of Advance Service",
        "role": "PROOF_OF_SERVICE",
        "is_annexure": False,
        "keywords": ("advance service proof", "proof of advance service", "email service proof", "affidavit of advance service", "certificate of service"),
        "fname_keywords": ("advance_service", "service_proof"),
        "court_categories": ("HighCourt", "SupremeCourt", "Commercial", "Tribunal"),
    },

    # --- Supporting Evidence / Annexures (is_annexure = True) ---
    "id_proof": {
        "canonical_name": "Identity Proof",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("aadhaar", "aadhar", "uidai", "pan card", "income tax department", "voter id", "epic card", "election commission", "passport", "driving licence", "driving license"),
        "fname_keywords": ("aadhaar", "aadhar", "pan", "voter", "epic", "passport", "license", "licence", "id_proof"),
        "court_categories": ALL_COURT_CATEGORIES,
    },
    "utility_bill": {
        "canonical_name": "Utility Bill",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("electricity bill", "water bill", "phone bill", "telephone bill", "mobile bill", "gas bill", "utility bill"),
        "fname_keywords": ("bill", "electricity", "water_bill"),
        "court_categories": ("Civil", "Consumer", "Family", "RTI_PGC", "HighCourt"),
    },
    "tax_invoice": {
        "canonical_name": "Invoice / Bill",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("tax invoice", "invoice", "purchase order", "proforma invoice", "bill"),
        "fname_keywords": ("invoice", "inv", "po"),
        "court_categories": ("Commercial", "Civil", "Consumer", "Tribunal", "Criminal"),
    },
    "bank_statement": {
        "canonical_name": "Bank Account Statement",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("bank statement", "account statement", "passbook", "ledger account", "statement of account"),
        "fname_keywords": ("bank", "statement", "passbook", "ledger"),
        "court_categories": ("Civil", "Commercial", "Criminal", "Family", "Consumer", "Tribunal"),
    },
    "itr": {
        "canonical_name": "Income Tax Return (ITR)",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("income tax return", "itr-v", "itr acknowledgement", "form 16", "assessment year"),
        "fname_keywords": ("itr", "form16"),
        "court_categories": ("Family", "Civil", "Commercial", "Tribunal"),
    },
    "salary_slip": {
        "canonical_name": "Salary Slip",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("salary slip", "pay slip", "payslip", "earnings statement"),
        "fname_keywords": ("salary", "payslip"),
        "court_categories": ("Family", "Civil", "Tribunal"),
    },
    "fir": {
        "canonical_name": "First Information Report (FIR)",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("first information report", "fir no", "f.i.r."),
        "fname_keywords": ("fir",),
        "court_categories": ("Criminal", "HighCourt", "SupremeCourt"),
    },
    "dd_entry": {
        "canonical_name": "DD Entry / General Diary",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("dd entry", "daily diary", "gd entry", "general diary"),
        "fname_keywords": ("dd_entry", "gd_entry"),
        "court_categories": ("Criminal", "HighCourt"),
    },
    "chargesheet": {
        "canonical_name": "Charge Sheet / Final Report",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("charge sheet", "chargesheet", "final report", "challan", "u/s 193 bnss", "u/s 173 crpc"),
        "fname_keywords": ("chargesheet", "charge_sheet", "challan"),
        "court_categories": ("Criminal", "HighCourt", "SupremeCourt"),
    },
    "mlc_medical": {
        "canonical_name": "MLC / Medical Record",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("medico legal", "mlc", "medical report", "medical bill", "medical record", "post mortem", "discharge summary", "prescription", "hospital", "lab report", "x-ray", "mri"),
        "fname_keywords": ("mlc", "medical", "hospital", "pmr", "discharge"),
        "court_categories": ("Criminal", "Civil", "Consumer", "HighCourt", "Family"),
    },
    "custody_certificate": {
        "canonical_name": "Custody Certificate",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("custody certificate", "superintendent central jail", "undertrial", "nominal roll"),
        "fname_keywords": ("custody", "nominal_roll"),
        "court_categories": ("Criminal", "HighCourt", "SupremeCourt"),
    },
    "dishonoured_cheque": {
        "canonical_name": "Dishonoured Cheque",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("dishonoured cheque", "dishonored cheque", "cheque no", "a/c payee", "pay self", "cheque"),
        "fname_keywords": ("cheque", "check"),
        "court_categories": ("Criminal", "Civil", "Commercial"),
    },
    "bank_return_memo": {
        "canonical_name": "Bank Return Memo",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("cheque return memo", "bank return memo", "return memo", "reason for return", "funds insufficient", "payment stopped by drawer", "account closed", "exceeds arrangement"),
        "fname_keywords": ("return_memo", "memo_return", "dishonour_memo"),
        "court_categories": ("Criminal", "Commercial", "Civil"),
    },
    "legal_notice": {
        "canonical_name": "Legal / Demand Notice",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("legal notice", "demand notice", "statutory notice", "eviction notice", "notice u/s 138", "notice"),
        "fname_keywords": ("notice", "legal_notice", "demand_notice"),
        "court_categories": ALL_COURT_CATEGORIES,
    },
    "postal_receipt": {
        "canonical_name": "Postal / Speed Post Receipt & Tracking",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("speed post", "india post", "postal receipt", "track consignment", "consignment no", "tracking", "courier slip", "courier receipt", "acknowledgment due", "registered post", "proof of dispatch", "proof of service"),
        "fname_keywords": ("postal", "speed_post", "speedpost", "tracking", "courier", "receipt"),
        "court_categories": ALL_COURT_CATEGORIES,
    },
    "agreement_deed": {
        "canonical_name": "Agreement / Deed",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("rent agreement", "tenancy agreement", "leave and license", "sale deed", "gift deed", "lease deed", "arbitration agreement", "agreement to sell", "memorandum of understanding", "mou", "agreement", "partnership deed"),
        "fname_keywords": ("deed", "agreement", "lease", "rent", "mou"),
        "court_categories": ("Civil", "Commercial", "Consumer", "Tribunal", "Family"),
    },
    "certificate_civil": {
        "canonical_name": "Marriage / Birth Certificate",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("marriage certificate", "birth certificate", "death certificate", "registration of marriage"),
        "fname_keywords": ("marriage_cert", "birth_cert", "death_cert"),
        "court_categories": ("Family", "Civil", "HighCourt"),
    },
    "lower_court_order": {
        "canonical_name": "Order / Judgment",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("impugned order", "lower court", "order dated", "certified copy", "judgment", "decree", "order sheet", "award"),
        "fname_keywords": ("order", "judgment", "decree", "award"),
        "court_categories": ALL_COURT_CATEGORIES,
    },
    "site_map": {
        "canonical_name": "Site Plan / Map",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("site plan", "naksha", "measure", "map"),
        "fname_keywords": ("map", "site_plan", "naksha"),
        "court_categories": ("Civil", "HighCourt", "Criminal", "RTI_PGC"),
    },
    "photograph": {
        "canonical_name": "Photograph",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("photograph", "photo"),
        "fname_keywords": ("photo", "photograph", "img"),
        "court_categories": ALL_COURT_CATEGORIES,
    },
    "digital_comm": {
        "canonical_name": "Email / Chat Transcript",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("whatsapp", "chat", "email", "e-mail", "sms", "screenshot"),
        "fname_keywords": ("whatsapp", "chat", "email", "screenshot"),
        "court_categories": ALL_COURT_CATEGORIES,
    },
    "certificate_63_bsa": {
        "canonical_name": "Certificate u/s 63 BSA / 65B IEA",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("section 63 bsa", "63 bsa", "65b", "section 65-b", "electronic record certificate", "certificate"),
        "fname_keywords": ("65b", "63bsa", "cert"),
        "court_categories": ALL_COURT_CATEGORIES,
    },
    "rti_document": {
        "canonical_name": "RTI Request / Appeal / Status",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("rti application", "rti request", "rti appeal", "online rti", "rti online", "action history of", "details of application status"),
        "fname_keywords": ("rti", "status", "history"),
        "court_categories": ("RTI_PGC", "HighCourt"),
    },
    "atr_letter": {
        "canonical_name": "Official Action Taken Letter (ATR)",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("action taken report", "atr", "atr letter"),
        "fname_keywords": ("atr",),
        "court_categories": ("RTI_PGC", "HighCourt", "Tribunal"),
    },
    "endorsement_slip": {
        "canonical_name": "Endorsement / Field Inspection Slip",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("endorsement slip", "inspection slip", "note sheet", "field inspection"),
        "fname_keywords": ("slip", "endorsement"),
        "court_categories": ("RTI_PGC", "Civil", "HighCourt"),
    },
    "representation": {
        "canonical_name": "Representation / Grievance Record",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("representation", "grievance", "complaint code", "portal printout", "rejection"),
        "fname_keywords": ("grievance", "representation", "portal", "rejection"),
        "court_categories": ("RTI_PGC", "HighCourt", "Consumer", "Tribunal"),
    },
    "insurance_doc": {
        "canonical_name": "Insurance Policy / Certificate",
        "role": "ANNEXURE",
        "is_annexure": True,
        "keywords": ("insurance policy", "insurance certificate", "insurance", "policy schedule"),
        "fname_keywords": ("insurance", "policy"),
        "court_categories": ("Civil", "Consumer", "Tribunal", "Criminal"),
    },
}


# -------------------- 3. Case-Type Profiles & Quick Bundle Checklists --------------------

CASE_TYPE_PROFILES: Dict[str, Dict[str, Any]] = {
    "sec_138_ni": {
        "id": "sec_138_ni",
        "label": "Sec 138 NI Act",
        "default_prefix": "P",
        "detect_keywords": ("138 ni", "negotiable instruments", "dishonoured cheque", "dishonored cheque", "cheque return memo", "return memo", "pre-summoning evidence"),
        "expected_items": [
            {"key": "complaint", "label": "Complaint u/s 138 NI Act", "match_roles": ["MAIN_PLEADING"], "match_keywords": ["138", "complaint"], "required": True},
            {"key": "cheque", "label": "Dishonoured Cheque", "match_subtypes": ["dishonoured_cheque"], "match_keywords": ["cheque"], "required": True},
            {"key": "return_memo", "label": "Bank Return Memo", "match_subtypes": ["bank_return_memo"], "match_keywords": ["return memo", "funds insufficient", "payment stopped", "account closed"], "required": True},
            {"key": "demand_notice", "label": "Legal Demand Notice", "match_subtypes": ["legal_notice"], "match_keywords": ["demand notice", "legal notice", "notice"], "required": True},
            {"key": "postal_receipt", "label": "Speed Post Receipt / Tracking", "match_subtypes": ["postal_receipt"], "match_keywords": ["speed post", "postal", "tracking", "consignment", "india post"], "required": True},
            {"key": "evidence_affidavit", "label": "Pre-Summoning Evidence Affidavit", "match_roles": ["VERIFICATION_OR_AFFIDAVIT"], "match_keywords": ["affidavit", "evidence"], "required": True},
            {"key": "vakalatnama", "label": "Vakalatnama", "match_roles": ["AUTHORIZATION"], "match_keywords": ["vakalatnama", "authorization"], "required": False},
        ],
    },
    "bail_application": {
        "id": "bail_application",
        "label": "Regular Bail",
        "default_prefix": "P",
        "detect_keywords": ("bail application", "regular bail", "anticipatory bail", "483 bnss", "482 bnss", "439 crpc", "438 crpc", "custody certificate"),
        "expected_items": [
            {"key": "bail_app", "label": "Bail Application", "match_roles": ["MAIN_PLEADING"], "match_keywords": ["bail"], "required": True},
            {"key": "memo_of_parties", "label": "Memo of Parties", "match_roles": ["MEMO_OF_PARTIES"], "match_keywords": ["memo of parties"], "required": True},
            {"key": "fir", "label": "Copy of FIR", "match_subtypes": ["fir"], "match_keywords": ["first information report", "fir"], "required": True},
            {"key": "custody", "label": "Custody Certificate", "match_subtypes": ["custody_certificate"], "match_keywords": ["custody certificate", "central jail", "nominal roll"], "required": False},
            {"key": "lower_order", "label": "Impugned Order / Rejection Order", "match_subtypes": ["lower_court_order"], "match_keywords": ["order dated", "impugned order", "rejection"], "required": False},
            {"key": "mlc", "label": "MLC / Medical Record", "match_subtypes": ["mlc_medical"], "match_keywords": ["mlc", "medical report"], "required": False},
            {"key": "vakalatnama", "label": "Vakalatnama", "match_roles": ["AUTHORIZATION"], "match_keywords": ["vakalatnama"], "required": True},
        ],
    },
    "civil_suit": {
        "id": "civil_suit",
        "label": "Civil Suit",
        "default_prefix": "P",
        "detect_keywords": ("civil suit", "plaint", "mesne profits", "permanent injunction", "specific performance", "recovery of possession"),
        "expected_items": [
            {"key": "plaint", "label": "Plaint", "match_roles": ["MAIN_PLEADING"], "match_keywords": ["plaint", "suit"], "required": True},
            {"key": "memo_of_parties", "label": "Memo of Parties", "match_roles": ["MEMO_OF_PARTIES"], "match_keywords": ["memo of parties"], "required": True},
            {"key": "affidavit", "label": "Supporting Affidavit", "match_roles": ["VERIFICATION_OR_AFFIDAVIT"], "match_keywords": ["affidavit", "verification"], "required": True},
            {"key": "list_of_docs", "label": "List of Documents", "match_roles": ["LIST_OF_DOCUMENTS"], "match_keywords": ["list of documents"], "required": False},
            {"key": "court_fee", "label": "Court Fee / e-Stamp", "match_roles": ["COURT_FEE_STAMP"], "match_keywords": ["court fee", "shcil", "e-stamp"], "required": False},
            {"key": "vakalatnama", "label": "Vakalatnama", "match_roles": ["AUTHORIZATION"], "match_keywords": ["vakalatnama"], "required": True},
        ],
    },
    "commercial_suit": {
        "id": "commercial_suit",
        "label": "Commercial Suit",
        "default_prefix": "P",
        "detect_keywords": ("commercial plaint", "commercial court", "statement of truth", "cs (comm)", "commercial suit"),
        "expected_items": [
            {"key": "plaint", "label": "Commercial Plaint", "match_roles": ["MAIN_PLEADING"], "match_keywords": ["plaint", "commercial"], "required": True},
            {"key": "statement_of_truth", "label": "Statement of Truth", "match_subtypes": ["statement_of_truth"], "match_keywords": ["statement of truth"], "required": True},
            {"key": "memo_of_parties", "label": "Memo of Parties", "match_roles": ["MEMO_OF_PARTIES"], "match_keywords": ["memo of parties"], "required": True},
            {"key": "list_of_docs", "label": "List of Documents", "match_roles": ["LIST_OF_DOCUMENTS"], "match_keywords": ["list of documents"], "required": False},
            {"key": "invoice", "label": "Tax Invoice / Agreement", "match_subtypes": ["tax_invoice", "agreement_deed"], "match_keywords": ["invoice", "agreement"], "required": False},
            {"key": "vakalatnama", "label": "Vakalatnama", "match_roles": ["AUTHORIZATION"], "match_keywords": ["vakalatnama"], "required": True},
        ],
    },
    "high_court_writ": {
        "id": "high_court_writ",
        "label": "High Court Writ",
        "default_prefix": "P",
        "detect_keywords": ("writ petition", "article 226", "high court of", "w.p.(c)", "wp (c)", "mandamus", "certiorari"),
        "expected_items": [
            {"key": "urgency", "label": "Urgency Application", "match_roles": ["URGENCY_APPLICATION"], "match_keywords": ["urgent", "urgency"], "required": False},
            {"key": "synopsis", "label": "Synopsis & List of Dates", "match_roles": ["LIST_OF_DATES_SYNOPSIS"], "match_keywords": ["synopsis", "list of dates"], "required": True},
            {"key": "memo_of_parties", "label": "Memo of Parties", "match_roles": ["MEMO_OF_PARTIES"], "match_keywords": ["memo of parties"], "required": True},
            {"key": "petition", "label": "Writ Petition", "match_roles": ["MAIN_PLEADING"], "match_keywords": ["writ petition"], "required": True},
            {"key": "affidavit", "label": "Supporting Affidavit", "match_roles": ["VERIFICATION_OR_AFFIDAVIT"], "match_keywords": ["affidavit"], "required": True},
            {"key": "vakalatnama", "label": "Vakalatnama", "match_roles": ["AUTHORIZATION"], "match_keywords": ["vakalatnama"], "required": True},
            {"key": "advance_service", "label": "Proof of Advance Service", "match_roles": ["PROOF_OF_SERVICE"], "match_keywords": ["advance service", "email service"], "required": False},
        ],
    },
    "consumer_complaint": {
        "id": "consumer_complaint",
        "label": "Consumer / e-Jagriti",
        "default_prefix": "A",
        "detect_keywords": ("consumer complaint", "consumer protection act", "e-jagriti", "section 35", "deficiency in service", "district consumer"),
        "expected_items": [
            {"key": "complaint", "label": "Consumer Complaint", "match_roles": ["MAIN_PLEADING"], "match_keywords": ["consumer complaint", "complaint"], "required": True},
            {"key": "memo_of_parties", "label": "Memo of Parties", "match_roles": ["MEMO_OF_PARTIES"], "match_keywords": ["memo of parties"], "required": True},
            {"key": "affidavit", "label": "Supporting Affidavit", "match_roles": ["VERIFICATION_OR_AFFIDAVIT"], "match_keywords": ["affidavit"], "required": True},
            {"key": "invoice", "label": "Invoice / Payment Receipt", "match_subtypes": ["tax_invoice", "agreement_deed"], "match_keywords": ["invoice", "receipt", "agreement"], "required": True},
            {"key": "notice", "label": "Legal Notice / Correspondence", "match_subtypes": ["legal_notice"], "match_keywords": ["legal notice", "notice"], "required": False},
            {"key": "vakalatnama", "label": "Vakalatnama / Authorization", "match_roles": ["AUTHORIZATION"], "match_keywords": ["vakalatnama", "authorization"], "required": False},
        ],
    },
    "family_matter": {
        "id": "family_matter",
        "label": "Family Matter",
        "default_prefix": "P",
        "detect_keywords": ("divorce petition", "hindu marriage act", "maintenance petition", "144 bnss", "125 crpc", "domestic violence", "income and assets affidavit", "family court"),
        "expected_items": [
            {"key": "petition", "label": "Family / Matrimonial Petition", "match_roles": ["MAIN_PLEADING"], "match_keywords": ["petition", "divorce", "maintenance", "domestic violence"], "required": True},
            {"key": "memo_of_parties", "label": "Memo of Parties", "match_roles": ["MEMO_OF_PARTIES"], "match_keywords": ["memo of parties"], "required": True},
            {"key": "income_assets", "label": "Income & Assets Affidavit", "match_subtypes": ["income_assets_affidavit"], "match_keywords": ["income and assets", "assets and liabilities"], "required": False},
            {"key": "marriage_cert", "label": "Marriage Certificate / ID Proof", "match_subtypes": ["certificate_civil", "id_proof"], "match_keywords": ["marriage certificate", "aadhaar", "pan"], "required": False},
            {"key": "affidavit", "label": "Supporting Affidavit", "match_roles": ["VERIFICATION_OR_AFFIDAVIT"], "match_keywords": ["affidavit"], "required": True},
            {"key": "vakalatnama", "label": "Vakalatnama", "match_roles": ["AUTHORIZATION"], "match_keywords": ["vakalatnama"], "required": True},
        ],
    },
    "pgc_rti": {
        "id": "pgc_rti",
        "label": "PGC / RTI",
        "default_prefix": "A",
        "detect_keywords": ("public grievances commission", "rti online", "online rti", "grievance", "complaint code", "action taken report"),
        "expected_items": [
            {"key": "complaint", "label": "Formal Complaint / Representation", "match_roles": ["MAIN_PLEADING"], "match_keywords": ["complaint", "representation"], "required": True},
            {"key": "authorization", "label": "Letter of Authorization", "match_roles": ["AUTHORIZATION"], "match_keywords": ["authorization", "authorisation"], "required": False},
            {"key": "rti_or_grievance", "label": "Grievance / RTI Record", "match_subtypes": ["rti_document", "representation", "atr_letter"], "match_keywords": ["grievance", "rti", "atr", "action taken"], "required": True},
            {"key": "id_proof", "label": "ID Proof / Supporting Bill", "match_subtypes": ["id_proof", "utility_bill"], "match_keywords": ["aadhaar", "bill", "id proof"], "required": False},
        ],
    },
    "arbitration": {
        "id": "arbitration",
        "label": "Arbitration",
        "default_prefix": "C",
        "detect_keywords": ("arbitration", "arbitral tribunal", "statement of claim", "section 11", "section 34", "arbitration and conciliation act"),
        "expected_items": [
            {"key": "claim", "label": "Statement of Claim", "match_roles": ["MAIN_PLEADING"], "match_keywords": ["statement of claim", "arbitration"], "required": True},
            {"key": "agreement", "label": "Arbitration Agreement / Contract", "match_subtypes": ["agreement_deed"], "match_keywords": ["agreement", "contract"], "required": True},
            {"key": "notice", "label": "Arbitration Invocation Notice", "match_subtypes": ["legal_notice"], "match_keywords": ["notice", "invocation"], "required": False},
            {"key": "affidavit", "label": "Supporting Affidavit / Statement of Truth", "match_roles": ["VERIFICATION_OR_AFFIDAVIT"], "match_keywords": ["affidavit", "statement of truth"], "required": True},
            {"key": "authorization", "label": "Board Resolution / Vakalatnama", "match_roles": ["AUTHORIZATION"], "match_keywords": ["board resolution", "vakalatnama", "authorization"], "required": False},
        ],
    },
}


# -------------------- 4. Taxonomy Detection & Checklist Helpers --------------------

_SUBTYPE_ORDER: Tuple[str, ...] = (
    # Core filing instruments first (so "enclosed herewith Annexure P-1" inside a Petition never flips it)
    "index",
    "court_fee",
    "filing_memo",
    "urgency_app",
    "synopsis_dates",
    "memo_of_parties",
    "process_fee",
    "advance_service_proof",
    "vakalatnama",
    "letter_of_authorization",
    "board_resolution",
    "poa",
    "statement_of_truth",
    "income_assets_affidavit",
    "evidence_affidavit",
    "affidavit",
    "verification",
    "list_of_documents",
    "list_of_witnesses",
    "stay_app",
    "order_39_app",
    "condonation_app",
    "exemption_app",
    "misc_ia",
)

_ANNEXURE_SUBTYPE_ORDER: Tuple[str, ...] = (
    "bank_return_memo",
    "dishonoured_cheque",
    "fir",
    "dd_entry",
    "chargesheet",
    "custody_certificate",
    "mlc_medical",
    "legal_notice",
    "postal_receipt",
    "id_proof",
    "utility_bill",
    "tax_invoice",
    "bank_statement",
    "itr",
    "salary_slip",
    "agreement_deed",
    "certificate_civil",
    "lower_court_order",
    "site_map",
    "photograph",
    "digital_comm",
    "certificate_63_bsa",
    "rti_document",
    "atr_letter",
    "endorsement_slip",
    "representation",
    "insurance_doc",
)

_MAIN_PLEADING_SUBTYPE_ORDER: Tuple[str, ...] = (
    "complaint_138",
    "bail_app",
    "writ_petition",
    "slp",
    "appeal",
    "revision",
    "consumer_complaint",
    "family_petition",
    "claim_statement",
    "written_statement",
    "replication",
    "plaint",
    "formal_complaint",
)


def detect_document_subtype_key(text: str, filename: str = "") -> str:
    """Identify the closest DOCUMENT_CATALOG subtype key from heading + filename (generic)."""
    raw = text or ""
    title_l = raw[:320].lower()
    head_l = raw[:1200].lower()
    fname_l = os.path.basename(filename or "").lower()
    zone_l = head_l if len(raw.strip()) < 520 else title_l
    combined = f"{fname_l}\n{zone_l}"

    for key in _SUBTYPE_ORDER + _MAIN_PLEADING_SUBTYPE_ORDER + _ANNEXURE_SUBTYPE_ORDER:
        entry = DOCUMENT_CATALOG[key]
        if any(kw in combined for kw in entry["keywords"]):
            return key
        f_kws = entry.get("fname_keywords") or ()
        if f_kws and re.search(
            r"(?<![a-z0-9])(?:" + "|".join(re.escape(t) for t in f_kws) + r")(?![a-z0-9])",
            fname_l,
        ):
            return key
    return ""


def detect_case_type(text_blob: str) -> Dict[str, Any]:
    """Auto-detect probable Indian court case type profile and default Annexure prefix."""
    hay = (text_blob or "").lower()
    if not hay.strip():
        return {"id": "civil_suit", "label": "Civil Suit", "default_prefix": "P", "confidence": 0.0}

    best_id = "civil_suit"
    best_score = 0
    for pid, prof in CASE_TYPE_PROFILES.items():
        score = sum(1 for kw in prof["detect_keywords"] if kw in hay)
        if score > best_score:
            best_score = score
            best_id = pid

    chosen = CASE_TYPE_PROFILES[best_id]
    return {
        "id": chosen["id"],
        "label": chosen["label"],
        "default_prefix": chosen["default_prefix"],
        "confidence": round(min(0.95, 0.25 + best_score * 0.2), 2) if best_score > 0 else 0.0,
    }


def check_bundle_against_profile(
    profile_id: str,
    groups_meta: Sequence[Dict[str, Any]],
    text_blob: str = "",
) -> Dict[str, Any]:
    """Check uploaded bundle items against a CASE_TYPE_PROFILES entry and report missing docs."""
    prof = CASE_TYPE_PROFILES.get(profile_id)
    if not prof:
        detected = detect_case_type(text_blob)
        prof = CASE_TYPE_PROFILES[detected["id"]]

    roles_present = {str(g.get("role") or "") for g in groups_meta}
    subtypes_present = {str(g.get("subtype") or "") for g in groups_meta if g.get("subtype")}
    titles_hay = " ".join(str(g.get("title") or "") + " " + " ".join(g.get("source_names") or []) for g in groups_meta).lower()
    full_hay = f"{titles_hay}\n{(text_blob or '').lower()}"

    present: List[Dict[str, Any]] = []
    missing: List[Dict[str, Any]] = []
    for item in prof["expected_items"]:
        matched = False
        if any(r in roles_present for r in (item.get("match_roles") or [])):
            matched = True
        if not matched and any(st in subtypes_present for st in (item.get("match_subtypes") or [])):
            matched = True
        if not matched and any(kw in titles_hay for kw in (item.get("match_keywords") or [])):
            matched = True
        if not matched and item.get("match_subtypes") and any(kw in full_hay for kw in (item.get("match_keywords") or [])):
            # Require at least heading/title match or specific multi-word evidence cue inside full text
            if any(len(kw.split()) >= 2 and kw in full_hay for kw in (item.get("match_keywords") or [])):
                matched = True
        rec = {"key": item["key"], "label": item["label"], "required": bool(item.get("required"))}
        if matched:
            present.append(rec)
        else:
            missing.append(rec)

    return {
        "profile_id": prof["id"],
        "label": prof["label"],
        "default_prefix": prof["default_prefix"],
        "present_items": present,
        "missing_items": missing,
    }


def list_case_type_profiles_public() -> List[Dict[str, Any]]:
    """Lightweight serializable list of profiles for frontend Quick Bundle Check UI."""
    return [
        {
            "id": p["id"],
            "label": p["label"],
            "default_prefix": p["default_prefix"],
            "expected_labels": [it["label"] for it in p["expected_items"]],
        }
        for p in CASE_TYPE_PROFILES.values()
    ]
