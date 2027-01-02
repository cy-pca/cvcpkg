#!/usr/bin/env bash
# recipes/dejavu-fonts/build.sh — stage the DejaVu TrueType fonts.
#
# Nothing to compile: the release tarball holds the .ttf files under ttf/.
# Install them where fontconfig looks (share/fonts/truetype/dejavu) and the
# licence beside them, which the Bitstream Vera licence requires to travel
# with the fonts.
#
# Deliberately does NOT source _common/env-${CVC_PLATFORM}.sh: the recipe is
# noarch, and the machine that builds it is whatever claimed the job (see
# recipes/ca-bundle/build.sh).
set -euo pipefail

: "${CVC_SOURCE_DIR:?CVC_SOURCE_DIR must be set}"
: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

FONTDIR="${CVC_INSTALL_DIR}/share/fonts/truetype/dejavu"
DOCDIR="${CVC_INSTALL_DIR}/share/doc/dejavu-fonts"
mkdir -p "${FONTDIR}" "${DOCDIR}"

n=0
for f in "${CVC_SOURCE_DIR}"/ttf/*.ttf; do
    [ -f "${f}" ] || continue
    cp "${f}" "${FONTDIR}/"
    chmod 0644 "${FONTDIR}/$(basename "${f}")"
    n=$((n + 1))
done
# Sans (Book, Bold, Oblique, BoldOblique, ExtraLight), Sans Condensed (4),
# Sans Mono (4), Serif (4), Serif Condensed (4) and Math TeX Gyre.
[ "${n}" -eq 22 ] || { echo "expected 22 DejaVu .ttf files, found ${n}" >&2; exit 1; }
[ -f "${FONTDIR}/DejaVuSansMono.ttf" ] || { echo "no DejaVuSansMono.ttf in the release tarball" >&2; exit 1; }

for f in LICENSE AUTHORS README.md NEWS; do
    if [ -f "${CVC_SOURCE_DIR}/${f}" ]; then
        cp "${CVC_SOURCE_DIR}/${f}" "${DOCDIR}/" && chmod 0644 "${DOCDIR}/${f}"
    fi
done
[ -f "${DOCDIR}/LICENSE" ] || { echo "no LICENSE in the release tarball" >&2; exit 1; }

echo "cvcpkg: installed ${n} DejaVu fonts -> ${FONTDIR}"
