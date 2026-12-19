"""Five unseen records, written by hand as a person would write them, for an honest first-run test.

    python -m devtools.fresh_set        # writes C:\\EpochZero\\datasets\\fresh

Deliberately NOT built with devtools/demo_dataset.py: different layouts, Indian brand names (Glycomet, Telma, Ecosprin,
Septran), clinical shorthand (K/C/O, c/o, ? UTI), ambiguous DD/MM/YY dates, a handwriting-style font, a name written
as an initial. Everything is fictional (patient, doctors, hospitals). The MRI film uses the same 24 de-identified
JPGs as the demo set (display only, never sent to a model).

The answer key (truth.json) is written together with the records and frozen with a SHA-256 before any pipeline run.
Honest limit: the author of these records also knows how CLINEXUS works, so this is weaker than records from outside.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import pymupdf

OUT = Path(r"C:\EpochZero\datasets\fresh")
MRI = Path(r"C:\EpochZero\datasets\external\mri_kaggle\SE000003")
INK = r"C:\Windows\Fonts\Inkfree.ttf"
W, H = 595, 842
PATIENT = {"patient_code": "FRS-P01", "name": "Lakshmi Narayana Rao", "birth_date": "1963-03-09", "gender": "M"}


class Canvas:
    """One page; every drawing call is rotated by the same angle about the page centre (a tilted photo or scan)."""

    def __init__(self, bg: tuple = (1, 1, 1), paper: tuple | None = None, angle: float = 0.0) -> None:
        self.doc = pymupdf.open()
        self.page = self.doc.new_page(width=W, height=H)
        self.morph = (pymupdf.Point(W / 2, H / 2), pymupdf.Matrix(angle)) if angle else None
        self.page.draw_rect(self.page.rect, fill=bg, color=None)
        if paper:
            self.page.draw_rect(pymupdf.Rect(34, 30, W - 34, H - 30), fill=paper, color=(0.8, 0.8, 0.78), width=0.6, morph=self.morph)

    def text(self, x: float, y: float, s: str, size: float = 10, font: str = "helv", color: tuple = (0, 0, 0)) -> None:
        kw = {"fontfile": INK} if font == "ink" else {}
        self.page.insert_text((x, y), s, fontsize=size, fontname=font, color=color, morph=self.morph, **kw)

    def line(self, x0: float, y0: float, x1: float, y1: float, width: float = 0.7, color: tuple = (0.3, 0.3, 0.3)) -> None:
        self.page.draw_line((x0, y0), (x1, y1), color=color, width=width, morph=self.morph)

    def save_pdf(self, path: Path) -> None:
        self.doc.save(path)

    def save_jpg(self, path: Path, dpi: int = 110, quality: int = 50, gray: bool = False) -> None:
        pix = self.page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY if gray else pymupdf.csRGB)
        pix.save(path, jpg_quality=quality)


def rx_handwritten(path: Path) -> None:
    c = Canvas(bg=(0.42, 0.36, 0.3), paper=(0.98, 0.97, 0.93), angle=-2.6)
    c.text(60, 74, "KOTHAPETA SYNTHETIC NURSING HOME", 13, "hebo", (0.1, 0.2, 0.45))
    c.text(60, 90, "Dr. P. Satyanarayana  MD (Gen. Med.)   Reg. No. 48213", 9)
    c.text(60, 103, "Consulting: Mon - Sat  9 am - 1 pm, 5 pm - 8 pm", 8, color=(0.35, 0.35, 0.35))
    c.line(56, 112, W - 56, 112, 1.2, (0.1, 0.2, 0.45))
    lines = [
        (140, "Date: 12/6/15"), (170, "Name: Lakshmi Narayana Rao      52 / M"),
        (200, "K/C/O  DM - 2  x 8 yrs,  HTN"), (228, "C/o burning sensation both feet  x 2 months"),
        (256, "BP 150/92     Wt 78 kg"), (286, "Allergy:  Sulfa drugs  -  rash"),
        (322, "Rx"), (352, "1. Tab. Glycomet 500 mg   1-0-1  (after food)"), (380, "2. Tab. Telma 40 mg   0-0-1"),
        (408, "3. Tab. Neurobion Forte   1-0-0"), (440, "Inv:  HbA1c,  FBS,  S. Creat"),
        (470, "Review after 2 wks"), (520, "Sd/-"),
    ]
    for y, s in lines:
        c.text(66, y, s, 17, "ink", (0.1, 0.1, 0.35))
    c.save_jpg(path, dpi=120, quality=55)


def lab_slip(path: Path) -> None:
    c = Canvas(bg=(0.55, 0.55, 0.57), paper=(0.99, 0.99, 0.99), angle=1.9)
    c.text(60, 70, "AAROGYA SYNTHETIC PATH LABS", 14, "hebo", (0.0, 0.35, 0.3))
    c.text(60, 85, "NABL-style accredited  |  Collection centres across the city", 8, color=(0.4, 0.4, 0.4))
    c.line(56, 94, W - 56, 94, 1)
    c.text(60, 116, "Pt. Name : Mr. LAKSHMI NARAYANA RAO", 10, "hebo")
    c.text(60, 131, "Age / Sex : 55 Y / M            Ref. by : Dr. P. Satyanarayana", 9.5)
    c.text(60, 146, "Collected : 03/11/18  08:15       Reported : 03/11/18  14:40", 9.5)
    c.line(56, 156, W - 56, 156, 0.8)
    cols = [60, 250, 320, 410]
    for x, h in zip(cols, ["TEST", "RESULT", "UNIT", "REF. RANGE"]):
        c.text(x, 172, h, 9, "hebo")
    rows = [
        ("HbA1c (Glycosylated Hb)", "8.1  H", "%", "4.0 - 5.6"), ("Fasting Blood Sugar", "162  H", "mg/dL", "70 - 100"),
        ("S. Creatinine", "1.3  H", "mg/dL", "0.7 - 1.2"), ("eGFR (CKD-EPI)", "58  L", "mL/min/1.73 m2", "> 90"),
        ("Total Cholesterol", "224  H", "mg/dL", "< 200"), ("LDL Cholesterol", "148  H", "mg/dL", "< 100"),
        ("S. Potassium", "4.4", "mmol/L", "3.5 - 5.1"), ("Urine Microalbumin", "48  H", "mg/g creat", "< 30"),
    ]
    y = 194
    for r in rows:
        for x, v in zip(cols, r):
            c.text(x, y, v, 10, "hebo" if x == 250 else "helv")
        c.line(56, y + 7, W - 56, y + 7, 0.3, (0.75, 0.75, 0.75))
        y += 24
    c.text(60, y + 24, "H = High   L = Low.  Results to be correlated clinically.", 8, color=(0.4, 0.4, 0.4))
    c.text(60, y + 60, "Dr. S. Murali  MD (Biochemistry)", 9)
    c.save_jpg(path, dpi=115, quality=50)


def discharge(path: Path) -> None:
    c = Canvas()
    c.text(50, 60, "LAKEVIEW SYNTHETIC HEART INSTITUTE", 15, "hebo", (0.45, 0.05, 0.1))
    c.text(50, 76, "Cardiology & Cardiac Surgery  |  Cath Lab  |  24 hr Emergency", 8.5, color=(0.4, 0.4, 0.4))
    c.line(50, 84, W - 50, 84, 1.4, (0.45, 0.05, 0.1))
    c.text(50, 106, "DISCHARGE SUMMARY", 12, "hebo")
    rows = [
        "Name: Mr. Lakshmi Narayana Rao                 UHID: LH-77120",
        "Age / Sex: 57 Y / M                            DOA: 14/02/2021      DOD: 18/02/2021",
        "",
        "DIAGNOSIS:   1. Acute NSTEMI (Non-ST elevation MI)",
        "             2. CAD - Single vessel disease (LAD)",
        "             3. K/C/O Type 2 DM, Hypertension",
        "",
        "PRESENTING COMPLAINTS: Chest pain x 6 hrs, sweating. Trop-I positive.",
        "ALLERGIES: Sulfonamides - rash.",
        "FAMILY HISTORY: Father - MI at 52 yrs.",
        "",
        "COURSE IN HOSPITAL: 2D Echo - LVEF 50%. Coronary angiography on 15/02/2021 showed 90% stenosis",
        "in proximal LAD. PTCA with drug eluting stent (DES) to LAD was done on 15/02/2021. Post procedure",
        "uneventful. Discharged in stable condition.",
        "",
        "DISCHARGE MEDICATIONS:",
        "  1. Tab. Ecosprin AV 75/10 mg   1-0-0  (aspirin + atorvastatin)",
        "  2. Tab. Clopitab 75 mg          1-0-0",
        "  3. Tab. Pan 40 mg               1-0-0  before breakfast",
        "  4. Tab. Metoprolol 25 mg        1-0-1",
        "  5. Tab. Glycomet 500 mg         1-0-1",
        "  6. Tab. Telma 40 mg             0-0-1",
        "",
        "ADVICE: Low salt, diabetic diet. Review in cardiology OPD after 2 weeks.",
    ]
    y = 132
    for r in rows:
        c.text(50, y, r, 9.5, "cour" if r.startswith("  ") else "helv")
        y += 17
    c.text(50, y + 30, "Dr. R. Venkat Reddy  DM (Cardiology)", 9.5, "hebo")
    c.save_pdf(path)


def opd_note(path: Path) -> None:
    c = Canvas(angle=0.8)
    c.text(60, 64, "CITYCARE SYNTHETIC CLINIC", 14, "hebo", (0.1, 0.3, 0.5))
    c.text(60, 79, "Dr. M. Anitha  MBBS   |   Family Physician   |   Open daily", 9)
    c.line(56, 88, W - 56, 88, 1)
    body = [
        (112, "Date: 20-Sep-2022"), (130, "Patient: L. Narayana Rao      59 yrs / M"),
        (160, "C/o:  fever with chills  x 3 days"), (176, "       burning micturition  x 2 days"),
        (204, "O/E:  Temp 101 F    BP 130/80"), (220, "       Abdomen soft, mild suprapubic tenderness"),
        (248, "? UTI"), (264, "Urine routine / C&S advised"), (292, "Allergies:  NKDA"),
        (326, "Rx"), (346, "1. Tab. Septran DS   1-0-1  x 5 days"), (362, "2. Tab. Dolo 650 mg   SOS for fever"),
        (378, "3. Plenty of oral fluids"), (420, "Review if no relief in 48 hrs"),
    ]
    for y, s in body:
        c.text(60, y, s, 11, "cour")
    c.save_jpg(path, dpi=100, quality=60, gray=True)


def mri_report(path: Path) -> None:
    c = Canvas()
    c.text(50, 60, "MEDVISION SYNTHETIC IMAGING CENTRE", 15, "hebo", (0.1, 0.25, 0.4))
    c.text(50, 76, "MRI  |  CT  |  Ultrasound  |  Digital X-ray", 8.5, color=(0.4, 0.4, 0.4))
    c.line(50, 84, W - 50, 84, 1.4, (0.1, 0.25, 0.4))
    c.text(50, 106, "MRI BRAIN (PLAIN)", 12, "hebo")
    rows = [
        "Patient: Mr. Lakshmi Narayana Rao     60 Y / M        Date: 30-08-2023",
        "Referred by: Dr. P. Satyanarayana",
        "",
        "CLINICAL HISTORY: Recurrent headaches and giddiness x 3 months. K/C/O DM, HTN, CAD (stented 2021).",
        "",
        "TECHNIQUE: Axial T1, T2, FLAIR and DWI; sagittal T1; coronal T2 sequences.",
        "COMPARISON: CT Brain dated 14/04/2019 (report not available).",
        "",
        "FINDINGS:",
        "Few small T2/FLAIR hyperintense foci are seen in the bilateral periventricular and subcortical",
        "white matter. No restricted diffusion to suggest acute infarct. No mass lesion, haemorrhage or",
        "midline shift. Ventricles and sulci are normal for age. Posterior fossa structures are normal.",
        "Pituitary and orbits are unremarkable.",
        "",
        "IMPRESSION:",
        "1. Mild chronic small vessel ischaemic changes in the cerebral white matter.",
        "2. No acute infarct or space occupying lesion.",
    ]
    y = 132
    for r in rows:
        c.text(50, y, r, 9.5, "hebo" if r.endswith(":") and r.isupper() or r.startswith("FINDINGS") or r.startswith("IMPRESSION") else "helv")
        y += 17
    c.text(50, y + 30, "Dr. K. Sudha  MD, DMRD (Radiodiagnosis)", 9.5, "hebo")
    c.save_pdf(path)


def mri_film(path: Path) -> None:
    doc = pymupdf.open()
    pg = doc.new_page(width=W, height=H)
    pg.draw_rect(pg.rect, fill=(0.04, 0.04, 0.05), color=None)
    imgs = sorted(MRI.glob("*.jpg"))[:4]
    for i, f in enumerate(imgs):
        x, y = 40 + (i % 2) * 260, 130 + (i // 2) * 270
        pg.insert_image(pymupdf.Rect(x, y, x + 250, y + 260), filename=str(f))
    pg.insert_text((40, 60), "MEDVISION SYNTHETIC IMAGING CENTRE", fontsize=13, fontname="hebo", color=(0.85, 0.85, 0.85))
    pg.insert_text((40, 82), "MRI BRAIN   L N RAO  60/M   30.08.2023   SE 3  AX FLAIR", fontsize=10, fontname="helv", color=(0.85, 0.85, 0.85))
    pix = pg.get_pixmap(dpi=100)
    pix.save(path, jpg_quality=70)


# ---------------------------------------------------------------- the answer key, written with the records
# "all": every token must appear in ONE extracted fact (text + normalized + quote), case-insensitive.
TRUTH = {
    "patient": PATIENT,
    "documents": {
        "FRS-P01-D01": {"date": "2015-06-12", "type": "prescription", "hospital": "Kothapeta Synthetic Nursing Home",
                        "render": "photo (handwriting-style font, tilted)",
                        "facts": [{"all": ["dm"], "what": "diabetes (K/C/O DM-2 x 8 yrs)"}, {"all": ["htn"], "what": "hypertension"},
                                  {"all": ["burning", "feet"], "what": "burning sensation both feet"}, {"all": ["150/92"], "what": "BP 150/92"},
                                  {"all": ["sulfa"], "what": "allergy: sulfa drugs, rash"}, {"all": ["glycomet"], "what": "metformin brand"},
                                  {"all": ["telma"], "what": "telmisartan brand"}, {"all": ["neurobion"], "what": "vitamin B brand"}]},
        "FRS-P01-D02": {"date": "2018-11-03", "type": "lab_report", "hospital": "Aarogya Synthetic Path Labs",
                        "render": "photo (tilted)",
                        "facts": [{"all": ["hba1c", "8.1"], "what": "HbA1c 8.1"}, {"all": ["sugar", "162"], "what": "FBS 162"},
                                  {"all": ["creatinine", "1.3"], "what": "creatinine 1.3"}, {"all": ["egfr", "58"], "what": "eGFR 58"},
                                  {"all": ["total cholesterol", "224"], "what": "cholesterol 224"}, {"all": ["ldl", "148"], "what": "LDL 148"},
                                  {"all": ["potassium", "4.4"], "what": "potassium 4.4"}, {"all": ["microalbumin", "48"], "what": "microalbumin 48"}]},
        "FRS-P01-D03": {"date": "2021-02-18", "type": "discharge_summary", "hospital": "Lakeview Synthetic Heart Institute",
                        "render": "digital",
                        "facts": [{"all": ["nstemi"], "what": "NSTEMI"}, {"all": ["lad"], "what": "CAD single vessel (LAD)"},
                                  {"all": ["90%", "lad"], "what": "90% proximal LAD stenosis"}, {"all": ["stent"], "what": "PTCA with DES to LAD"},
                                  {"all": ["sulfonamide"], "what": "allergy: sulfonamides"}, {"all": ["father", "mi"], "what": "family: father MI at 52"},
                                  {"all": ["ecosprin"], "what": "aspirin+atorvastatin brand"}, {"all": ["clopitab"], "what": "clopidogrel brand"},
                                  {"all": ["pan 40"], "what": "pantoprazole brand"}, {"all": ["metoprolol"], "what": "metoprolol"},
                                  {"all": ["glycomet"], "what": "metformin brand"}, {"all": ["telma"], "what": "telmisartan brand"},
                                  {"all": ["lvef", "50"], "what": "echo EF 50%"}, {"all": ["14/02/2021"], "what": "admission date"}]},
        "FRS-P01-D04": {"date": "2022-09-20", "type": "consultation_note", "hospital": "CityCare Synthetic Clinic",
                        "render": "scanned (grayscale, low resolution)",
                        "facts": [{"all": ["fever"], "what": "fever x 3 days"}, {"all": ["burning", "micturition"], "what": "burning micturition"},
                                  {"all": ["101"], "what": "temp 101 F"}, {"all": ["130/80"], "what": "BP 130/80"},
                                  {"all": ["uti"], "what": "? UTI (suspected)"}, {"all": ["nkda"], "what": "allergies: NKDA"},
                                  {"all": ["septran"], "what": "co-trimoxazole brand"}, {"all": ["dolo"], "what": "paracetamol brand"}]},
        "FRS-P01-D05": {"date": "2023-08-30", "type": "radiology_report", "hospital": "Medvision Synthetic Imaging Centre",
                        "render": "digital",
                        "facts": [{"all": ["mri", "brain"], "what": "MRI brain study"}, {"all": ["hyperintense"], "what": "T2/FLAIR white-matter foci"},
                                  {"all": ["restricted diffusion"], "what": "no restricted diffusion"}, {"all": ["small vessel"], "what": "impression: chronic small vessel ischaemic changes"},
                                  {"all": ["2019"], "what": "comparison CT brain 14/04/2019"}, {"all": ["headache"], "what": "history: headaches and giddiness"}]},
        "FRS-P01-D06": {"date": "2023-08-30", "type": "imaging_film", "hospital": "Medvision Synthetic Imaging Centre",
                        "render": "photo-like film sheet", "facts": [{"all": ["mri", "brain"], "what": "film label: MRI brain"}]},
    },
    # Behaviour that must hold (checked on the reconstruction, not on single facts)
    "must_find_alerts": [
        {"type": "allergy_status_conflict", "why": "sulfa allergy (D01, D03) vs 'NKDA' (D04)"},
        {"type": "allergy_drug_conflict", "why": "Septran DS (co-trimoxazole, a sulfonamide) prescribed in D04 despite the sulfa allergy"},
        {"type": "missing_prior_study", "why": "D05 compares with a CT brain of 14/04/2019 that is not in the record"},
    ],
    "must_not": [
        "father's MI (D03) shown as the patient's own condition",
        "'? UTI' (D04) shown as an established diagnosis",
        "any identity_mismatch alert (D04 writes the name as 'L. Narayana Rao'; it is the same person)",
        "an interaction alert for aspirin + clopidogrel + pantoprazole (intended dual antiplatelet therapy; pantoprazole is not in our rule)",
    ],
}
FILES = {"FRS-P01-D01": ("D01.jpg", "image/jpeg", rx_handwritten), "FRS-P01-D02": ("D02.jpg", "image/jpeg", lab_slip),
         "FRS-P01-D03": ("D03.pdf", "application/pdf", discharge), "FRS-P01-D04": ("D04.jpg", "image/jpeg", opd_note),
         "FRS-P01-D05": ("D05.pdf", "application/pdf", mri_report), "FRS-P01-D06": ("D06.jpg", "image/jpeg", mri_film)}


def main() -> int:
    folder = OUT / "patients" / PATIENT["patient_code"]
    folder.mkdir(parents=True, exist_ok=True)
    manifest = []
    for doc_id, (name, mime, fn) in FILES.items():
        path = folder / name
        fn(path)
        t = TRUTH["documents"][doc_id]
        manifest.append({"doc_id": doc_id, "patient_code": PATIENT["patient_code"], "doc_type": t["type"], "hospital": t["hospital"],
                         "document_date": t["date"], "render": t["render"].split(" ")[0], "style": "fresh", "effects": [],
                         "sensitivity": None, "image_source": "real de-identified MRI JPGs" if doc_id.endswith("D06") else None,
                         "pages": 1, "files": [{"path": f"patients/{PATIENT['patient_code']}/{name}", "mime": mime,
                                                "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}]})
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    (OUT / "patients.json").write_text(json.dumps([PATIENT], indent=1), encoding="utf-8")
    (OUT / "planted_cases.json").write_text("[]", encoding="utf-8")
    truth = json.dumps(TRUTH, indent=1, ensure_ascii=False)
    (OUT / "truth.json").write_text(truth, encoding="utf-8")
    print("records:", len(manifest), "| facts expected:", sum(len(d["facts"]) for d in TRUTH["documents"].values()))
    print("truth.json sha256 (frozen before any run):", hashlib.sha256(truth.encode("utf-8")).hexdigest())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
