# recipes/odfpy-cp313t/build.ps1 — build odfpy 1.4.1 FROM SOURCE (hand-written; see build.sh).
# Windows counterpart of build.sh; same contract (see that file for the why).
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\..\_common\python-wheel.ps1"

$py = Get-CvcPythonExe
Write-Output "odfpy-cp313t: building with $py"

# Bridge the build-only PEP-517 backend (depends.build -> CVC_BUILD_PREFIX) onto
# the interpreter's import path; --no-build-isolation cannot fetch it.
if ($env:CVC_BUILD_PREFIX) {
    $sp = Join-Path $env:CVC_BUILD_PREFIX 'Lib\site-packages'
    $env:PYTHONPATH = if ($env:PYTHONPATH) { "$sp;$env:PYTHONPATH" } else { $sp }
}

$root = if ($env:CVC_BUILD_DIR) { $env:CVC_BUILD_DIR } else { $env:CVC_SOURCE_DIR }
$wheelhouse = Join-Path $root 'wheelhouse'
New-Item -ItemType Directory -Force -Path $wheelhouse | Out-Null
& $py -m pip wheel --no-build-isolation --no-deps --no-index --no-cache-dir `
    --wheel-dir $wheelhouse $env:CVC_SOURCE_DIR
if ($LASTEXITCODE -ne 0) { throw "odfpy-cp313t: pip wheel failed ($LASTEXITCODE)" }

$wheel = Get-ChildItem -Path $wheelhouse -Filter '*.whl' -File | Select-Object -First 1
if (-not $wheel) { throw "odfpy-cp313t: no wheel produced under $wheelhouse" }
Write-Output "odfpy-cp313t: built $($wheel.Name)"

& $py -m pip install --no-index --no-deps --no-compile --ignore-installed `
    --prefix $env:CVC_INSTALL_DIR $wheel.FullName
if ($LASTEXITCODE -ne 0) { throw "odfpy-cp313t: pip install failed ($LASTEXITCODE)" }

# The check must exercise the runtime closure, not the build-only backend.
$env:PYTHONPATH = ''
Invoke-CvcPythonCheck 'import io; from odf.namespaces import TOOLSVERSION; from odf.opendocument import OpenDocumentSpreadsheet, load; from odf.table import Table, TableRow, TableCell; from odf.text import P; assert TOOLSVERSION == ''ODFPY/1.4.1'', TOOLSVERSION; d = OpenDocumentSpreadsheet(); t = Table(name=''Racks''); r = TableRow(); c = TableCell(valuetype=''string''); c.addElement(P(text=''R01'')); r.addElement(c); t.addElement(r); d.spreadsheet.addElement(t); b = io.BytesIO(); d.write(b); b.seek(0); t = load(b).spreadsheet.getElementsByType(Table)[0]; assert t.getAttribute(''name'') == ''Racks'', t.getAttribute(''name''); assert str(t.getElementsByType(TableCell)[0]) == ''R01'', str(t)'
