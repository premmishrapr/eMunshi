"""
eMunshi — Judgment Finder (Case Law & Compilation)
Primary Engine: Gemini (ordered model fallback chain) + Google Search Grounding.
Fallback Engine: Curated library of 32+ landmark Indian Supreme Court judgments
with fuzzy keyword matching (no scraping, no HTTP 403, no external kanoon links).
Exports clean, unbranded A4 Times-Roman PDFs with instant zero-retention cleanup.
"""

from __future__ import annotations

import logging
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

import pymupdf as fitz  # PyMuPDF
from dotenv import load_dotenv

from .gemini_client import generate_content_with_fallback, get_primary_gemini_model
from .pdf_fonts import estimate_block_height, finalize_unicode_pdf, insert_rich_text

logger = logging.getLogger(__name__)

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
load_dotenv()

try:
    from google import genai
    from google.genai import types
    HAS_GENAI = True
except Exception:
    genai = None
    types = None
    HAS_GENAI = False

MODEL_NAME = get_primary_gemini_model()
A4_WIDTH_PT = 595.28
A4_HEIGHT_PT = 841.89


# -------------------- Curated Landmark Indian Supreme Court Library (32+ Judgments) --------------------

LANDMARK_LIBRARY: List[Dict[str, Any]] = [
    {
        "title": "Sushila Aggarwal v. State (NCT of Delhi)",
        "court": "Supreme Court of India (Constitution Bench)",
        "year": "2020",
        "citation": "(2020) 5 SCC 1",
        "tags": "anticipatory bail 438 crpc bnss 482 duration no time limit chargesheet",
        "ratio": (
            "Protection granted under Section 438 CrPC (anticipatory bail) need not invariably be limited "
            "to a fixed period and can continue until the end of the trial. Courts may impose reasonable "
            "conditions under Sections 437(3) and 438(2) depending on the facts of each case."
        ),
        "key_points": [
            "Anticipatory bail does not automatically expire upon filing of a chargesheet or summoning.",
            "Special or restrictive conditions must be tailored to the facts, not imposed mechanically.",
            "Investigation agency may apply under Section 439(2) for cancellation if conditions are violated.",
        ],
    },
    {
        "title": "Gurbaksh Singh Sibbia v. State of Punjab",
        "court": "Supreme Court of India (Constitution Bench)",
        "year": "1980",
        "citation": "(1980) 2 SCC 565",
        "tags": "anticipatory bail 438 crpc bnss 482 personal liberty article 21 discretion",
        "ratio": (
            "Section 438 CrPC is a vital safeguard of personal liberty under Article 21 and must be "
            "construed broadly rather than crippled by rigid judge-made restrictions. Filing of an FIR "
            "is not a condition precedent; only a reasonable belief of arrest is required."
        ),
        "key_points": [
            "Judicial discretion under Section 438 must remain flexible and free from inflexible formulae.",
            "Blanket anticipatory bail orders cannot be passed; accusation must be concrete.",
            "Denial of bail should not be used as a punitive measure before conviction.",
        ],
    },
    {
        "title": "P. Chidambaram v. Directorate of Enforcement",
        "court": "Supreme Court of India",
        "year": "2019",
        "citation": "(2019) 9 SCC 24",
        "tags": "anticipatory bail 438 crpc economic offence pmla money laundering ed custodial interrogation",
        "ratio": (
            "Grant of anticipatory bail under Section 438 CrPC is an extraordinary power to be exercised "
            "sparingly, especially in economic offences involving deep-rooted conspiracies and huge loss "
            "of public funds. Custodial interrogation may be qualitatively more elicitation-oriented."
        ),
        "key_points": [
            "Economic offences form a class apart requiring careful scrutiny at the anticipatory bail stage.",
            "Anticipatory bail is not granted as a matter of right where effective investigation demands custody.",
            "Gravity of offence, role of accused, and risk of tampering with evidence are decisive factors.",
        ],
    },
    {
        "title": "P. Chidambaram v. Directorate of Enforcement (Regular Bail)",
        "court": "Supreme Court of India",
        "year": "2019",
        "citation": "(2020) 13 SCC 791",
        "tags": "regular bail 439 economic offence pmla triple test gravity jail exception",
        "ratio": (
            "Even in economic offences, bail is not to be denied solely on the allegation of gravity "
            "once the triple test is satisfied and investigation is substantially complete. "
            "Bail jurisprudence remains rooted in 'bail is the rule, jail is the exception'."
        ),
        "key_points": [
            "Triple test: (1) flight risk, (2) tampering with evidence, (3) influencing witnesses.",
            "Basic jurisprudence of bail applies across offences subject to statutory bars.",
            "Prolonged pre-trial detention cannot substitute for punishment.",
        ],
    },
    {
        "title": "Y.S. Jagan Mohan Reddy v. Central Bureau of Investigation",
        "court": "Supreme Court of India",
        "year": "2013",
        "citation": "(2013) 7 SCC 439",
        "tags": "economic offence bail cbi white collar crime public funds 439 crpc",
        "ratio": (
            "Economic offences having deep-rooted conspiracies and involving huge loss of public funds "
            "must be viewed seriously as grave offences affecting the country's economy. Courts must "
            "weigh the nature of accusation, severity of punishment, and impact on pending investigation."
        ),
        "key_points": [
            "Economic offences constitute a distinct class warranting stricter bail evaluation.",
            "Courts should examine whether release would hamper ongoing complex financial probes.",
            "Public interest and societal confidence are relevant factors alongside individual liberty.",
        ],
    },
    {
        "title": "Arnesh Kumar v. State of Bihar",
        "court": "Supreme Court of India",
        "year": "2014",
        "citation": "(2014) 8 SCC 273",
        "tags": "arrest guidelines 41a crpc 498a seven years notice unnecessary arrest magistrate",
        "ratio": (
            "Police officers must not arrest mechanically in offences punishable with imprisonment up to "
            "7 years, including Section 498A IPC. Mandatory compliance with Section 41 and notice under "
            "Section 41A CrPC is required, failing which officers and magistrates face departmental action."
        ),
        "key_points": [
            "Applies to all offences punishable with up to 7 years imprisonment (extended to BNSS Sec. 35).",
            "Checklist under Section 41(1)(b)(ii) must be recorded and forwarded to the Magistrate.",
            "Failure to comply entitles the accused to bail and renders the officer liable for contempt.",
        ],
    },
    {
        "title": "Satender Kumar Antil v. Central Bureau of Investigation",
        "court": "Supreme Court of India",
        "year": "2022",
        "citation": "(2022) 10 SCC 51",
        "tags": "bail guidelines categories 41a crpc arrest chargesheet economic offence undertrial",
        "ratio": (
            "Consolidated comprehensive bail guidelines categorizing offences into four groups (A–D) to "
            "curb unnecessary arrests and prolonged pre-trial detention. Reaffirmed strict adherence to "
            "Section 41A CrPC and mandated expeditious disposal of bail applications."
        ),
        "key_points": [
            "Category A (≤7 yrs): No automatic arrest on filing of chargesheet; summons preferred.",
            "Category D (Economic Offences): Bail decided on merits considering seriousness and statutory bars.",
            "Bail applications must ordinarily be decided within 2 weeks; anticipatory bail within 6 weeks.",
        ],
    },
    {
        "title": "Sanjay Chandra v. Central Bureau of Investigation",
        "court": "Supreme Court of India",
        "year": "2012",
        "citation": "(2012) 1 SCC 40",
        "tags": "bail economic offence 2g scam trial delay jail exception 439 crpc",
        "ratio": (
            "The object of bail is neither punitive nor preventative but solely to secure the appearance "
            "of the accused at trial. Where the chargesheet is filed and trial is likely to take considerable "
            "time, continued incarceration violates Article 21."
        ),
        "key_points": [
            "Deprivation of liberty must be considered a punishment unless necessity is strictly proved.",
            "Seriousness of charge alone cannot justify indefinite pre-trial detention.",
            "Conditions can adequately address apprehension of witness tampering or absconding.",
        ],
    },
    {
        "title": "Vijay Madanlal Choudhary v. Union of India",
        "court": "Supreme Court of India",
        "year": "2022",
        "citation": "2022 SCC OnLine SC 929",
        "tags": "pmla money laundering twin conditions section 45 ed bail economic offence",
        "ratio": (
            "Upheld the constitutional validity of key PMLA provisions including arrest, attachment, and "
            "the twin conditions for bail under Section 45. Clarified that the twin conditions apply to "
            "both regular and anticipatory bail applications under PMLA."
        ),
        "key_points": [
            "Section 45 twin conditions require reasonable grounds to believe the accused is not guilty.",
            "ECIR is an internal document, though grounds of arrest must be communicated to the accused.",
            "Possession or concealment of proceeds of crime constitutes the core offence under Section 3.",
        ],
    },
    {
        "title": "D.K. Basu v. State of West Bengal",
        "court": "Supreme Court of India",
        "year": "1997",
        "citation": "(1997) 1 SCC 416",
        "tags": "arrest guidelines custodial violence memo of arrest article 21 22 police rights",
        "ratio": (
            "Laid down eleven mandatory procedural safeguards to be strictly followed by police in all "
            "cases of arrest and detention to prevent custodial torture and abuse of power, holding "
            "compensation as a public law remedy under Articles 32 and 226."
        ),
        "key_points": [
            "Mandatory memo of arrest attested by a witness and countersigned by the arrestee.",
            "Right to inform a friend/relative of arrest location and right to medical examination.",
            "Police officers must wear clear name tags displaying designations during arrest/interrogation.",
        ],
    },
    {
        "title": "Rangappa v. Sri Mohan",
        "court": "Supreme Court of India (3-Judge Bench)",
        "year": "2010",
        "citation": "(2010) 11 SCC 441",
        "tags": "138 ni act cheque bounce presumption 139 legally enforceable debt rebuttal",
        "ratio": (
            "Once the drawer admits execution of the cheque, the statutory presumption under Section 139 "
            "of the NI Act includes the existence of a legally enforceable debt or liability. "
            "The accused may rebut this presumption on a preponderance of probabilities."
        ),
        "key_points": [
            "Rebuttal does not require the accused to step into the witness box if complainant's case creates doubt.",
            "Section 139 operates as a reverse onus clause favoring the holder in due course.",
            "Overruled earlier restrictive view in Krishna Janardhan Bhat on existence of debt.",
        ],
    },
    {
        "title": "Sripati Singh v. State of Jharkhand",
        "court": "Supreme Court of India",
        "year": "2021",
        "citation": "2021 SCC OnLine SC 1002",
        "tags": "138 ni act security cheque cheque bounce defence legally enforceable debt",
        "ratio": (
            "A cheque issued as 'security' is not exempt from Section 138 NI Act merely because it was "
            "given as security. If the underlying loan or liability has matured and remains unpaid on the "
            "date of presentation, dishonour attracts criminal liability under Section 138."
        ),
        "key_points": [
            "Prior discharge of liability must be proved by the accused to escape Section 138 on a security cheque.",
            "There is no hard-and-fast bar against presenting a security cheque once default occurs.",
            "Courts examine whether a subsisting legally enforceable debt existed on the presentation date.",
        ],
    },
    {
        "title": "Dashrath Rupsingh Rathod v. State of Maharashtra",
        "court": "Supreme Court of India (3-Judge Bench)",
        "year": "2014",
        "citation": "(2014) 9 SCC 129",
        "tags": "138 ni act territorial jurisdiction cheque bounce bank dishonour",
        "ratio": (
            "Held that territorial jurisdiction for a Section 138 NI Act complaint originally lay where "
            "the cheque was dishonoured by the drawee bank. (Subsequently superseded by the 2015 "
            "Amendment inserting Section 142(2) fixing jurisdiction at the payee's collecting bank branch.)"
        ),
        "key_points": [
            "Foundational precedent clarifying cause of action under Section 138 NI Act.",
            "Always cite alongside the NI (Amendment) Act, 2015 — Section 142(2) for current jurisdiction.",
            "Clarified distinction between completion of offence and territorial venue.",
        ],
    },
    {
        "title": "Bir Singh v. Mukesh Kumar",
        "court": "Supreme Court of India",
        "year": "2019",
        "citation": "(2019) 4 SCC 197",
        "tags": "138 ni act blank signed cheque 139 presumption cheque bounce filling details",
        "ratio": (
            "If a signed blank cheque is voluntarily handed over towards payment, the holder has implied "
            "authority under Section 20 NI Act to fill in the particulars. Section 139 presumption still "
            "applies unless cogent evidence shows no debt existed."
        ),
        "key_points": [
            "Mere assertion that cheque was blank or filled by another handwriting is no defence.",
            "Revisional courts should not lightly overturn concurrent findings unless perverse.",
            "Fiduciary relationship or loan repayment without receipt does not automatically rebut presumption.",
        ],
    },
    {
        "title": "Meters and Instruments Pvt. Ltd. v. Kanchan Mehta",
        "court": "Supreme Court of India",
        "year": "2018",
        "citation": "(2018) 1 SCC 560",
        "tags": "138 ni act compounding cheque bounce summary trial compensation 147",
        "ratio": (
            "Offence under Section 138 NI Act is primarily a civil wrong given criminal overtones; "
            "speedy disposal and compensatory settlement should be encouraged. If the accused deposits "
            "the cheque amount with reasonable interest/costs, courts may close proceedings appropriately."
        ),
        "key_points": [
            "Encourages early compounding under Section 147 NI Act and use of online/summary proceedings.",
            "Object of Section 138 is to enhance credibility of negotiable instruments and compensate the payee.",
            "Read together with the Constitution Bench clarification in Re: Expeditious Trial (2021).",
        ],
    },
    {
        "title": "Gian Singh v. State of Punjab",
        "court": "Supreme Court of India (3-Judge Bench)",
        "year": "2012",
        "citation": "(2012) 10 SCC 303",
        "tags": "482 crpc bnss 528 quashing fir settlement compromise non-compoundable 498a",
        "ratio": (
            "High Courts may exercise inherent power under Section 482 CrPC to quash criminal proceedings "
            "even for non-compoundable offences where disputes are predominantly civil, commercial, or "
            "matrimonial and parties have genuinely settled. Heinous offences cannot be quashed by compromise."
        ),
        "key_points": [
            "Heinous offences (murder, rape, dacoity, Prevention of Corruption Act) cannot be quashed on settlement.",
            "Matrimonial (498A) and family disputes may be quashed to secure ends of justice.",
            "High Court must consider whether continuation of trial would be an exercise in futility.",
        ],
    },
    {
        "title": "State of Haryana v. Bhajan Lal",
        "court": "Supreme Court of India",
        "year": "1992",
        "citation": "1992 Supp (1) SCC 335",
        "tags": "482 crpc quashing fir seven categories malafide abuse of process article 226",
        "ratio": (
            "Laid down the classic seven illustrative categories under which High Courts may quash an FIR "
            "or criminal complaint under Section 482 CrPC or Article 226 to prevent abuse of process of law "
            "or secure the ends of justice."
        ),
        "key_points": [
            "Quashing justified where allegations taken at face value disclose no cognizable offence.",
            "Quashing warranted where proceedings are manifestly attended with mala fide or ulterior motive.",
            "Power must be exercised sparingly and in the rarest of rare cases.",
        ],
    },
    {
        "title": "Social Action Forum for Manav Adhikar v. Union of India",
        "court": "Supreme Court of India",
        "year": "2018",
        "citation": "(2018) 10 SCC 443",
        "tags": "498a ipc cruelty matrimonial bail arrest guidelines rajesh sharma modified",
        "ratio": (
            "Modified the earlier Rajesh Sharma directions by removing the mandatory Family Welfare "
            "Committee filter prior to police action under Section 498A IPC, while preserving strict "
            "compliance with Arnesh Kumar arrest safeguards and speedy bail adjudication."
        ),
        "key_points": [
            "Investigating officers remain bound by Section 41 and 41A CrPC safeguards.",
            "Recovery of disputed dowry items alone is not a ground to refuse bail.",
            "Trial courts may grant exemption from personal appearance to outstation family members.",
        ],
    },
    {
        "title": "Rajnesh v. Neha",
        "court": "Supreme Court of India",
        "year": "2020",
        "citation": "(2021) 2 SCC 324",
        "tags": "maintenance 125 crpc dv act affidavit assets liabilities interim maintenance matrimonial",
        "ratio": (
            "Issued mandatory pan-India guidelines for determining maintenance across Section 125 CrPC, "
            "DV Act, and Hindu Marriage Act proceedings, including compulsory Affidavit of Disclosure of "
            "Assets and Liabilities and uniform date of grant (date of filing of application)."
        ),
        "key_points": [
            "Overlapping jurisdiction: subsequent court must adjust/set off maintenance already awarded.",
            "Maintenance is ordinarily payable from the date of filing the maintenance application.",
            "Filing false disclosures in the Affidavit of Assets invites action for perjury.",
        ],
    },
    {
        "title": "Arjun Panditrao Khotkar v. Kailash Kushanrao Gorantyal",
        "court": "Supreme Court of India (3-Judge Bench)",
        "year": "2020",
        "citation": "(2020) 7 SCC 1",
        "tags": "65b evidence act electronic record certificate bsa 63 digital evidence mandatory",
        "ratio": (
            "A certificate under Section 65B(4) of the Indian Evidence Act (now Section 63 BSA) is a "
            "mandatory condition precedent for admissibility of secondary electronic evidence such as "
            "CDs, pen drives, printouts, or CCTV clips. It is unnecessary only where the original device itself is produced."
        ),
        "key_points": [
            "Reaffirmed Anvar P.V. and overruled Shafhi Mohammad's relaxation of Section 65B(4).",
            "Trial court may compel a third party (e.g., telecom operator) to issue the certificate.",
            "Certificate should ideally accompany the record, though courts have discretion on timing.",
        ],
    },
    {
        "title": "Lalita Kumari v. Government of Uttar Pradesh",
        "court": "Supreme Court of India (Constitution Bench)",
        "year": "2014",
        "citation": "(2014) 2 SCC 1",
        "tags": "fir registration mandatory 154 crpc preliminary inquiry cognizable offence",
        "ratio": (
            "Registration of an FIR under Section 154 CrPC is mandatory if the information discloses "
            "commission of a cognizable offence. Preliminary inquiry is permissible only in limited "
            "categories (matrimonial, commercial, medical negligence, corruption) to ascertain cognizability."
        ),
        "key_points": [
            "Preliminary inquiry must be completed within a time-bound period (ordinarily 7 days).",
            "Reasonableness or credibility of information is not a ground to refuse FIR registration.",
            "Refusal to register FIR warrants action against the erring police officer.",
        ],
    },
    {
        "title": "Hardeep Singh v. State of Punjab",
        "court": "Supreme Court of India (Constitution Bench)",
        "year": "2014",
        "citation": "(2014) 3 SCC 92",
        "tags": "319 crpc additional accused summoning trial evidence degree of satisfaction",
        "ratio": (
            "Power under Section 319 CrPC to summon additional accused can be exercised on the basis of "
            "evidence adduced during inquiry or trial. The degree of satisfaction required is more than "
            "a prima facie case (as for framing charge), though short of certainty of conviction."
        ),
        "key_points": [
            "Examination-in-chief alone can form a valid basis without waiting for cross-examination.",
            "Persons not named in the FIR or discharged earlier may be summoned under Section 319.",
            "Power is extraordinary and must be exercised sparingly upon strong, cogent evidence.",
        ],
    },
    {
        "title": "Collector, Land Acquisition, Anantnag v. Mst. Katiji",
        "court": "Supreme Court of India",
        "year": "1987",
        "citation": "(1987) 2 SCC 107",
        "tags": "limitation act section 5 condonation of delay sufficient cause liberal approach",
        "ratio": (
            "Laid down the liberal, justice-oriented principles governing condonation of delay under "
            "Section 5 of the Limitation Act. When substantial justice and technical considerations are "
            "pitted against each other, the cause of substantial justice deserves preference."
        ),
        "key_points": [
            "A litigant ordinarily does not stand to benefit by lodging an appeal late.",
            "Refusing condonation can defeat a meritorious matter at the threshold.",
            "'Every day's delay must be explained' does not imply a pedantic, hyper-technical approach.",
        ],
    },
    {
        "title": "Esha Bhattacharjee v. Managing Committee of Raghunathpur Nafar Academy",
        "court": "Supreme Court of India",
        "year": "2013",
        "citation": "(2013) 12 SCC 649",
        "tags": "limitation section 5 condonation of delay gross negligence sufficient cause",
        "ratio": (
            "Synthesized the principles on condonation of delay, drawing a clear distinction between "
            "short, bona fide delays (which deserve liberal consideration) and inordinate delays caused "
            "by gross negligence, lack of bona fides, or deliberate inaction."
        ),
        "key_points": [
            "Increasing tendency to perceive delay as a non-serious matter must be curbed.",
            "Concept of liberal approach does not license total disregard of statutory limitation.",
            "Prejudice caused to the opposite party must be weighed before condoning long delays.",
        ],
    },
    {
        "title": "Dalpat Kumar v. Prahlad Singh",
        "court": "Supreme Court of India",
        "year": "1992",
        "citation": "(1992) 1 SCC 719",
        "tags": "injunction order 39 rule 1 2 cpc prima facie case irreparable injury balance of convenience",
        "ratio": (
            "For grant of temporary injunction under Order 39 Rules 1 and 2 CPC, the plaintiff must "
            "establish all three classic pillars cumulatively: (1) prima facie case, (2) irreparable "
            "injury not compensable in money, and (3) balance of convenience in their favour."
        ),
        "key_points": [
            "Prima facie case is not synonymous with 'prima facie title'; requires a serious triable issue.",
            "Irreparable injury does not mean physical impossibility of remedy, but inadequacy of damages.",
            "Satisfaction of all three elements is mandatory before restraining the opposite party.",
        ],
    },
    {
        "title": "Wander Ltd. v. Antox India P. Ltd.",
        "court": "Supreme Court of India",
        "year": "1990",
        "citation": "1990 Supp SCC 727",
        "tags": "injunction appeal discretion order 39 cpc appellate interference",
        "ratio": (
            "An appellate court will not interfere with the exercise of discretion by a trial court in "
            "granting or refusing an interim injunction merely because it would have reached a different "
            "conclusion, unless the discretion was exercised arbitrarily, capriciously, or perversely."
        ),
        "key_points": [
            "Governs scope of appellate review in Order 43 Rule 1(r) appeals.",
            "Interlocutory orders should preserve status quo pending trial on merits.",
            "Trial court's reasonable view deserves deference at the interim stage.",
        ],
    },
    {
        "title": "Vidya Drolia v. Durga Trading Corporation",
        "court": "Supreme Court of India (3-Judge Bench)",
        "year": "2020",
        "citation": "(2021) 2 SCC 1",
        "tags": "arbitration section 8 11 arbitrability four-fold test landlord tenant",
        "ratio": (
            "Established the four-fold test for non-arbitrability of disputes and clarified that "
            "Section 11/8 referral courts conduct only a prima facie review of the existence and "
            "validity of an arbitration agreement, leaving complex issues to the tribunal."
        ),
        "key_points": [
            "Four-fold test bars arbitration for actions in rem, sovereign functions, or statutory monopolies.",
            "Landlord-tenant disputes under the Transfer of Property Act are generally arbitrable.",
            "'When in doubt, do refer' governs referral-stage judicial scrutiny.",
        ],
    },
    {
        "title": "Associate Builders v. Delhi Development Authority",
        "court": "Supreme Court of India",
        "year": "2015",
        "citation": "(2015) 3 SCC 49",
        "tags": "arbitration section 34 setting aside award patent illegality public policy",
        "ratio": (
            "Defined the narrow contours of judicial interference under Section 34 of the Arbitration "
            "and Conciliation Act, 1996. Courts cannot re-appreciate evidence like an appellate forum "
            "and may set aside awards only for specific statutory grounds like patent illegality or perversity."
        ),
        "key_points": [
            "Arbitrator is the master of the quantity and quality of evidence.",
            "A plausible interpretation of the contract cannot be substituted by the court.",
            "Read alongside Ssangyong Engineering (2019) for post-2015 amendment limits.",
        ],
    },
    {
        "title": "Chand Rani v. Kamal Rani",
        "court": "Supreme Court of India (Constitution Bench)",
        "year": "1993",
        "citation": "(1993) 1 SCC 519",
        "tags": "specific relief contract immovable property time essence of contract readiness willingness",
        "ratio": (
            "In agreements for sale of immovable property, time is generally not presumed to be the "
            "essence of the contract unless expressly stipulated or inferred from surrounding "
            "circumstances and the parties' conduct."
        ),
        "key_points": [
            "Plaintiff must still prove continuous readiness and willingness to perform within a reasonable time.",
            "Fixing a period does not automatically make time the essence in real estate contracts.",
            "Conduct of parties and correspondence are critical in determining intention.",
        ],
    },
    {
        "title": "Whirlpool Corporation v. Registrar of Trade Marks",
        "court": "Supreme Court of India",
        "year": "1998",
        "citation": "(1998) 8 SCC 1",
        "tags": "writ petition article 226 alternative remedy natural justice jurisdiction fundamental rights",
        "ratio": (
            "Existence of an alternative statutory remedy does not operate as an absolute bar to the "
            "High Court's writ jurisdiction under Article 226. Writs are maintainable where there is "
            "violation of fundamental rights, breach of natural justice, or wholly lack of jurisdiction."
        ),
        "key_points": [
            "Three classic exceptions to the self-imposed alternative remedy rule.",
            "Also applies where the vires of an Act or statutory rule is challenged.",
            "Frequently cited in tax, regulatory, and tender writ petitions.",
        ],
    },
    {
        "title": "Maneka Gandhi v. Union of India",
        "court": "Supreme Court of India (7-Judge Bench)",
        "year": "1978",
        "citation": "(1978) 1 SCC 248",
        "tags": "article 21 14 19 personal liberty golden triangle natural justice due process passport",
        "ratio": (
            "Transformed Article 21 by holding that 'procedure established by law' must be fair, just, "
            "and reasonable, not arbitrary or fanciful. Linked Articles 14, 19, and 21 into the "
            "'Golden Triangle' of Indian constitutional law."
        ),
        "key_points": [
            "Natural justice (audi alteram partem) is integral to fair administrative procedure.",
            "State action affecting liberty must simultaneously pass Articles 14, 19, and 21.",
            "Foundation for modern constitutional rights and public interest jurisprudence.",
        ],
    },
    {
        "title": "K.S. Puttaswamy v. Union of India",
        "court": "Supreme Court of India (9-Judge Bench)",
        "year": "2017",
        "citation": "(2017) 10 SCC 1",
        "tags": "right to privacy article 21 proportionality test fundamental right aadhaar data protection",
        "ratio": (
            "Unanimously affirmed the Right to Privacy as an intrinsic fundamental right protected "
            "under Article 21 and Part III of the Constitution. Any state restriction on privacy must "
            "satisfy the tests of legality, legitimate aim, and proportionality."
        ),
        "key_points": [
            "Three-fold proportionality standard governs any intrusion into personal data or privacy.",
            "Privacy includes informational privacy, bodily autonomy, and decisional freedom.",
            "Overruled M.P. Sharma and Kharak Singh to the extent they denied privacy as a right.",
        ],
    },
]


