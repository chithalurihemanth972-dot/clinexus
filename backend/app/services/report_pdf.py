"""Render a patient's reconstructed history as a printable PDF ("Ten Years of History" report).

Input is the reconstruction result (optionally already filtered by ``PatientReconstruction.role_view``).
Every row cites its sources as document id + page; the appendix maps each document id to its
hospital, date and type, so any line can be traced back. Uses PyMuPDF's Story (HTML/CSS) layout.
"""

from __future__ import annotations

import html
from datetime import date
from pathlib import Path

import pymupdf

PAGE = pymupdf.paper_rect("a4")
MARGIN = 36
SEV = {"critical": ("#b42318", "#fef3f2", "CRITICAL"), "high": ("#c4320a", "#fff6ed", "HIGH"),
       "medium": ("#b54708", "#fffaeb", "REVIEW"), "info": ("#475467", "#f9fafb", "INFO")}
DOC_TYPES = {"consultation_note": "Consultation", "follow_up_note": "Follow-up", "prescription": "Prescription",
             "lab_report": "Lab report", "discharge_summary": "Discharge summary", "radiology_report": "Radiology report",
             "imaging_film": "Imaging film"}

CSS = """
* { font-family: sans-serif; }
body { font-size: 9pt; color: #101828; }
h1 { font-size: 17pt; color: #0b3b75; margin: 0 0 2pt 0; }
h2 { font-size: 11.5pt; color: #0b3b75; margin: 12pt 0 4pt 0; border-bottom: 1px solid #d0d5dd; padding-bottom: 2pt; }
.sub { color: #475467; font-size: 8.5pt; margin: 0; }
.banner { background-color: #eef4ff; color: #3538cd; font-size: 7.5pt; padding: 3pt 6pt; margin: 6pt 0; }
.restricted { background-color: #f4f3ff; color: #5925dc; font-size: 8pt; padding: 3pt 6pt; margin: 4pt 0; }
table { width: 100%; border-collapse: collapse; margin: 2pt 0; }
th { background-color: #f2f4f7; color: #344054; font-size: 8pt; text-align: left; padding: 3pt 4pt; border-bottom: 1px solid #d0d5dd; }
td { font-size: 8.5pt; padding: 3pt 4pt; border-bottom: 1px solid #eaecf0; vertical-align: top; }
.src { color: #667085; font-size: 7.5pt; }
.stats td { border: none; font-size: 9pt; padding: 1pt 10pt 1pt 0; }
.alert { margin: 0 0 5pt 0; padding: 4pt 6pt; }
.atitle { font-weight: bold; font-size: 9.5pt; }
.adetail { font-size: 8.5pt; color: #344054; }
.tag { font-weight: bold; font-size: 7pt; }
.muted { color: #667085; }
"""


def _e(value: object) -> str:
    return html.escape("" if value is None else str(value))


def _cite(sources: list[dict], limit: int = 4) -> str:
    seen, parts = set(), []
    for s in sources:
        key = (s["doc_id"], s["page"])
        if key in seen:
            continue
        seen.add(key)
        parts.append(f"{s['doc_id'].split('-')[-1]} p{s['page']}")
    more = f" +{len(parts) - limit}" if len(parts) > limit else ""
    return f'<span class="src">{_e(", ".join(parts[:limit]))}{_e(more)}</span>'


def _age(birth: str, on: str | None) -> str:
    b = date.fromisoformat(birth)
    o = date.fromisoformat(on[:10]) if on and len(on) >= 10 else date.today()
    return str(o.year - b.year - ((o.month, o.day) < (b.month, b.day)))


def _alerts_html(alerts: list[dict]) -> str:
    shown = [a for a in alerts if a["severity"] != "info"]
    info = [a for a in alerts if a["severity"] == "info"]
    if not shown and not info:
        return '<p class="muted">No alerts.</p>'
    out = []
    for a in shown:
        color, bg, label = SEV[a["severity"]]
        srcs = "; ".join(f"{s['doc_id'].split('-')[-1]} p{s['page']} · {s['hospital']} · {s['date'] or 'undated'}"
                         for s in a["sources"][:4])
        more = f" (+{len(a['sources']) - 4} more)" if len(a["sources"]) > 4 else ""
        out.append(f'<div class="alert" style="background-color:{bg}; border-left: 3pt solid {color};">'
                   f'<span class="tag" style="color:{color}">{label}</span> '
                   f'<span class="atitle">{_e(a["title"])}</span><br/>'
                   f'<span class="adetail">{_e(a["detail"])}</span><br/>'
                   f'<span class="src">Sources: {_e(srcs + more)}</span></div>')
    if info:
        kinds: dict[str, int] = {}
        for a in info:
            kinds[a["title"]] = kinds.get(a["title"], 0) + 1
        out.append('<p class="src">Also noted: ' + _e("; ".join(f"{k} ({v})" for k, v in kinds.items())) + "</p>")
    return "".join(out)


