$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

$PythonExe = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$SourceDb = Join-Path $ProjectRoot "backend\data\sabari_mitra.db"
$BackupDir = Join-Path $ProjectRoot "backend\data\backups"
New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null

$Timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$BackupDb = Join-Path $BackupDir "sabari_mitra_$Timestamp.db"

& $PythonExe -c "import sqlite3; src=sqlite3.connect(r'$SourceDb'); dst=sqlite3.connect(r'$BackupDb'); src.backup(dst); dst.close(); src.close(); print('Backup created:', r'$BackupDb')"
