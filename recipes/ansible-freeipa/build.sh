#!/usr/bin/env bash
# recipes/ansible-freeipa/build.sh — install the freeipa.ansible_freeipa
# collection where ansible-core finds it.
#
# The Galaxy tarball (sha256-checked by cvcpkg, extracted into CVC_SOURCE_DIR)
# is copied unchanged to share/ansible/collections/ansible_collections/
# freeipa/ansible_freeipa/: the layout `ansible-galaxy collection install`
# writes, minus the .info directory it keeps for later Galaxy queries.  Every
# file stays, because `ansible-galaxy collection verify` checks the tree
# against FILES.json.  Nothing is compiled; the modules run on the managed
# machines.
set -euo pipefail

: "${CVC_SOURCE_DIR:?CVC_SOURCE_DIR must be set}"
: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
VER="1.18.0"

for f in MANIFEST.json FILES.json; do
    [ -f "${CVC_SOURCE_DIR}/${f}" ] || { echo "ansible-freeipa: no ${f} in ${CVC_SOURCE_DIR}" >&2; exit 1; }
done
grep -q "\"version\": \"${VER}\"" "${CVC_SOURCE_DIR}/MANIFEST.json" \
    || { echo "ansible-freeipa: MANIFEST.json is not version ${VER}" >&2; exit 1; }

DEST="${CVC_INSTALL_DIR}/share/ansible/collections/ansible_collections/freeipa/ansible_freeipa"
rm -rf "${DEST}"
mkdir -p "${DEST}"
# cp -R, not -a: the copy needs the tree and its modes, and -a's ownership and
# timestamps are not ours to keep (the packer normalises them).
cp -R "${CVC_SOURCE_DIR}/." "${DEST}/"

LIC="${CVC_INSTALL_DIR}/share/licenses/ansible-freeipa"
DOC="${CVC_INSTALL_DIR}/share/doc/ansible-freeipa"
mkdir -p "${LIC}" "${DOC}"
install -m 0644 "${CVC_SOURCE_DIR}/COPYING" "${LIC}/COPYING"
cat > "${DOC}/SOURCE" <<EOF
ansible-freeipa ${VER} is the collection freeipa.ansible_freeipa ${VER} as
Galaxy serves it (freeipa-ansible_freeipa-${VER}.tar.gz, the sha256 pinned in
cvcpkg's recipes/ansible-freeipa/recipe.yaml), unchanged, installed under
share/ansible/collections/ansible_collections/freeipa/ansible_freeipa/.
Upstream: https://github.com/freeipa/ansible-freeipa (tag v${VER}).
EOF
