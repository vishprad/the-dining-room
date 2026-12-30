param([ValidateRange(1,65535)][int]$Port = 8000)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$existing = Join-Path $PSScriptRoot '..\restaurant-mvp\.venv\Scripts\python.exe'
$local = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (Test-Path $local) { $python = $local }
elseif (Test-Path $existing) { $python = $existing }
else {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Python environment creation failed' }
    $python = $local
    & $python -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
}
Write-Host "Customer: http://127.0.0.1:$Port/t/4"
Write-Host "Staff: http://127.0.0.1:$Port/staff"
Write-Host "Forecast dashboard: http://127.0.0.1:$Port/staff/forecast.html"
& $python -m uvicorn backend.app:app --host 127.0.0.1 --port $Port
