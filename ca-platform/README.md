# iterate-construct – contract administration platform

A Part3 replacement for prime-consultant contract administration: RFIs, submittals, SIs, changes (PCNs, CDs,
COs, quotes), progress claims and payment certification, field reviews and FSRs, and closeout.

It runs as a shared claude.ai artifact backed by the artifact's team database. This folder is a copy of its source:

| File | What it is |
|---|---|
| `index.html` | The whole app (including Claude's preliminary submittal review against the specifications and drawings, drawing delete / update uploads for drawings and specifications (uploads run in the background and carry on after the page is closed and reopened), the Contract section, the Building code library (NBC/NFC/NECB with Manitoba amendments; 2010, in force, 2025) and the restricted Admin portal: staff workload from document tracking (items in each person’s court, overdue, response time against the company average), project health, fees and billing, staff utilization) (one page; jsPDF, pdf.js, pdf-lib and SheetJS load from cdnjs) |
| `index.html` | The whole app (a Home page listing every project and your projects with open and overdue counts, project dashboards with team tasks or only yours, including Claude's preliminary submittal review against the specifications and drawings, drawing delete / update uploads for drawings and specifications, the Contract section, the Building code library (NBC/NFC/NECB with Manitoba amendments; 2010, in force, 2025) and the restricted Admin portal: staff workload from document tracking (items in each person’s court, overdue, response time against the company average), project health, fees and billing, staff utilization) (one page; jsPDF, pdf.js, pdf-lib and SheetJS load from cdnjs) |
| `index.html` | The whole app (including filling in RFIs and submittals from the contractor's PDF, Claude's preliminary submittal review against the specifications and drawings, drawing delete / update uploads for drawings and specifications, the Contract section, the Building code library (NBC/NFC/NECB with Manitoba amendments; 2010, in force, 2025) and the restricted Admin portal: staff workload from document tracking (items in each person’s court, overdue, response time against the company average), project health, fees and billing, staff utilization) (one page; jsPDF, pdf.js, pdf-lib and SheetJS load from cdnjs) |
| `tools/align.py` | Lines up a revised sheet with its previous revision |
| `tools/ca_import.py` | Finds revised architectural sheets in new PDFs (SIs, CDs, COs, reissues) and imports them |
| `tools/revise.py` | Imports revised sheets into a project's drawing set (`p/<key>/`) |
| [`DESIGN.md`](DESIGN.md) | Design notes: decisions, data model, build order, jurisdiction presets, next steps |

**Deleting a project** needs an administrator (admin portal permission "Manage users") and that person's own portal
passcode. The page does this check: the database still lets Contributors and Editors delete records directly, so it
guards against mistakes and casual use, not against someone with technical access.

Project data (drawing sheets, specs, the database) is not kept in this repository.
