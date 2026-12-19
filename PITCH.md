# CLINEXUS: Ten years of history in five minutes

EPOCH ZERO, PS 2.1. Prototype on synthetic data. Decision support only: it never diagnoses, prescribes or decides.

## 1. The problem
A patient arrives with prescriptions, lab slips, scans and discharge papers from many hospitals. The doctor has minutes.
Records disagree (penicillin allergy vs "NKDA"), dates are missing, scans are unclear, some records are sensitive, and
the same test gets repeated because nobody saw the earlier one.

## 2. What CLINEXUS does
Reads every document, builds **one timeline where every line links to the page and quote it came from**, and raises
flags (allergy conflicts, interactions, repeated tests, missing or unclear data) for a person to review.

## 3. Technologies, and why each one
| Layer | Technology | Why |
|---|---|---|
| Reading documents | PyMuPDF (text layer), LiteParse + OCRia-nano (CPU ONNX OCR) | Digital PDFs read exactly; scans and photos by OCR. No GPU needed. |
| Understanding | Gemini (REST), model with fallback model | Turns messy text into structured facts. It only **proposes**; it never has the last word. |
| Trust layer | Quote verification (exact, then fuzzy with number and negation guards) | A fact is kept only if its quote really exists on the page. |
| Reconstruction | Our own deterministic Python engine | Same input, same output. Rules can be read, tested and explained. |
| Safety rules | Concept dictionary (~110 concepts, Indian brand names) + class-based interaction rules | Auditable, not a black box. |
| Roles and privacy | Role views filtered **before** any model call, signed 15-minute unlock grants, hash-chained access log | Restricted records never reach the answering model for roles that cannot see them. |
| Q&A and summary | Gemini over the role-filtered facts, then sentence validation | Every sentence must cite real facts; numbers must appear in them; advice wording is blocked. |
| API | FastAPI + Pydantic | Typed, testable. |
| UI | React 19 + TypeScript + Vite | Landing, role workspaces, evidence viewer, accuracy page, access log. |
| Reports | PyMuPDF Story (HTML to PDF) | One-click PDF history report. |
| Quality | 161 automated tests | |

## 4. The flow
```
 PDF / photo / scan            (many hospitals, 2016 to 2025)
        |
   [1] READ        text layer if present, else OCR, page by page
        |
   [2] EXTRACT     Gemini proposes facts as structured JSON, each with a quote and page
        |
   [3] VERIFY      keep a fact only if its quote is found on the page
        |           (rejected statements are counted and shown, never used)
        |
   [4] RECONSTRUCT deterministic engine (section 5)
        |
   [5] ROLE VIEW   hide what this role may not see, BEFORE anything is shown or sent to a model
        |
   [6] PRESENT     timeline, alerts, 5-minute summary, ask-the-record, PDF, message drafts
        |           every line -> page image with the quote highlighted
```

## 5. The reconstruction engine
Input: verified facts from all documents of one patient. Output: timeline, lists, alerts. No model is called here.

1. **Normalise** terms with the concept dictionary: "HTN", "high blood pressure", "Telma" map to one concept.
   Terms we cannot map stay visible as "unmapped", with their source.
2. **Merge** repeats: the same medicine seen in three hospitals becomes one line with three sources.
3. **Order by date**, and handle the awkward cases openly: partial dates, undated documents, document date vs event date.
4. **Respect meaning**: family history is not the patient's condition, "? UTI" stays "suspected", "rule out" stays a request, a stopped medicine stays stopped.
5. **Run rules**, each alert carrying its sources and a reason:
   - allergy vs "no known allergies"; allergy vs a prescribed drug of the same class
   - drug interactions by class (6 rules, e.g. clopidogrel with omeprazole-type PPIs)
   - repeated tests; imaging size increase; missing prior study named in a report
   - unclear entries; undated or partly dated documents; low-quality scans
   - identity checks (name variant, initials, different person); scans filed under the wrong label
   - documents containing instructions aimed at the AI (flagged, not obeyed)
6. **Never decide.** Alerts say "records show", never "do this".

## 6. How the pitch should handle trust
- Every claim opens the original page with the quote highlighted.
- Rejected statements are shown, not hidden.
- "No alert" is not "safe": the dictionary is limited.
- Restricted records stay locked until a doctor or nurse gives a reason; every use is logged.

## 7. Measured results (say the scope each time)
| Test | Result |
|---|---|
| Our own set: 237 documents, 20 patients, 7+ hospitals, old, skewed and photographed | Problems we planted found: 56 of 56. Facts recovered: 1,247 of 1,385 (90%). |
| Fresh records written separately (6 documents, new layouts and brand names), first run | Facts 36 of 45 (80%), expected alerts 0 of 3, one false critical alert. |
| Same fresh records after we fixed what they exposed | 45 of 45, 3 of 3. Not an unseen score. |
| Worst photos and scans | 2/55 and 4/54 characters read in the worst cases. We say so. |

Fixes the fresh test forced: HTML table OCR, sulfonamide and Indian brand names, initials in names, 3-letter abbreviations.

## 8. Limits to state before a judge asks
- Roles are chosen on screen, not verified (no real sign-in). Production would tie roles to hospital identity.
- Access log detects edits, not deletion of the end of the file.
- Dictionary has ~110 concepts; unmapped items get no alerts.
- Handwriting is untested on real handwriting.
- Synthetic data only; uploaded text goes to Gemini, so real patient data would need a private deployment and consent.
- Doctor view hides restricted records, and their safety checks, until unlocked.

## 9. Why it is different
Not "chat with your records". The record is rebuilt by rules a doctor can read, every line is checkable against the page,
the model is boxed in by verification, and privacy is applied before the model, not after.
