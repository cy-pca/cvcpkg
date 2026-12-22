#!/usr/bin/env bash
# recipes/terraform-provider-incus/test.sh — `tofu init` from the mirror.
#
#  1. With a CLI configuration that allows only this package's
#     filesystem_mirror (no registry), `tofu init` installs lxc/incus 1.2.1 and
#     .terraform.lock.hcl pins that version.
#  2. A mirror install records only an h1: hash ("unauthenticated"), so the
#     test then writes the lock file a team would commit, holding just the zh:
#     hash (the zip's sha256, the value in upstream's signed SHA256SUMS): init
#     accepts the mirror's zip against it, and refuses it against a wrong one.
#  3. `tofu validate` loads the provider's schema: a configuration with an
#     incus_network and an incus_instance validates, and a misspelt argument
#     is rejected by the provider.  No Incus server is contacted.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
EXPECT_VER="1.2.1"

echo "-- terraform-provider-incus smoke test (${CVC_PLATFORM:-native}) --"

TOFU="$(command -v tofu || true)"
[ -n "${TOFU}" ] || TOFU="${CVC_BUILD_PREFIX:-}/bin/tofu"
[ -x "${TOFU}" ] || { echo "FAIL: no tofu (opentofu is a build dependency)"; exit 1; }

PLUGINS="${CVC_INSTALL_DIR}/share/opentofu/plugins"
zip="$(ls "${PLUGINS}"/registry.opentofu.org/lxc/incus/terraform-provider-incus_${EXPECT_VER}_*.zip)"
[ -f "${zip}" ] || { echo "FAIL: no provider zip under ${PLUGINS}"; exit 1; }
if command -v sha256sum >/dev/null 2>&1; then
    zip_sha="$(sha256sum < "${zip}" | awk '{print $1}')"
else
    zip_sha="$(shasum -a 256 < "${zip}" | awk '{print $1}')"
fi

T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
export HOME="${T}/home" TF_IN_AUTOMATION=1 CHECKPOINT_DISABLE=1 TF_PLUGIN_CACHE_DIR=
mkdir -p "${HOME}"
cat > "${T}/tofurc" <<EOF
provider_installation {
  filesystem_mirror {
    path    = "${PLUGINS}"
    include = ["registry.opentofu.org/lxc/incus"]
  }
  direct {
    exclude = ["*/*/*"]
  }
}
EOF
export TF_CLI_CONFIG_FILE="${T}/tofurc"

mkdir -p "${T}/cfg" && cd "${T}/cfg"
cat > main.tf <<'EOF'
terraform {
  required_providers {
    incus = {
      source  = "lxc/incus"
      version = "= 1.2.1"
    }
  }
}

provider "incus" {}

resource "incus_network" "lab" {
  name = "cvcpkg-test"
  config = {
    "ipv4.address" = "10.250.0.1/24"
    "ipv4.nat"     = "false"
    "ipv6.address" = "none"
  }
}

resource "incus_instance" "vm" {
  name  = "cvcpkg-test"
  image = "images:debian/12"
  type  = "virtual-machine"
  config = {
    "limits.cpu"    = 2
    "limits.memory" = "2GiB"
  }
  device {
    name       = "eth0"
    type       = "nic"
    properties = { network = incus_network.lab.name }
  }
}
EOF
"${TOFU}" init -input=false -no-color | grep -E 'Installing|Installed' | sed 's/^/  /'
grep -q "version     = \"${EXPECT_VER}\"" .terraform.lock.hcl \
    || { cat .terraform.lock.hcl; echo "FAIL: lock file does not pin ${EXPECT_VER}"; exit 1; }
echo "  OK: lock file pins ${EXPECT_VER}"

lock_zh() {  # $1 = the one zh: hash to pin
    printf 'provider "registry.opentofu.org/lxc/incus" {\n  version     = "%s"\n  constraints = "%s"\n  hashes = [\n    "zh:%s",\n  ]\n}\n' \
        "${EXPECT_VER}" "${EXPECT_VER}" "$1" > .terraform.lock.hcl
    rm -rf .terraform
}
lock_zh "${zip_sha}"
"${TOFU}" init -input=false -no-color >/dev/null
echo "  OK: init from the mirror against a lock file holding only zh:${zip_sha}"
lock_zh "0000000000000000000000000000000000000000000000000000000000000000"
if out="$("${TOFU}" init -input=false -no-color 2>&1)"; then
    echo "FAIL: init accepted the mirror's zip against a wrong zh: hash"; exit 1
fi
case "${out}" in
    *"doesn't match any of the checksums"*) echo "  OK: init refuses the zip against a wrong zh: hash" ;;
    *) echo "${out}"; echo "FAIL: unexpected init error"; exit 1 ;;
esac
lock_zh "${zip_sha}"
"${TOFU}" init -input=false -no-color >/dev/null

"${TOFU}" validate -no-color | sed 's/^/  /'

sed -i.bak 's/^  image = /  imagez = /' main.tf
if out="$("${TOFU}" validate -no-color 2>&1)"; then
    echo "FAIL: validate accepted an unknown argument"; exit 1
fi
case "${out}" in
    *"imagez"*) echo "  OK: the provider schema rejects an unknown argument" ;;
    *) echo "${out}"; echo "FAIL: unexpected validate error"; exit 1 ;;
esac

echo "-- terraform-provider-incus smoke test passed --"
