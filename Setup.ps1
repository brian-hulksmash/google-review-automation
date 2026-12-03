$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 x64 is required.' }
}
& '.\.venv\Scripts\python.exe' -c 'import sys,struct; sys.exit(0 if sys.version_info[:2] == (3,12) and struct.calcsize("P") == 8 else 1)'
if ($LASTEXITCODE -ne 0) { throw 'This release is tested with Python 3.12 x64. Install it and create a Python 3.12 virtual environment.' }
& '.\.venv\Scripts\python.exe' -m pip install --require-hashes -r requirements.lock
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
if (-not (Test-Path -LiteralPath 'data\settings.json')) {
    & '.\.venv\Scripts\python.exe' manage.py setup
    if ($LASTEXITCODE -ne 0) { throw 'Setup failed.' }
}
Write-Host 'Ready. Run .\Start.ps1 to open the app.'
