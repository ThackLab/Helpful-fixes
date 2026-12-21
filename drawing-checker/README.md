# Drawing Checker

For boilermakers, welders and fabricators working from imperial drawings.

Drop in a drawing and you get back:

1. **A marked-up copy** with every imperial measurement shown in metric next to it, and every
   weld symbol boxed, numbered and colour-coded. Hover over a box (in Acrobat, Bluebeam,
   Foxit or Edge) to read what the weld means.
2. **A report** with a weld summary (counts by type, field welds, processes, NDT), a table of
   every weld with a plain-English explanation, every conversion, and proof that the drawing
   was not changed.
3. **A PDF converter** for when a drawing turns up as a photo, scan, Word or Excel file.

## Your drawing is never changed

Drawings are expensive, so the app is built so that it *can't* change them, and then it
checks anyway:

- The original file is only ever read. Its SHA-256 fingerprint is checked before and after.
- The marked-up copy is the original file byte-for-byte with a mark-up layer added on the end
  (PDF annotations). You can hide or delete all of it in your PDF viewer: every item is
  authored "Drawing Checker".
- Every page is rendered with the mark-up hidden and compared pixel-for-pixel with the
  original, and the page drawing instructions are compared byte-for-byte.

The result is printed at the top of every report: **VERIFIED** or **NOT VERIFIED**. This check
is plain computer checking, not AI, so it can't be talked into a wrong answer.

## What gets converted

| On the drawing | Shown as | Notes |
|---|---|---|
| `1-1/2"`  `3/4"`  `.250"`  `1.5 in` | 38.10 mm, 19.05 mm, 6.35 mm | 1" = 25.4 mm exactly |
| `3'-6 1/2"`  `12'` | 1079.50 mm, 3657.60 mm | |
| `±1/32"`  `+.010/-.000` | ±0.794 mm, +0.254 / -0.000 mm | under 1 mm shows 3 decimals |
| `150 PSIG`, `40 KSI` | 1,034.2 kPa (10.34 bar), 275.8 MPa | |
| `350°F`, `75 FT-LBS`, `1,200 LBS` | 176.7 °C, 101.7 N·m, 544.3 kg | |
| `2" NB`, `NPS 4`, `SCH 40` | labelled **nominal**, not converted | pipe sizes are trade names |
| `3/4"-10 UNC`, `1/2 NPT` | labelled **nominal**, not converted | thread callouts |
| `10 GA` | labelled **nominal**, not converted | thickness depends on material |
| `24.00` (no inch mark) | 609.60 mm **?** | only when the sheet says "DIMENSIONS ARE IN INCHES" |

Values are never rounded to "nice" sizes: 1/4" is 6.35 mm, not 6 mm.

Colours: **magenta** converted, **amber with ?** no unit mark so check it, **grey** trade size.

## Weld symbols

Weld symbols are drawings, not text, so they are read by AI (Claude, made by Anthropic). The
AI only reads and explains. It never writes anything into the drawing, and every explanation
is labelled as needing a check by a qualified person.

Colours: **blue** fillet, **orange** butt / groove, **green** plug / slot / spot / seam,
**purple** other. **Red, dashed** means check this one: the AI was not sure, or two
readings disagreed.

You can pick the standard:

- **AWS A2.4 / AS 1101.3**: symbol below the reference line = arrow side.
- **ISO 2553 / AS/NZS ISO 2553**: dashed identification line; symbol on the dashed line = other side.
- **Work it out**: the AI decides per symbol and flags any it can't tell.

Weld sizes and lengths in inches are converted to mm by the app, not by the AI.

## Install

1. Install **Python 3.10 or newer** from <https://www.python.org/downloads/>.
   On Windows, tick **"Add python.exe to PATH"** in the installer.
2. On this GitHub page click **Code → Download ZIP**, and unzip it somewhere.
3. Open the `drawing-checker` folder and double-click:
   - Windows: **Start Drawing Checker (Windows).bat**
   - Mac: **Start Drawing Checker (Mac).command** (first time: right-click → Open)

   The first start takes a minute to set up. Your browser then opens the app. Leave the
   black window open while you use it.

Results are saved in a **Drawing Checker** folder in your home folder, one folder per drawing.

### Converting Word, Excel and PowerPoint files

Install the free [LibreOffice](https://www.libreoffice.org/download/). Images (PNG, JPG,
TIFF, etc.) convert without it. CAD files (DWG, DXF, STEP...) can't be converted accurately
without the CAD program: use **Print → PDF** or **Export → PDF** in the CAD program or a free
viewer (DWG TrueView, eDrawings). That keeps the text as real text, which this app needs to
convert dimensions exactly.

Scans and photos have no real text, so measurements on them can't be converted. Weld symbols
can still be read.

## Setting up weld reading (AI)

Weld reading needs an Anthropic account. Unit conversion and the PDF converter work without it.

```
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

Or paste an API key from <https://platform.claude.com/> into the box on the app page
(used for that run only, not saved).

**Cost:** you pay Anthropic per use. Big sheets are read in overlapping sections so small
symbols stay sharp. Expect very roughly **US$0.50 for an A3 sheet** and **US$1–2 for an A1
sheet**, depending on how busy the drawing is.

**Privacy:** when weld reading is on, images of the drawing pages are sent to Anthropic. The
model used (Claude Opus 5.6) requires Anthropic's standard 30-day data retention. If a client's
drawings must not leave your computer, untick **Read and explain weld symbols**: then nothing
is sent anywhere.

If the AI refuses a section, the app automatically retries it on a backup model (Anthropic's
"fallbacks" feature). Any section it still can't read is listed in the report.

## Command line

```
python -m drawcheck                         # open the app in the browser
python -m drawcheck drawing.pdf             # check a drawing
python -m drawcheck *.pdf --standard iso    # several, ISO 2553 symbols
python -m drawcheck drawing.pdf --no-welds  # units only, nothing sent anywhere
python -m drawcheck --convert-only scan.jpg # just make a PDF
```

## Limits (read these)

- Weld explanations are a guide, not a substitute for reading the drawing. Always check
  against the drawing, the WPS and the relevant standard before cutting or welding.
- Unit conversion needs a PDF with real text (exported from CAD). Unusual ways of writing
  dimensions may be missed. Anything not marked has not been converted.
- Labels sit next to the original values and can crowd busy areas. Zoom in, or hide the
  mark-up in your PDF viewer.
- Password-protected PDFs must be unlocked first.

## For developers

```
pip install -r requirements.txt pytest
python -m pytest tests
```

Code: `drawcheck/units.py` (conversion rules), `welds.py` (AI weld reading),
`annotate.py` (mark-up), `integrity.py` (unchanged checks), `report.py`, `to_pdf.py`,
`pipeline.py`, `webapp.py` (the local browser app).