def _get_gemini_client() -> Optional[Any]:
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not HAS_GENAI or not api_key or api_key == "your_key_here":
        return None
    try:
        return genai.Client(api_key=api_key)
    except Exception:
        return None


def _extract_json_object(raw: str) -> Optional[Dict[str, Any]]:
    if not raw:
        return None
    cleaned = re.sub(r"^```(?:json)?\s*", "", raw.strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return data
        if isinstance(data, list):
            return {"results": data}
    except Exception:
        pass
    m = re.search(r"\{[\s\S]*\}", cleaned)
    if m:
        try:
            data = json.loads(m.group(0))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return None


def _parse_gemini_results(raw_text: str, max_results: int) -> List[Dict[str, Any]]:
    data = _extract_json_object(raw_text)
    if not data or not isinstance(data.get("results"), list):
        return []
    cleaned: List[Dict[str, Any]] = []
    for item in data["results"][:max_results]:
        if not isinstance(item, dict) or not item.get("title"):
            continue
        kp = item.get("key_points") or []
        if isinstance(kp, str):
            kp = [kp]
        cleaned.append(
            {
                "title": str(item.get("title")).strip(),
                "court": str(item.get("court") or "Indian Court").strip(),
                "year": str(item.get("year") or "").strip(),
                "citation": str(item.get("citation") or "Verify official reporter").strip(),
                "ratio": str(item.get("ratio") or "").strip(),
                "key_points": [str(x).strip() for x in kp if str(x).strip()][:5],
            }
        )
    return cleaned


def _search_gemini_grounded(query: str, mode: str, max_results: int = 5) -> Tuple[Optional[List[Dict[str, Any]]], str, str]:
    """
    Two-tier Gemini judgment lookup (using the configured model fallback chain):
      1. Try Google Search Grounding first (returns engine='gemini_grounded').
      2. If Search Grounding fails (e.g., ClientError/quota on free API keys),
         fall back cleanly to strict anti-hallucination JSON mode
         (returns engine='gemini_knowledge').
    Returns (results_or_None, engine, error_reason).
    """
    client = _get_gemini_client()
    if client is None:
        return None, "", "missing_api_key"

    mode_desc = (
        "The advocate is searching by exact judgment name or citation."
        if mode == "name"
        else "The advocate is searching by case facts / legal issue."
    )

    base_prompt = (
        f"You are an expert Indian legal research assistant. {mode_desc}\n"
        f"Query: {query}\n\n"
        f"Return up to {max_results} REAL, well-established Indian Supreme Court or High Court judgments "
        "strictly relevant to this query. NEVER fabricate case names, years, or citations. "
        "If unsure of an exact reporter citation, write 'Verify official reporter'. "
        "If you cannot identify real matching judgments, return {\"results\": []}.\n"
        "Return STRICT JSON ONLY (no markdown, no extra prose) in this schema:\n"
        "{\n"
        '  "results": [\n'
        "    {\n"
        '      "title": "Exact Case Name (e.g. Arnesh Kumar v. State of Bihar)",\n'
        '      "court": "Court Name (e.g. Supreme Court of India)",\n'
        '      "year": "YYYY",\n'
        '      "citation": "Official reporter citation (e.g. (2014) 8 SCC 273)",\n'
        '      "ratio": "3 to 4 line practical holding and legal principle an advocate can rely on.",\n'
        '      "key_points": ["Concise citable point 1", "Concise citable point 2", "Concise citable point 3"]\n'
        "    }\n"
        "  ]\n"
        "}\n"
        "Do NOT include indiankanoon.org links or fabricated URLs."
    )

    grounded_err = ""
    # Tier 1: Gemini (model fallback chain) + Google Search Grounding
    try:
        config = types.GenerateContentConfig(
            temperature=0.1,
            tools=[types.Tool(google_search=types.GoogleSearch())],
        )
        response, _ = generate_content_with_fallback(
            client,
            contents=base_prompt,
            config=config,
        )
        raw_text = response.text or ""
        if not raw_text and getattr(response, "candidates", None):
            parts = response.candidates[0].content.parts or []
            raw_text = "\n".join(getattr(p, "text", "") for p in parts if getattr(p, "text", ""))
        cleaned = _parse_gemini_results(raw_text, max_results)
        if cleaned:
            return cleaned, "gemini_grounded", ""
        grounded_err = "empty_or_invalid_grounded_json"
    except Exception as exc:
        grounded_err = exc.__class__.__name__
        logger.warning("Gemini grounded search unavailable (%s); trying standard Gemini JSON mode.", grounded_err)

    # Tier 2: Standard Gemini JSON mode (model fallback chain)
    try:
        config2 = types.GenerateContentConfig(
            temperature=0.05,
            response_mime_type="application/json",
        )
        response2, _ = generate_content_with_fallback(
            client,
            contents=base_prompt,
            config=config2,
        )
        raw_text2 = response2.text or ""
        cleaned2 = _parse_gemini_results(raw_text2, max_results)
        if cleaned2:
            return cleaned2, "gemini_knowledge", ""
        return None, "", "empty_results"
    except Exception as exc:
        logger.warning("Standard Gemini judgment lookup failed: %s", exc.__class__.__name__)
        return None, "", exc.__class__.__name__ or grounded_err


def _strip_internal_fields(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "title": item.get("title", ""),
        "court": item.get("court", ""),
        "year": item.get("year", ""),
        "citation": item.get("citation", ""),
        "ratio": item.get("ratio", ""),
        "key_points": list(item.get("key_points") or []),
    }


def _search_local_library(query: str, mode: str, max_results: int = 6) -> List[Dict[str, Any]]:
    """Fuzzy keyword search across the curated 32+ Indian Supreme Court landmark library."""
    q_low = (query or "").lower().strip()
    if not q_low:
        return [_strip_internal_fields(item) for item in LANDMARK_LIBRARY[:max_results]]

    stopwords = {
        "the", "and", "for", "with", "from", "that", "this", "case", "law",
        "vs", "v", "of", "in", "on", "to", "a", "an", "under", "india",
    }
    raw_tokens = [t for t in re.findall(r"[a-z0-9]+", q_low) if len(t) >= 2 and t not in stopwords]
    if not raw_tokens:
        raw_tokens = [q_low]

    scored: List[Tuple[float, Dict[str, Any]]] = []
    for item in LANDMARK_LIBRARY:
        title_l = item["title"].lower()
        cit_l = item["citation"].lower()
        tags_l = item["tags"].lower()
        ratio_l = item["ratio"].lower()
        pts_l = " ".join(item["key_points"]).lower()

        score = 0.0
        if q_low in title_l:
            score += 25.0
        if q_low in cit_l:
            score += 20.0

        for tok in raw_tokens:
            if tok in title_l:
                score += 6.0 if mode == "name" else 4.0
            if tok in cit_l:
                score += 5.0
            if tok in tags_l:
                score += 4.5
            if tok in ratio_l:
                score += 2.0
            if tok in pts_l:
                score += 1.5

        if score > 0:
            scored.append((score, item))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [_strip_internal_fields(item) for _, item in scored[:max_results]]


def search_judgments(query: str, mode: str = "facts", max_results: int = 6) -> Dict[str, Any]:
    """
    Search Indian Supreme Court & High Court judgments.
    1. Gemini 2.5 Flash + Google Search Grounding (if available on key).
    2. Standard Gemini 2.5 Flash JSON mode (strict anti-hallucination prompt).
    3. Curated 32-case Supreme Court library fallback.
    """
    cleaned_q = " ".join((query or "").split()).strip()
    if not cleaned_q:
        return {
            "results": [],
            "engine": "local",
            "ai_used": False,
            "notice": "Please enter case facts, a legal section, or a judgment name.",
        }

    ai_results, engine, reason = _search_gemini_grounded(cleaned_q, mode=mode, max_results=min(max_results, 5))
    if ai_results:
        notice = (
            ""
            if engine == "gemini_grounded"
            else "Live Google Search Grounding is unavailable on the current API tier; results generated via Gemini 2.5 Flash — verify citations against official court records."
        )
        return {
            "results": ai_results,
            "engine": engine,
            "ai_used": True,
            "notice": notice,
        }

    local_matches = _search_local_library(cleaned_q, mode=mode, max_results=max_results)
    if reason == "missing_api_key":
        fallback_note = (
            "Showing curated landmark Supreme Court precedents "
            "(configure GEMINI_API_KEY in backend/.env for AI search)."
        )
    else:
        fallback_note = (
            f"Live AI search unavailable right now ({reason}) — "
            "showing curated landmark Supreme Court precedents instead."
        )

    if local_matches:
        return {
            "results": local_matches,
            "engine": "local_library",
            "ai_used": False,
            "fallback_reason": reason,
            "notice": fallback_note,
        }

    return {
        "results": [],
        "engine": "local_library",
        "ai_used": False,
        "fallback_reason": reason,
        "notice": (
            "No exact match found in the offline landmark library. Try broader keywords "
            "(e.g., 438 CrPC, 138 NI Act, 498A, 65B, Injunction, Arbitration)."
        ),
    }


def generate_judgment_pdf(
    out_path: str,
    title: str,
    court: str = "",
    year: str = "",
    citation: str = "",
    ratio: str = "",
    key_points: Optional[List[str]] = None,
) -> str:
    """
    Generate a clean, unbranded A4 Unicode Court-Ready Judgment Summary PDF
    (renders Latin, ₹ Rupee, em-dashes, and Devanagari/Hindi accurately).
    """
    doc = fitz.open()
    try:
        margin_l = 58.0
        margin_r = 52.0
        margin_t = 58.0
        margin_b = 64.0
        content_w = A4_WIDTH_PT - margin_l - margin_r

        def _new_page() -> Tuple[fitz.Page, float]:
            pg = doc.new_page(width=A4_WIDTH_PT, height=A4_HEIGHT_PT)
            return pg, margin_t

        page, y = _new_page()

        # Centered Case Title (14pt Bold Unicode Serif/Devanagari)
        title_txt = (title or "JUDGMENT").strip()
        th = estimate_block_height(title_txt, content_w, fontsize=14.0, line_height=1.35) + 4.0
        insert_rich_text(page, fitz.Rect(margin_l, y, margin_l + content_w, y + th), title_txt, fontsize=14.0, bold=True, align="center", line_height=1.35)
        y += th + 2.0

        # Court / Year / Citation Subtitle
        meta_parts = [p.strip() for p in [court, year, citation] if p and p.strip()]
        meta_line = "  |  ".join(meta_parts)
        if meta_line:
            mh = estimate_block_height(meta_line, content_w, fontsize=11.0, line_height=1.3) + 4.0
            insert_rich_text(page, fitz.Rect(margin_l, y, margin_l + content_w, y + mh), meta_line, fontsize=11.0, bold=False, align="center", color="#262626", line_height=1.3)
            y += mh + 4.0

        page.draw_line((margin_l, y), (A4_WIDTH_PT - margin_r, y), color=(0, 0, 0), width=1.1)
        page.draw_line((margin_l, y + 2.5), (A4_WIDTH_PT - margin_r, y + 2.5), color=(0, 0, 0), width=0.5)
        y += 20.0

        # Ratio / Practical Holding
        if ratio and ratio.strip():
            insert_rich_text(page, fitz.Rect(margin_l, y, margin_l + content_w, y + 22.0), "RATIO DECIDENDI / HOLDING", fontsize=12.0, bold=True)
            y += 22.0
            rh = estimate_block_height(ratio.strip(), content_w, fontsize=11.5, line_height=1.42) + 8.0
            if y + rh > A4_HEIGHT_PT - margin_b:
                page, y = _new_page()
            insert_rich_text(page, fitz.Rect(margin_l, y, margin_l + content_w, y + rh), ratio.strip(), fontsize=11.5, align="justify", line_height=1.42)
            y += rh + 12.0

        # Citable Key Points
        points = [str(p).strip() for p in (key_points or []) if str(p).strip()]
        if points:
            if y + 36.0 > A4_HEIGHT_PT - margin_b:
                page, y = _new_page()
            insert_rich_text(page, fitz.Rect(margin_l, y, margin_l + content_w, y + 22.0), "KEY CITABLE PRINCIPLES", fontsize=12.0, bold=True)
            y += 22.0
            for idx, pt in enumerate(points, start=1):
                line_txt = f"{idx}.  {pt}"
                ph = estimate_block_height(line_txt, content_w - 8.0, fontsize=11.0, line_height=1.38) + 6.0
                if y + ph > A4_HEIGHT_PT - margin_b:
                    page, y = _new_page()
                insert_rich_text(page, fitz.Rect(margin_l + 4.0, y, margin_l + content_w, y + ph), line_txt, fontsize=11.0, line_height=1.38)
                y += ph + 3.0

        # Subtle unbranded verification note at bottom
        note_y = A4_HEIGHT_PT - 52.0
        page.draw_line((margin_l, note_y - 8.0), (A4_WIDTH_PT - margin_r, note_y - 8.0), color=(0.75, 0.75, 0.75), width=0.5)
        insert_rich_text(
            page,
            fitz.Rect(margin_l, note_y - 2.0, margin_l + content_w, note_y + 20.0),
            "Note: Verify full judgment text from the official court record before citing in court.",
            fontsize=9.0,
            color="#555555",
        )

        return finalize_unicode_pdf(doc, out_path)
    finally:
        doc.close()
