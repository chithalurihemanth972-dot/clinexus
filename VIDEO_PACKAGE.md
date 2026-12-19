# CLINEXUS: 180-second technology video package

Every number below comes from our own runs on synthetic data, with its scope stated. Nothing here is a clinical-outcome claim.

## 0. Claims ledger (what the video may say)

| Say it | Evidence | Scope to state |
|---|---|---|
| Reads digital PDFs, scans and photos | PyMuPDF text layer; LiteParse + OCRia-nano OCR | Digital 379/379 and scanned 146/146 quotes read; worst photos poor (2/55, 4/54). Do not say "reads everything". |
| Facts are kept only if their quote is on the page | `quote_verification.py`; 1,462 accepted, 31 rejected | Our 237-document synthetic set |
| 56 of 56 planted problems found | `reconstruct.py` scorecard | Problems **we planted** in **our** set |
| 1,247 of 1,385 facts recovered (90%) | `build_accuracy.py` | Our set |
| Fresh records, first run 80% facts, 0 of 3 alerts, then fixed | `devtools/fresh_set.py` | One patient, written by us. Fixed version is not an unseen score. |
| Roles are filtered before any model call | `role_view` + `ask` flow | Roles are chosen on screen, not verified (no sign-in) |
| Restricted records need a logged reason; log is hash-chained | `access.py` | Detects edits, not deletion of the file end |
| A document is added and read in about 10 seconds | Live test | One note, depends on model quota |
| 167 automated tests | pytest | |
| Alerts: allergy conflicts, 6 drug-interaction rules, repeated tests, imaging growth, missing prior study, unclear or undated entries, identity checks, hidden instructions in documents | `reconstruction.py` (15 alert types) | Dictionary of about 110 concepts: no alert is not the same as safe |

**Do not say:** diagnoses, 100% accurate, real-time hospital integration, real handwriting works, WhatsApp, cloud-hosted (deployment is in progress, say "built for" only after it is live), database (the demo uses files; the Supabase design is not applied), faster than doctors, any time-saved percentage (a timed comparison was not run).

## 1. Scene plan, narration and timestamps (about 425 words, calm and confident)

| Time | Scene | Narration |
|---|---|---|
| 0:00–0:15 | 1 Problem | "Ten years of a patient's history lives on paper, across seven hospitals. One page says penicillin allergy. Years later, another hospital prescribes amoxicillin. The doctor has five minutes. This is CLINEXUS." |
| 0:15–0:45 | 2 Approach | "CLINEXUS reads every document: prescriptions, lab slips, scans, even photos. A language model proposes facts, each with an exact quote. We check every quote against the page; if it is not there, the fact is discarded. Verified facts flow into our own reconstruction engine, which builds one timeline, raises safety flags, and links every line back to the original page. The decision always stays with the doctor." |
| 0:45–1:20 | 3 Technologies | "The reader uses PyMuPDF for digital files and LiteParse with an OCR model for scans, running on a CPU. Gemini extracts structured facts, but only as a proposal. FastAPI and Pydantic enforce typed contracts. The engine is plain Python rules, so results are repeatable and explainable. A React and TypeScript interface shows the timeline, the evidence page, and role-specific views. Security is built in: roles are filtered before any model call, restricted records unlock with a signed, time-limited grant, and every access is written to a hash-chained log." |
| 1:20–1:50 | 4 Difference | "AI chart summaries already exist, and some cite sources. Our difference is the trust path. The model never has the last word: quotes are verified, the reasoning is deterministic rules a doctor can read, and privacy is applied before the model, not after. Where records disagree, we show both, with sources, instead of picking one." |
| 1:50–2:25 | 5 Innovation | "Here is the key idea. Extraction is probabilistic, so we box it in. Quote verification rejected thirty-one unsupported statements in our test set. Class-based rules catch things like a sulfa allergy against Septran, even across brand names. On records we wrote separately, our first run recovered eighty percent of facts and missed the alerts. We fixed the gaps it exposed, and we report both numbers." |
| 2:25–2:50 | 6 Impact | "Today, on synthetic data, it found all fifty-six problems we planted and recovered ninety percent of facts. Who benefits: doctors facing fragmented records, nurses checking medicines, patients asking about their own history. What is next: real handwriting, hospital identity sign-in, and measured time savings with clinicians." |
| 2:50–3:00 | 7 Close | "CLINEXUS. Ten years of history, checked, in five minutes." |

## 2. Scene-by-scene direction

**Scene 1 (0:00–0:15).** Dark navy. Hands slide ten years of paper (prescription, lab slip, scan) into a pile; seven hospital names (fictional, from the dataset) flick past. Cut to the real UI hero timeline: Penicillin V dot (2018) and Amoxicillin dot (2024) with an arc between them, copied from the landing hero. Title card: CLINEXUS. Sound: low pulse, paper sound, one soft chime on the arc.

**Scene 2 (0:15–0:45).** Animated pipeline, left to right: FILES, READ, EXTRACT, VERIFY, RECONSTRUCT, ROLE VIEW, PRESENT. A real page image enters; a highlighted quote lifts off it into a fact card; a second card with a made-up quote hits "quote not found" and dissolves (use a real rejected example from the data). Screen recording: click an alert, the original page opens with the quote highlighted.

**Scene 3 (0:45–1:20).** One animated architecture diagram (section 4). Each component lights up as narrated, with a one-line label: what it is, where it is used, why we chose it.

**Scene 4 (1:20–1:50).** Side-by-side (section 6). Keep wording neutral: "typical approach" is a description of the pattern, not a named product.

