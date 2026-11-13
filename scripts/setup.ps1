$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
py -3 scripts/check_environment.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
py -3 scripts/verify.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Output 'Environment ready. Run claude, then type Start implementing.'
