# iterate-construct – contract administration platform

A Part3 replacement for prime-consultant contract administration: RFIs, submittals, SIs, changes (PCNs, CDs,
COs, quotes), progress claims and payment certification, field reviews and FSRs, and closeout.

It runs as a shared claude.ai artifact backed by the artifact's team database. This folder is a copy of its source:

| File | What it is |
|---|---|
| `index.html` | The whole app in one page: Home page and project dashboards with charts, RFIs, submittals (auto-fill from the contractor's PDF, preliminary review by Claude, comments compared with their sources, LM-ESP stamp), changes on the office templates with consultant PDFs attached, progress claims and certificates, drawings and specifications (background uploads, delete / update), Contract, Building code library, O&M review, warranty work orders, and the restricted Admin portal. jsPDF, pdf.js, pdf-lib and SheetJS load from cdnjs |
| `tools/align.py` | Lines up a revised sheet with its previous revision |
| `tools/ca_import.py` | Finds revised architectural sheets in new PDFs (SIs, CDs, COs, reissues) and imports them |
| `tools/revise.py` | Imports revised sheets into a project's drawing set (`p/<key>/`) |
| [`DESIGN.md`](DESIGN.md) | Design notes: decisions, data model, build order, jurisdiction presets, next steps |

**Deleting a project** needs an administrator (admin portal permission "Manage users") and that person's own portal
passcode. The page does this check: the database still lets Contributors and Editors delete records directly, so it
guards against mistakes and casual use, not against someone with technical access.

**Documents on the office server:** the "Link to the document" boxes take file server paths (`L:\...` or `\\server\share\...`) as
well as https links. The installed Windows app opens the file and can keep offline copies in `Iterate Construct Offline` in the
user's folder, with a `Project files.html` list that opens without the platform. A browser can only copy the path, or keep a copy
the person chooses. Paths are never printed in issued PDFs. **Offline files** covers every file
of the project: linked server files, attachments, issued PDFs, the schedule, contract and O&M documents, and site photos. The Windows app
saves them on the computer, and **Copy to SharePoint** puts them in the project's SharePoint folder, where the OneDrive app on iPhone and
Android can keep them offline. Both use the office server's project folders (`04-CA` and its subfolders; the list is `PF_TREE` in the page). Drawings, specifications and contract documents go in `04-CA/00-Contract Documents`, and O&M documents in `04-CA/08-SUBMITTALS/12-Close Out`.
The platform itself needs a connection on phones.

**Office templates** (Admin portal › Office templates) hold the wording printed on documents, owner forms, email templates
and the office file library, for every project. Everyone can read them under Resources. The artifact's database rules must
include `offtpl`, `oforms` and `mailtpl` with read `view` and write `admin`, so that only Editors and the owner can change
them. The portal permission "Edit office templates" decides which of those people may; the page checks that part.

Project data (drawing sheets, specs, the database) is not kept in this repository.

**SharePoint address:** `index.html` here is the live page with the office's SharePoint address replaced by
`OFFICE-TENANT`, `OFFICE-SITE` and `OFFICE-DRIVE-ID` (the `SPD` line and the site pattern in the PDF copy code), because
this repository is public. Put the real values back before publishing from this copy, or start from the live page.