def _table(headers: list[str], rows: list[list[str]], widths: list[int] | None = None) -> str:
    if not rows:
        return '<p class="muted">None recorded.</p>'
    w = widths or [0] * len(headers)
    head = "".join(("<th style='width:%d%%'>" % x if x else "<th>") + f"{_e(h)}</th>" for h, x in zip(headers, w))
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><tr>{head}</tr>{body}</table>"


def build_html(result: dict, role: str) -> str:
    p, tl, docs = result["patient"], result["timeline"], result["documents"]
    dated = sorted(d["document_date"] for d in docs if d["document_date"])
    hospitals = sorted({d["hospital"] for d in docs})
    last = dated[-1] if dated else None
    parts = [
        f"<h1>Ten-Year Clinical History</h1>",
        f'<p class="sub"><b>{_e(p["name"])}</b> · {_e(p.get("gender", ""))} · born {_e(p["birth_date"])} '
        f'(age {_age(p["birth_date"], last)} at last record) · Patient code {_e(p["patient_code"])}</p>',
        f'<p class="sub">Report generated {date.today().isoformat()} · view: <b>{_e(role)}</b></p>',
        '<div class="banner">SYNTHETIC DEMO DATA. Decision support only: this report organises what the records say, '
        'with sources. It does not diagnose or decide; verify against the original documents.</div>',
        '<table class="stats"><tr>'
        f"<td><b>{len(docs)}</b> documents</td><td><b>{len(hospitals)}</b> hospitals / centres</td>"
        f"<td>Records from <b>{_e(dated[0][:4] if dated else '?')}</b> to <b>{_e(last[:4] if last else '?')}</b></td>"
        f"<td><b>{sum(1 for a in result['alerts'] if a['severity'] in ('critical', 'high'))}</b> high-priority alerts</td>"
        "</tr></table>",
    ]
    if result.get("hidden_documents"):
        parts.append(f'<div class="restricted">{result["hidden_documents"]} restricted document(s) are not shown in the '
                     f'{_e(role)} view.</div>')
    summary = result.get("summary")
    if summary and summary.get("narrative"):
        how = "AI-written from verified facts only; every sentence checked against its cited facts"             if summary["narrative_source"] == "llm" else "Generated from verified facts"
        sentences = " ".join(f"{_e(s['text'])} {_cite(s['sources'], 3)}" for s in summary["narrative"])
        parts += ['<h2>Summary</h2>', f'<p style="font-size:10pt; line-height:1.5">{sentences}</p>',
                  f'<p class="src">{_e(how)}.</p>']
    parts += ["<h2>Needs attention</h2>", _alerts_html(result["alerts"])]

    def rows_conditions() -> list[list[str]]:
        return [[f"<b>{_e(r['display'])}</b>", _e((r["first_seen"] or "undated")[:7]), _e((r["last_seen"] or "")[:7]),
                 _e(len(r["hospitals"])), _cite(r["sources"])] for r in tl.get("conditions", [])]

    parts += ["<h2>Conditions</h2>",
              _table(["Condition", "First recorded", "Last recorded", "Hospitals", "Sources"], rows_conditions(), [34, 13, 13, 10, 30])]
    meds = [[f"<b>{_e(r['display'])}</b>", _e(", ".join(c.replace("_", " ") for c in r.get("drug_classes", [])[:2])),
             _e((r["first_seen"] or "undated")[:7]), _e((r["last_seen"] or "")[:7]), _e(", ".join(r.get("statuses", []))),
             _cite(r["sources"])] for r in tl.get("medications", [])]
    parts += ["<h2>Medicines</h2>",
              _table(["Medicine", "Class", "First", "Last", "Status", "Sources"], meds, [22, 18, 10, 10, 14, 26])]
    allergies = [[f"<b>{_e(r['display'])}</b>", "documented absent" if r.get("polarity") == "negative" else "allergy",
                  _e(", ".join(r["hospitals"])), _cite(r["sources"])] for r in tl.get("allergies", [])]
    parts += ["<h2>Allergies</h2>", _table(["Allergy", "Record", "Where recorded", "Sources"], allergies, [24, 16, 36, 24])]
    labs = []
    for r in tl.get("labs", []):
        series = [s for s in r.get("series", []) if s["value"]]
        trend = " → ".join(f"{s['value']}{'' if not s['flag'] else ' ' + s['flag']}" for s in series[-5:])
        unit = next((s["unit"] for s in reversed(series) if s["unit"]), "")
        labs.append([f"<b>{_e(r['display'])}</b>", f"{_e(trend)} <span class=\"muted\">{_e(unit)}</span>",
                     _e(f"{(series[0]['date'] or '')[:7]} – {(series[-1]['date'] or '')[:7]}" if series else ""),
                     _cite(r["sources"], 3)])
    parts += ["<h2>Key test results (oldest → latest)</h2>",
              _table(["Test", "Results", "Period", "Sources"], labs, [18, 42, 16, 24])]
    imaging = [[_e(r.get("date") or "undated"), f"<b>{_e(r['display'])}</b>",
                _e("; ".join(dict.fromkeys(r.get("findings", [])))[:260]), _cite(r["sources"], 2)]
               for r in tl.get("imaging", [])]
    parts += ["<h2>Imaging</h2>", _table(["Date", "Study", "Reported findings", "Sources"], imaging, [11, 17, 52, 20])]
    procs = [[f"<b>{_e(r['display'])}</b>", _e(r["first_seen"] or "undated"), _cite(r["sources"])] for r in tl.get("procedures", [])]
    if procs:
        parts += ["<h2>Procedures</h2>", _table(["Procedure", "Date", "Sources"], procs, [55, 20, 25])]
    fam = [[_e(r["key"].split("|")[0].replace("family:", "").title()), _e(r["display"]), _cite(r["sources"])]
           for r in tl.get("family_history", [])]
    ro = [[_e(r["display"]), "requested to exclude (not a diagnosis)", _cite(r["sources"])]
          for r in tl.get("ruled_out_or_indications", [])]
    if fam or ro:
        parts += ["<h2>Not the patient's conditions</h2>",
                  _table(["Who / what", "Recorded", "Sources"], fam + ro, [25, 50, 25])]
    doc_rows = [[_e(d["doc_id"].split("-")[-1]), _e(d["document_date"] or "undated"), _e(DOC_TYPES.get(d["doc_type"], d["doc_type"])),
                 _e(d["hospital"]), ("low-quality scan" if d["low_quality"] else "") + (" · restricted" if d["sensitivity"] else "")]
                for d in sorted(docs, key=lambda d: d["document_date"] or "9999")]
    parts += ["<h2>Source documents</h2>",
              '<p class="src">Every citation above (e.g. "D16 p1") refers to this list: document and page.</p>',
              _table(["Doc", "Date", "Type", "Hospital / centre", "Notes"], doc_rows, [8, 13, 19, 42, 18])]
    return f"<body>{''.join(parts)}</body>"


def render_pdf(result: dict, role: str, out_path: Path) -> Path:
    story = pymupdf.Story(html=build_html(result, role), user_css=CSS)
    writer = pymupdf.DocumentWriter(str(out_path))
    where = PAGE + (MARGIN, MARGIN, -MARGIN, -MARGIN - 14)
    more = True
    while more:
        dev = writer.begin_page(PAGE)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
    writer.close()
    doc = pymupdf.open(out_path)
    name = result["patient"]["name"]
    for i, page in enumerate(doc, 1):
        page.insert_text((MARGIN, PAGE.height - 22), f"CLINEXUS · {name} · {role} view · Decision support only, not a "
                         f"diagnosis · synthetic demo data", fontsize=7, fontname="helv", color=(0.4, 0.45, 0.5))
        page.insert_text((PAGE.width - MARGIN - 40, PAGE.height - 22), f"page {i} / {len(doc)}", fontsize=7,
                         fontname="helv", color=(0.4, 0.45, 0.5))
    doc.set_metadata({"title": f"Clinical history - {name}", "creator": "CLINEXUS", "producer": "CLINEXUS"})
    doc.saveIncr()
    doc.close()
    return out_path
