param([switch]$AllowEdits)
$ErrorActionPreference = 'Stop'
$phase = Split-Path -Parent $PSScriptRoot
Set-Location $phase
$python = Join-Path $phase '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { throw "Missing Python environment: $python" }
if ($AllowEdits) {
  Write-Host '[HCI Content] Teacher content API 127.0.0.1:8771 - EDITING ENABLED (adult session).'
  & $python 'backend\content_api.py' --allow-edits
} else {
  Write-Host '[HCI Content] Teacher content API 127.0.0.1:8771 - read-only.'
  & $python 'backend\content_api.py'
}
