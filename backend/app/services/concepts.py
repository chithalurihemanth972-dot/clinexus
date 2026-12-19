"""Small concept dictionary: maps the many ways a term is written to one concept id.

Deterministic on purpose: the same wording always maps to the same concept, so alerts built on
concepts are explainable and testable. Unknown wording is returned as unmapped (never guessed).
Covers the demo dataset's vocabulary; a production system would use SNOMED CT, RxNorm and LOINC.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import get_close_matches


@dataclass(frozen=True)
class Concept:
    id: str
    display: str
    kind: str  # condition | symptom | drug | allergen | lab
    synonyms: tuple[str, ...]
    drug_classes: tuple[str, ...] = ()
    sensitive: str | None = None  # "hiv" | "mental_health"
    extra: dict = field(default_factory=dict, compare=False, hash=False)


def _c(id_: str, display: str, kind: str, *syn: str, classes: tuple[str, ...] = (), sensitive: str | None = None) -> Concept:
    return Concept(id_, display, kind, tuple(s.lower() for s in (display, *syn)), classes, sensitive)


CONCEPTS: tuple[Concept, ...] = (
    # conditions
    _c("DM2", "Diabetes mellitus type 2", "condition", "type 2 diabetes mellitus", "t2dm", "type ii diabetes mellitus",
       "diabetes", "dm", "dm2", "diabetes mellitus", "type 2 diabetes"),
    _c("DM1", "Diabetes mellitus type 1", "condition", "type 1 diabetes mellitus", "t1dm"),
    _c("PREDM", "Prediabetes", "condition", "pre-dm", "pre diabetes"),
    _c("HTN", "Hypertension", "condition", "essential hypertension", "htn", "high blood pressure"),
    _c("HLD", "Hyperlipidaemia", "condition", "hyperlipidemia", "dyslipidemia", "dyslipidaemia"),
    _c("ASTHMA", "Asthma", "condition", "bronchial asthma", "childhood asthma", "ba (bronchial asthma)"),
    _c("COPD", "COPD", "condition", "chronic obstructive pulmonary disease", "chronic obstructive bronchitis",
       "chronic bronchitis"),
    *(_c(f"CKD{n}", f"Chronic kidney disease stage {n}", "condition", f"ckd stage {n}", f"chronic kidney disease stage {r}",
         f"ckd {n}") for n, r in zip(range(1, 6), ("i", "ii", "iii", "iv", "v"))),
    _c("DRETINO", "Diabetic retinopathy", "condition", "nonproliferative diabetic retinopathy",
       "proliferative diabetic retinopathy", "diabetic retinopathy associated with type ii diabetes mellitus"),
    _c("DMACULA", "Diabetic macular oedema", "condition", "diabetic macular edema", "macular edema and retinopathy"),
    _c("DNEURO", "Diabetic neuropathy", "condition", "neuropathy due to type 2 diabetes mellitus"),
    _c("MICROALB", "Microalbuminuria", "condition"),
    _c("CAD", "Coronary artery disease", "condition", "coronary heart disease", "cad", "ischaemic heart disease"),
    _c("NSTEMI", "NSTEMI", "condition", "non-st elevation myocardial infarction", "acute coronary syndrome",
       "acute coronary syndrome (nstemi)", "myocardial infarction"),
    _c("HF", "Heart failure", "condition", "chronic congestive heart failure", "chf", "congestive heart failure"),
    _c("AF", "Atrial fibrillation", "condition", "af"),
    _c("PNEUMONIA", "Pneumonia", "condition", "right lower lobe pneumonia"),
    _c("DEPRESSION", "Depressive disorder", "condition", "moderate depressive episode", "depression",
       sensitive="mental_health"),
    _c("HIV", "HIV infection", "condition", "hiv", sensitive="hiv"),
    _c("APD", "Acid peptic disease", "condition", "gastritis", "peptic ulcer disease"),
    _c("PHARYNGITIS", "Acute pharyngitis", "condition", "pharyngitis"),
    _c("SEPSIS", "Sepsis", "condition"),
    _c("STROKE", "Stroke", "condition", "cerebrovascular accident"),
    _c("COVID19", "COVID-19", "condition", "covid"),
    _c("SINUSITIS", "Sinusitis", "condition", "viral sinusitis"),
    _c("PREGNANCY", "Pregnancy", "condition", "normal pregnancy"),
    _c("GLIOSIS", "White matter gliosis", "condition", "gliosis", "foci of gliosis"),
    _c("FATTYLIVER", "Fatty liver", "condition", "grade i fatty liver", "grade ii fatty liver"),
    _c("LUNGNODULE", "Pulmonary nodule", "condition", "lung nodule", "solitary pulmonary nodule"),
    _c("DISC", "Lumbar disc bulge", "condition", "disc bulge", "l4-l5 disc bulge"),
    *(_c(s.upper(), s.capitalize(), "symptom") for s in ("cough", "fever", "headache", "dizziness")),
    # drugs (classes drive allergy and interaction rules)
    _c("METFORMIN", "Metformin", "drug", "glycomet", "glucophage", classes=("biguanide",)),
    _c("GLIMEPIRIDE", "Glimepiride", "drug", classes=("sulfonylurea",)),
    _c("INSULIN", "Insulin", "drug", "insulin isophane", "insulin isophane human", "human isophane insulin",
       "insulin lispro", classes=("insulin",)),
    _c("AMLODIPINE", "Amlodipine", "drug", classes=("calcium_channel_blocker",)),
    _c("LISINOPRIL", "Lisinopril", "drug", classes=("ace_inhibitor",)),
    _c("ENALAPRIL", "Enalapril", "drug", classes=("ace_inhibitor",)),
    _c("TELMISARTAN", "Telmisartan", "drug", "telma", classes=("arb",)),
    _c("HCTZ", "Hydrochlorothiazide", "drug", classes=("thiazide",)),
    _c("SPIRONOLACTONE", "Spironolactone", "drug", classes=("potassium_sparing_diuretic",)),
    _c("ATENOLOL", "Atenolol", "drug", classes=("beta_blocker",)),
    _c("SIMVASTATIN", "Simvastatin", "drug", classes=("statin",)),
    _c("ATORVASTATIN", "Atorvastatin", "drug", classes=("statin",)),
    _c("ASPIRIN", "Aspirin", "drug", "acetylsalicylic acid", classes=("antiplatelet", "nsaid", "salicylate")),
    _c("CLOPIDOGREL", "Clopidogrel", "drug", "clopitab", "plavix", classes=("antiplatelet", "p2y12_inhibitor")),
    _c("WARFARIN", "Warfarin", "drug", classes=("anticoagulant",)),
    _c("OMEPRAZOLE", "Omeprazole", "drug", classes=("ppi", "cyp2c19_inhibitor")),
    _c("AMOXICILLIN", "Amoxicillin", "drug", "amoxycillin", classes=("penicillin", "beta_lactam")),
    _c("PENICILLINV", "Penicillin V", "drug", "penicillin", "phenoxymethylpenicillin", classes=("penicillin", "beta_lactam")),
    _c("CEFDINIR", "Cefdinir", "drug", classes=("cephalosporin", "beta_lactam")),
    _c("PARACETAMOL", "Paracetamol", "drug", "acetaminophen", "dolo"),
    _c("METOPROLOL", "Metoprolol", "drug", classes=("beta_blocker",)),
    _c("PANTOPRAZOLE", "Pantoprazole", "drug", "pan 40", classes=("ppi",)),
    _c("SULFONAMIDE", "Sulfonamide antibiotics", "drug", "sulfa", "sulfa drugs", "sulfonamides", "sulpha", "sulpha drugs",
       "sulfa antibiotics", classes=("sulfonamide",)),
    _c("COTRIMOXAZOLE", "Co-trimoxazole", "drug", "cotrimoxazole", "septran", "septran ds", "bactrim",
       "sulfamethoxazole/trimethoprim", "sulfamethoxazole-trimethoprim", "trimethoprim-sulfamethoxazole",
       classes=("sulfonamide", "antibiotic")),
    _c("SERTRALINE", "Sertraline", "drug", classes=("ssri",), sensitive="mental_health"),
    _c("TLD", "Tenofovir/Lamivudine/Dolutegravir", "drug", "tenofovir/lamivudine/dolutegravir", "tld",
       "tenofovir; lamivudine; dolutegravir", classes=("antiretroviral",), sensitive="hiv"),
    _c("FLUTICASONE", "Fluticasone", "drug", "fluticasone propionate", classes=("inhaled_corticosteroid",)),
    _c("ALBUTEROL", "Salbutamol", "drug", "albuterol", classes=("saba",)),
    _c("ANTACID", "Antacid", "drug"),
    # allergens that are not drugs
    _c("NKDA", "No known drug allergies", "allergen", "nkda", "nkda (no known drug allergies)", "no known drug allergy"),
    *(_c(f"ALG_{s.upper().replace(' ', '_')}", s.capitalize(), "allergen", *alts) for s, *alts in (
        ("mold", "mould"), ("eggs", "egg", "eggs (edible)"), ("shellfish",), ("latex",), ("animal dander", "dander"),
        ("tree pollen", "pollen"), ("house dust mite", "dust mite"), ("fish",), ("bee venom",), ("peanut", "peanuts"))),
    # labs
    _c("HBA1C", "HbA1c", "lab", "hemoglobin a1c", "haemoglobin a1c", "glycated hemoglobin", "glycated haemoglobin", "a1c"),
    _c("GLUCOSE", "Glucose", "lab", "fasting glucose", "glucose (fasting)", "glucose [mass/volume] in blood",
       "blood glucose", "fbs"),
    _c("CHOL", "Total cholesterol", "lab", "cholesterol", "cholesterol [mass/volume] in serum or plasma"),
    _c("LDL", "LDL cholesterol", "lab", "low density lipoprotein cholesterol", "low-density lipoprotein cholesterol",
       "ldl cholesterol [mass/volume] in serum or plasma"),
    _c("HDL", "HDL cholesterol", "lab", "high density lipoprotein cholesterol", "high-density lipoprotein cholesterol",
       "hdl cholesterol [mass/volume] in serum or plasma"),
    _c("TG", "Triglycerides", "lab", "triglyceride", "triglyceride [mass/volume] in serum or plasma"),
    _c("EGFR", "eGFR", "lab", "estimated glomerular filtration rate", "glomerular filtration rate/1.73 square meters predicted",
       "glomerular filtration rate/1.73 sq m.predicted"),
    _c("CREAT", "Creatinine", "lab", "serum creatinine"),
    _c("POTASSIUM", "Potassium", "lab", "serum potassium", "k+"),
    _c("HIVTEST", "HIV-1/2 antibody", "lab", "hiv-1/2 antibody", "hiv-1/2 antibody (elisa)", "hiv-1/2 western blot",
       "hiv test", sensitive="hiv"),
)

_BY_SYNONYM: dict[tuple[str, str], Concept] = {}
for _concept in CONCEPTS:
    for _s in _concept.synonyms:
        _BY_SYNONYM.setdefault((_concept.kind, _s), _concept)
_KIND_GROUPS = {"condition": ("condition", "symptom"), "drug": ("drug",), "allergen": ("allergen", "drug"), "lab": ("lab",)}

_STRIP = [re.compile(p) for p in (r"\[.*?\]", r"\(.*?\)", r"\b(tab|cap|inj|inh|syr)\.?\s", r"\b\d+(\.\d+)?\s*(mg|mcg|units?|ml|%)\b",
                                  r"\ballergy\b", r"\bknown case of\b", r"^[-•*\s]+")]


def clean_term(term: str) -> str:
    t = term.lower().replace("’", "'")
    for rx in _STRIP:
        t = rx.sub(" ", t)
    return " ".join(t.replace(",", " ").split()).strip(" .:-")


def lookup(kind: str, *terms: str | None) -> Concept | None:
    """kind: condition | drug | allergen | lab. Tries each term: exact synonym, cleaned synonym,
    longest synonym contained as whole words, then a close spelling match (>= 0.88)."""
    kinds = _KIND_GROUPS[kind]
    for term in (t for t in terms if t):
        for candidate in dict.fromkeys((term.lower().strip(), clean_term(term))):
            for k in kinds:
                if (k, candidate) in _BY_SYNONYM:
                    return _BY_SYNONYM[(k, candidate)]
    for term in (t for t in terms if t):
        cleaned = clean_term(term)
        contained = [(len(s), c) for (k, s), c in _BY_SYNONYM.items()
                     if k in kinds and len(s) >= 4 and re.search(rf"(^|\W){re.escape(s)}(\W|$)", cleaned)]
        if contained:
            return max(contained, key=lambda x: x[0])[1]
        pool = [s for (k, s) in _BY_SYNONYM if k in kinds]
        close = get_close_matches(cleaned, pool, n=1, cutoff=0.88)
        if close:
            return next(c for (k, s), c in _BY_SYNONYM.items() if k in kinds and s == close[0])
    return None


# Interaction rules on drug classes (or concept ids). Severity: high | medium.
INTERACTIONS: tuple[tuple[str, str, str, str], ...] = (
    ("p2y12_inhibitor", "cyp2c19_inhibitor", "high",
     "Omeprazole-type PPIs can reduce clopidogrel's antiplatelet effect (CYP2C19)."),
    ("anticoagulant", "antiplatelet", "high", "Anticoagulant with antiplatelet: increased bleeding risk."),
    ("anticoagulant", "nsaid", "high", "Anticoagulant with NSAID: increased bleeding risk."),
    ("ace_inhibitor", "potassium_sparing_diuretic", "high", "ACE inhibitor with potassium-sparing diuretic: hyperkalaemia risk."),
    ("arb", "potassium_sparing_diuretic", "high", "ARB with potassium-sparing diuretic: hyperkalaemia risk."),
    ("ssri", "antiplatelet", "medium", "SSRI with antiplatelet: increased bleeding risk."),
)
