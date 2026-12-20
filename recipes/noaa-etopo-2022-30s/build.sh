#!/usr/bin/env bash
# recipes/noaa-etopo-2022-30s/build.sh: download NOAA NCEI's ETOPO 2022 30 arc-second surface GeoTIFF,
# check it against its sha256, and stage it in share/noaa-etopo-2022-30s with its citation.
#
# noarch (platform: any): the payload is one GeoTIFF and text, the same everywhere. Like
# recipes/nasa-earth-imagery/build.sh and recipes/ca-bundle/build.sh it sources no per-platform
# helper: nothing compiles, and the only thing needed from the environment is the install prefix.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

OUT="${CVC_INSTALL_DIR}/share/noaa-etopo-2022-30s"
DOC="${CVC_INSTALL_DIR}/share/doc/noaa-etopo-2022-30s"
mkdir -p "${OUT}" "${DOC}"

NAME=ETOPO_2022_v1_30s_N90W180_surface.tif
URL=https://www.ngdc.noaa.gov/mgg/global/relief/ETOPO2022/data/30s/30s_surface_elev_gtif/${NAME}
# NOAA publishes no checksum: this is the file as downloaded on 2026-12-20 (1,585,813,987 bytes).
SUM=8630abc401cc6bdd30b507a68d3eb9eda5b65f5636f7199e4b1eefd476b5a9e2

# sha256 of a file on stdin, whatever this host has (recipes/ca-bundle/build.sh's chain: stdin, so
# no file name, with a Windows backslash in it, can be escaped into the output).
sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum <"$1" | awk '{print $1}'
  elif command -v sha256 >/dev/null 2>&1; then sha256 -q <"$1"
  elif command -v shasum >/dev/null 2>&1; then shasum -a 256 <"$1" | awk '{print $1}'
  else openssl dgst -sha256 <"$1" | awk '{print $NF}'
  fi
}

# 1.48 GiB from one server: retry, and resume a cut-off transfer where it stopped.
curl -fsSL --retry 5 --retry-delay 5 --retry-all-errors -C - -o "${OUT}/${NAME}" "${URL}"
got=$(sha256_of "${OUT}/${NAME}")
got=${got#\\}
if [ "${got}" != "${SUM}" ]; then
  echo "SHA256 mismatch for ${NAME}: expected ${SUM}, got ${got}" >&2
  exit 1
fi
chmod 0644 "${OUT}/${NAME}"

cat >"${DOC}/NOTICE.md" <<'NOTE'
# noaa-etopo-2022-30s: what the file is, where it comes from, and how to cite it

| File | What |
|---|---|
| ETOPO_2022_v1_30s_N90W180_surface.tif | ETOPO 2022, version 1, 30 arc-second global relief, "surface" (the ice sheets' tops over Greenland and Antarctica): 43200 x 21600 cells, elevations in metres, 1,585,813,987 bytes |

Source: https://www.ngdc.noaa.gov/mgg/global/relief/ETOPO2022/data/30s/30s_surface_elev_gtif/ETOPO_2022_v1_30s_N90W180_surface.tif ,
from the landing page https://www.ncei.noaa.gov/products/etopo-global-relief-model .

Produced by the NOAA National Centers for Environmental Information. Not subject to copyright
protection within the United States. NOAA asks that it be cited as:

  NOAA National Centers for Environmental Information. 2022: ETOPO 2022 15 Arc-Second Global
  Relief Model. NOAA National Centers for Environmental Information.
  https://doi.org/10.25921/fd45-gt74 . Accessed [date].

From NOAA's metadata:
- Not to be used for navigation. Although these data are of high quality and useful for planning
  and modeling purposes, they are not suitable for navigation. For navigation, please refer to
  the NOS nautical chart series.
- Distribution liability: NOAA and NCEI make no warranty, expressed or implied, regarding these
  data, nor does the fact of distribution constitute such a warranty. NOAA and NCEI cannot assume
  liability for any damages caused by any errors or omissions in these data.
- Use liability: NOAA and NCEI cannot provide any warranty as to the accuracy, reliability, or
  completeness of furnished data. Users assume responsibility to determine the usability of these
  data.

NOAA does not endorse any product that uses it.
NOTE
chmod 0644 "${DOC}/NOTICE.md"
# the use and citation terms, where cvcpkg keeps a package's licence texts
mkdir -p "${CVC_INSTALL_DIR}/share/licenses/noaa-etopo-2022-30s"
install -m 0644 "${DOC}/NOTICE.md" "${CVC_INSTALL_DIR}/share/licenses/noaa-etopo-2022-30s/NOTICE.md"
echo "cvcpkg: installed ${NAME} -> ${OUT}"
