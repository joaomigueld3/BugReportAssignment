# setup.ps1: prepara o ambiente no Windows (venv + dependências + pasta do dump).
# Uso (PowerShell, na raiz do projeto):  .\setup.ps1
# Se a execução de scripts estiver bloqueada:  powershell -ExecutionPolicy Bypass -File .\setup.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path .venv\Scripts\python.exe)) {
    if (Get-Command py -ErrorAction SilentlyContinue) { py -3 -m venv .venv } else { python -m venv .venv }
}
& .venv\Scripts\python.exe -m pip install --upgrade pip
& .venv\Scripts\python.exe -m pip install -r requirements.txt

# O 01_restore.py lê data/raw/SQL_BugDatabase_Dump.7z (cópia do arquivo versionado na raiz).
New-Item -ItemType Directory -Force data\raw, data\interim | Out-Null
if (-not (Test-Path data\raw\SQL_BugDatabase_Dump.7z)) {
    Copy-Item SQL_BugDatabase_Dump.7z data\raw\
}

Write-Host "`nPronto. Para rodar toda a analise:`n  .venv\Scripts\python scripts\run_all.py"