**Scene 5 (1:50–2:25).** Three visual beats: (a) VERIFY gate with counters 1,462 accepted and 31 rejected; (b) rule engine graph: allergy node "Sulfonamide" linked to a prescription node "Septran DS" through class "sulfonamide"; (c) a split card showing the fresh-record test: first run 36/45 facts and 0/3 alerts, then "bugs found and fixed", with the label "our records, one patient".

**Scene 6 (2:25–2:50).** Left column "Demonstrated" (green): 56/56 planted, 90% facts, 167 tests, about 10 s to add a document. Right column "Not yet measured" (grey): time saved, real handwriting, hospital sign-in. Role cards: Doctor, Nurse, Patient, Reception, Billing, each opening its own page.

**Scene 7 (2:50–3:00).** Logo, tagline, one line "We organise the evidence. The doctor decides." and team names (provide them).

## 3. AI video-generation prompts (use only for scenes 1 and 7; record real screens for 2, 5 and 6)

1. "Cinematic macro shot, dark navy desk, a stack of ten years of medical paper (a prescription, a lab slip, a film sheet) slowly fanning out under cool light; shallow depth of field; no readable real names or logos; subtle paper sound; 16:9, 4K."
2. "Abstract timeline of glowing dots on a dark navy background, two dots (a magenta one on the left, a red one on the right) connected by a thin arc that draws itself; clean, flat, minimal; no robots, no circuit boards."
7. "Dark navy gradient, the word CLINEXUS appears as a thin line that draws a heartbeat then forms the wordmark; slow push-in; premium product-launch feel."

Avoid in all prompts: robots, brains, glowing circuits, humanoid faces, stethoscopes on keyboards, any real patient imagery.

## 4. Architecture animation (Scene 3)

Layout, left to right, each box fades in with its beat:
1. **Documents** (PDF, JPG, PNG) feed **Reader**: PyMuPDF (text layer), LiteParse + OCRia-nano (CPU OCR).
2. **Extractor**: Gemini, structured JSON, each fact with quote and page. Badge: "proposes only".
3. **Verifier**: quote must exist on the page; numbers and negations must match. Badge: "rejects what it cannot find".
4. **Reconstruction engine** (Python, deterministic): concept dictionary, merge, date order, 15 alert types. Badge: "rules, not a model".
5. **Role filter** then **API** (FastAPI, Pydantic) then **UI** (React 19, TypeScript, Vite).
6. Side lane: **Access control**: signed 15-minute unlock, hash-chained access log. A dotted line shows the role filter sits before the **Ask the record** model call.
7. Footer chip: "Synthetic data. Roles are a demonstration, not sign-in."

Label format for each component (4 lines max): name, where, why, role.

## 5. Technology visualisation (what and why)

- **PyMuPDF / OCR**: exact text for digital files, CPU-only OCR for scans, so no GPU is needed.
- **Gemini**: turns messy text into structured facts; boxed in by verification.
- **Reconstruction rules**: repeatable, auditable, testable; explains every alert.
- **FastAPI + Pydantic**: typed boundaries, tests (167).
- **React + TypeScript**: evidence viewer with highlighted quotes, role pages.
- **Security**: filter-before-model, signed grants, tamper-evident log.

## 6. Comparison visual (Scene 4)

| Typical pattern | CLINEXUS |
|---|---|
| Model writes the summary, user trusts it | Model proposes, every quote is verified or discarded |
| Conflicts are smoothed over | Conflicts shown side by side with sources |
| Privacy by hiding in the UI | Restricted records removed before any model call; unlock needs a logged reason |
| Works on clean digital records | Reads scans and photos, with measured weak spots stated |
| One view for everyone | Separate page per role |

Caption: "A pattern we designed against, not a claim about any product."

## 7. Impact visual (Scene 6)

Demonstrated (synthetic data): 56/56 planted problems, 1,247/1,385 facts, 31 unsupported statements rejected, about 10 s per added document, 167 tests.
Projected (not measured): fewer missed conflicts and repeated tests, time saved per consultation, handwriting and hospital sign-in. Label the right column "To be measured with clinicians".

## 8. Overlays and subtitles

Burn in English subtitles matching the narration. Lower-third labels: "Synthetic data", "Our own test set", "Planted by us", "Not yet measured". Keep every number on screen for at least 2 seconds.

## 9. Sound and editing

- Music: minimal ambient electronic, 70 to 80 BPM, no vocals, ducked 12 dB under narration; swell only at 0:00 and 2:50.
- SFX: soft paper, one chime for the arc, a short "reject" tick for each discarded fact, no whooshes on every cut.
- Cuts: match-cut on the highlighted quote (page to fact card); no spinning transitions; 0.3 s cross-dissolves.
- Colour: navy #0f2b2d, accent teal #0b7a75, warning red #c8402a, evidence yellow #f5d547.
- Export: 1920x1080 (4K if the screen recording allows), 30 fps, H.264, subtitles burned in plus an .srt.

## 10. Production order (about 2 hours)

1. Record the real UI (Doctor hero patient: summary, alert click, evidence highlight, unlock, Add documents) in 1080p.
2. Record narration; time it against the table (cut words, not speed).
3. Build the architecture and comparison scenes in any motion tool (the diagrams above are the storyboard).
4. Generate scenes 1 and 7 with an AI video tool using the prompts, 5 to 8 seconds each.
5. Assemble, add subtitles, check every number against the claims ledger.
