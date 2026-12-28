#!/bin/bash
# Build dist/gmapsuppalps.img (ski routes for the whole Alps) from Alps.sqlite.
# Usage: ./build_alps.sh [path/to/Alps.sqlite]
set -euo pipefail

INPUT="$(realpath "${1:-data/Alps.sqlite}")"
cd "$(dirname "$0")"

IMG_FILE="dist/gmapsuppalps.img"
# Differs from the SAC map (901) so that both can be installed side by side.
FAMILY_ID=902
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

if [ ! -f mkgmap/mkgmap.jar ]; then
    echo "❌ mkgmap not found. Run ./setup.sh first."
    exit 1
fi

echo "▶ Converting $INPUT..."
python3 convert_alps.py -i "$INPUT" -o "$TMP/alps.osm"

# Same look as the SAC map; a TYP file must carry the family ID of its map.
sed "s/^FID=.*/FID=$FAMILY_ID/" ski.txt > "$TMP/alps.txt"

echo "▶ Creating Garmin IMG $IMG_FILE..."
java -Xmx4G -jar mkgmap/mkgmap.jar \
    --mapname=63240950 \
    --description="Alps Skimo Routes" \
    --gmapsupp \
    --transparent \
    --latin1 \
    --levels=0:24,1:23,2:22,3:20,4:18 \
    --style-file=ski-style-alps \
    --remove-short-arcs \
    --family-id="$FAMILY_ID" \
    --family-name="SkimoAlps" \
    --series-name="SkimoAlps" \
    --output-dir="$TMP/out" \
    "$TMP/alps.osm" "$TMP/alps.txt"

mkdir -p dist
mv -f "$TMP/out/gmapsupp.img" "$IMG_FILE"
echo "✔ Done! Created $IMG_FILE"
