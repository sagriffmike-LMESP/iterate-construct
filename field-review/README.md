# Field Review – Windows & Android app

Builds and runs the **Field Review** site-review plans (the `field-review-plan-tool` skill's output, same
viewer as the *Neepawa Field Review*) without going through Claude chat:

- **Windows app (Builder + viewer).** Upload the drawings PDF and the spec documents, check what was read in
  editable grids, and build a project package. Then open it, publish it to SharePoint, save it to the project
  folder, or export the single-file offline copy.
- **Android app (viewer).** Download projects from SharePoint (or open a `.frpkg` file), review on site, log
  items and photos. Items and photos sync with everyone through the project folder on SharePoint.

```
engine/   Python generator (frgen): render sheets, read title blocks, find room tags and door tags,
          link plans, read specs with the Claude API, assemble data.json, write the package
app/      Shared web app (Vite): projects home, Builder, settings, and viewer.html (the Neepawa viewer + hooks)
  src-tauri/   Windows shell (Tauri 2) – bundles frgen.exe as a sidecar
  android/     Android shell (Capacitor 7)
tools/patch_viewer.py   makes app/viewer.html from engine/frgen/resources/viewer_template.html
.github/workflows/build.yml   tests, then builds the .msi/.exe and .apk
```

## How the Builder maps to the skill

| Skill step | In the app |
|---|---|
| 1 Gather inputs | File slots: drawings (required), Room Finish Schedule, Door Schedule, Hardware Groups, Sequence/ILST tracker, FSR, review notes |
| 2 Render sheets & titles | `render.py` – 2× PNG, 32 colours for plans / 16 for the rest; project-name lines removed by frequency; series by prefix; floor/part for primary plans |
| 3 Room tags | `tags.py` – horizontal number in the finish schedule's room set, with a name 0–19 pt above |
| 4 Door locations | door numbers on the primary plans that are not room tags; fallback to the room tag (`fb:"room"`) |
| 5 Linked drawings | `links.py` – tag-vote fit (standard scales + free scale), multiple views per pair, linework refinement by FFT normalised cross-correlation |
| 6 data.json | `assemble.py` – same schema as the Neepawa artifact; hardware warnings; one seed per FSR item, review notes attached as `rv` |
| 7 Test | **Check** step: grids for drawings, rooms, doors, hardware, FSR items, labels; a warnings list after building |
| 8–9 Publish / save | Publish to SharePoint, *Save to project folder…* (`.frpkg` + offline `.html`), or the files directly |

Spec documents are read by the **Claude API** (forced tool calls with a fixed JSON schema, documents sent in page
chunks, 4 in parallel, results merged). Excel/CSV and Word files are sent as text.

## Setup

### 1. Claude API key (Builder only)
Create a key at console.anthropic.com and paste it into **Settings → Builder → Claude API key** on each Windows
PC that builds projects. It is stored only on that PC. The default model is `claude-sonnet-5-5`. A typical
project (finish schedule + door schedule + hardware sets + FSR) is a few dozen API calls.

### 2. Microsoft 365 (team sync) – one-time, by IT
1. Entra admin center → **App registrations → New registration**: name *Field Review*, *Accounts in this
   organizational directory only*. No redirect URI.
2. **Authentication → Advanced settings → Allow public client flows = Yes** (the app signs in with a device code).
3. **API permissions → Microsoft Graph → Delegated**: `User.Read`, `Files.ReadWrite.All`, `Sites.ReadWrite.All`,
   `offline_access`. Grant admin consent.
4. Give everyone the **Application (client) ID** and the **tenant** (e.g. `yourfirm.onmicrosoft.com`).

Then in each app, open **Settings**:
- SharePoint site, e.g. `https://yourfirm.sharepoint.com/sites/Projects`
- Document library (default `Documents`) and folder (default `Field Review`)
- App (client) ID and tenant → **Sign in** (enter the code shown at microsoft.com/devicelogin)

Storage layout on SharePoint: `Field Review/<KEY>/package/` (drawings + data.json, written by the Builder),
`items/` and `photos/` (one small JSON file per item / photo record), `photo-files/` (the images). People need
edit access to that folder to add items and photos.

Without SharePoint the apps still work: each device keeps its own items, and they move between devices with
**Share & offline → Share my items / Import** in the viewer (the same file format as the claude.ai page's offline
copy).

## Building the installers

Push to GitHub. The workflow (`.github/workflows/field-review.yml` at the repo root) runs the engine tests and then builds:
- **Windows:** `Field Review_0.1.0_x64_en-US.msi` and the per-user `…-setup.exe` (artifact *field-review-windows*).
  These are unsigned, so SmartScreen will warn until you add a code-signing certificate.
- **Android:** `app-debug.apk` (artifact *field-review-android*). To get a signed release APK, add the repository
  secrets `ANDROID_KEYSTORE_B64`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS` and `ANDROID_KEY_PASSWORD`.
  Install it by sideloading or through Intune / managed Google Play.
- Tagging `field-review-v0.1.0` attaches both to a GitHub release.

### Local development
```bash
# engine
cd engine && pip install -r requirements.txt
python -m frgen serve --port 8765 --token dev          # API for the Builder UI
python -m frgen build --name "Boundary Health Centre" --key bhc --job 2401A \
   --drawings IFC.pdf --rfs "09 06 00 R3.pdf" --doors "08 06 10.pdf" --hw "08 71 02.pdf" --fsr "FSR 94.pdf" \
   --api-key sk-ant-... --out .                      # one-shot, no UI
pytest -q engine/tests

# app (browser, using the dev engine above)
cd app && npm install && npm run dev
#   then in the browser console: localStorage.setItem('fr-dev-engine','http://127.0.0.1:8765|dev')
npx tauri dev                                        # Windows shell (needs engine/dist/frgen.exe in src-tauri/binaries)
npx cap sync android && npx cap open android         # Android Studio
```

### Updating the viewer
The viewer is the Neepawa Field Review template, unchanged except for small guarded hooks. When the
template changes, replace `engine/frgen/resources/viewer_template.html` and run `python tools/patch_viewer.py`.
CI fails if the hooks no longer apply.

## Things to know
- **Never change a project's key, its sheet order or its floor plans after go-live.** Items store the sheet index.
  To issue new drawings, rebuild with the same key and the same primary sheets.
- **Linked pins** line up closely but approximately. Drawings with no room-tag text keep pins on that drawing only.
- **Camera:** the in-page camera works in both apps (Android asks for camera permission once). If it is declined,
  *Take photo* falls back to the photo picker.
- **Big drawing sets:** a 120-sheet set renders in a few minutes on a normal PC. The package is about 70–100 MB, so
  download it on Wi-Fi before going to site.
