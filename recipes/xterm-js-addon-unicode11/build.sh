#!/usr/bin/env bash
# recipes/xterm-js-addon-unicode11/build.sh - stage xterm.js's Unicode 11 addon 0.8.0:
# addon-unicode11.js from the npm package, under share/xterm.js/, and its MIT licence under
# share/doc/xterm-js-addon-unicode11/, which the licence requires. Nothing to compile: the package
# carries the built files.
set -euo pipefail

: "${CVC_SOURCE_DIR:?CVC_SOURCE_DIR must be set}"
: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"

DEST="${CVC_INSTALL_DIR}/share/xterm.js"
DOC="${CVC_INSTALL_DIR}/share/doc/xterm-js-addon-unicode11"
install -d "${DEST}" "${DOC}"
install -m 0644 "${CVC_SOURCE_DIR}/lib/addon-unicode11.js" "${DEST}/addon-unicode11.js"
install -m 0644 "${CVC_SOURCE_DIR}/LICENSE" "${DOC}/LICENSE"
echo "cvcpkg: installed addon-unicode11.js -> ${DEST}"
