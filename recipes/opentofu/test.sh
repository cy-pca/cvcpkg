#!/usr/bin/env bash
# recipes/opentofu/test.sh — smoke test the staged tofu.
#
#  1. `tofu version` reports the pinned release.
#  2. init + validate + apply + destroy of a configuration that uses only the
#     built-in terraform_data resource, so no provider is downloaded.  The
#     CLI configuration forbids the registry outright: a run that tried to
#     reach it would fail.
set -euo pipefail

: "${CVC_INSTALL_DIR:?CVC_INSTALL_DIR must be set}"
EXPECT_VER="1.13.12"

echo "-- opentofu smoke test (${CVC_PLATFORM:-native}) --"

TOFU="${CVC_INSTALL_DIR}/bin/tofu"
[ -x "${TOFU}" ] || { echo "FAIL: ${TOFU} missing or not executable"; exit 1; }

T="$(mktemp -d)"
trap 'rm -rf "${T}"' EXIT
export HOME="${T}/home" TF_IN_AUTOMATION=1 CHECKPOINT_DISABLE=1 TF_PLUGIN_CACHE_DIR=
mkdir -p "${HOME}"
cat > "${T}/tofurc" <<'EOF'
provider_installation {
  direct {
    exclude = ["*/*/*"]
  }
}
EOF
export TF_CLI_CONFIG_FILE="${T}/tofurc"

ver="$("${TOFU}" version)"
ver="${ver%%$'\n'*}"   # first line; no `| head -1` under pipefail (SIGPIPE)
echo "  ${ver}"
[ "${ver}" = "OpenTofu v${EXPECT_VER}" ] || { echo "FAIL: expected OpenTofu v${EXPECT_VER}"; exit 1; }

mkdir -p "${T}/cfg" && cd "${T}/cfg"
cat > main.tf <<'EOF'
terraform {
  required_version = "= 1.13.12"
}

variable "name" {
  type    = string
  default = "cvcpkg"
}

resource "terraform_data" "greeting" {
  input = "hello, ${var.name}"
}

output "greeting" {
  value = terraform_data.greeting.output
}
EOF
"${TOFU}" init -input=false -no-color >/dev/null
"${TOFU}" validate -no-color
"${TOFU}" apply -input=false -auto-approve -no-color >/dev/null
out="$("${TOFU}" output -raw greeting)"
[ "${out}" = "hello, cvcpkg" ] || { echo "FAIL: output is '${out}'"; exit 1; }
echo "  OK: init + apply with local state, output '${out}'"
"${TOFU}" destroy -input=false -auto-approve -no-color >/dev/null
[ "$("${TOFU}" state list | wc -l)" -eq 0 ] || { echo "FAIL: state not empty after destroy"; exit 1; }
echo "  OK: destroy left an empty state"

echo "-- opentofu smoke test passed --"
