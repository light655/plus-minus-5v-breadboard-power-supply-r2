#!/bin/bash
# Build the datasheet PDF for Tindie and the website: datasheet (.odt) + schematic (KiCad) as the last page.
# Usage: docs/build_datasheet.sh
# Output: private/release/Breadboard_Power_Supply_Datasheet_v<revision>.pdf
# The revision is read from the datasheet's page header ("Revision x.y.z").
# Needs LibreOffice, KiCad 9, poppler-utils and python3-pypdf.
set -euo pipefail

die() { echo "Error: $*" >&2; exit 1; }
warn() { echo "Warning: $*" >&2; }

root=$(cd "$(dirname "$0")/.." && pwd)
odt=$root/docs/datasheet_r2-2.odt
sch=$root/hardware/negative_voltage_converter_r2-2.kicad_sch
out=$root/private/release
py=/usr/bin/python3   # the system Python, so an active conda environment doesn't hide pypdf

[ -f "$odt" ] || die "not found: $odt"
[ -f "$sch" ] || die "not found: $sch"
for c in soffice kicad-cli pdftotext pdfinfo; do
  command -v "$c" >/dev/null || die "$c is not installed"
done
"$py" -c 'import pypdf' 2>/dev/null || die "pypdf is not installed (sudo apt install python3-pypdf)"

# Only saved changes are exported.
[ ! -e "$root/docs/.~lock.${odt##*/}#" ] || warn "the datasheet is open in LibreOffice; unsaved changes are not included"
[ ! -e "$root/hardware/~${sch##*/}.lck" ] || warn "the schematic is open in KiCad; unsaved changes are not included"

mkdir -p "$out"
tmp=$(mktemp -d "$out/.build.XXXXXX")
trap 'rm -rf -- "${tmp:?}"' EXIT

# Own LibreOffice profile, so this works while LibreOffice is open.
# JPEG at 300 dpi: the photos make a lossless PDF about ten times larger.
pdf_opts='pdf:writer_pdf_Export:{"UseLosslessCompression":{"type":"boolean","value":"false"},"Quality":{"type":"long","value":"90"},"ReduceImageResolution":{"type":"boolean","value":"true"},"MaxImageResolution":{"type":"long","value":"300"},"ExportBookmarks":{"type":"boolean","value":"true"}}'
soffice "-env:UserInstallation=file://$tmp/lo" --headless --convert-to "$pdf_opts" --outdir "$tmp" "$odt" >"$tmp/lo.log" 2>&1 \
  || { cat "$tmp/lo.log" >&2; die "LibreOffice export failed"; }
ds=$tmp/$(basename "$odt" .odt).pdf
[ -s "$ds" ] || die "LibreOffice did not make a PDF"

# KiCad 9 can't read a schematic saved by KiCad 10.
kicad-cli sch export pdf --no-background-color --exclude-pdf-property-popups -o "$tmp/sch.pdf" "$sch" >"$tmp/kicad.log" 2>&1 \
  || { cat "$tmp/kicad.log" >&2; die "KiCad export failed (was the schematic saved by a newer KiCad?)"; }
[ -s "$tmp/sch.pdf" ] || die "KiCad did not make a PDF"

text=$(pdftotext -layout "$ds" -)
revs=$(grep -oP 'Revision \K\d+\.\d+\.\d+(?= */)' <<<"$text" | sort -u || true)
[ -n "$revs" ] || die "no 'Revision x.y.z /' in the datasheet header"
[ "$(wc -l <<<"$revs")" = 1 ] || die "the page headers show different revisions: $(tr '\n' ' ' <<<"$revs")"
last=$(sed -n '/Revision History/,$p' <<<"$text" | grep -oP '^\s*\d+\.\d+\s+\K\d+\.\d+\.\d+' | tail -1 || true)
[ "$last" = "$revs" ] || warn "header says $revs, but the last Revision History entry is ${last:-missing}"

# pypdf rather than pdfunite, which drops the bookmarks.
"$py" - "$ds" "$tmp/sch.pdf" "$tmp/all.pdf" "$revs" <<'EOF'
import sys
from pypdf import PdfReader, PdfWriter

ds, sch, dest, rev = sys.argv[1:]
w = PdfWriter(clone_from=ds)  # keeps bookmarks and links
n = len(w.pages)
if not w.outline:
    print("Warning: the datasheet has no bookmarks; check the headings' outline levels", file=sys.stderr)
w.append(sch, import_outline=False)
w.add_outline_item(title="Schematic", page_number=n)
w.add_metadata({"/Title": f"±5 V Breadboard Power Supply from USB-C, Datasheet {rev}", "/Author": "Elechick Studio"})
w.write(dest)

pages = len(PdfReader(dest).pages)
if pages != n + len(PdfReader(sch).pages):
    sys.exit(f"Error: merged PDF has {pages} pages")
EOF

pdf=$out/Breadboard_Power_Supply_Datasheet_v$revs.pdf
[ ! -e "$pdf" ] || echo "Replacing the existing v$revs file."
mv -f "$tmp/all.pdf" "$pdf"
echo "Built $pdf ($(pdfinfo "$pdf" | awk '/^Pages/{print $2}') pages, $(du -h "$pdf" | cut -f1))"
