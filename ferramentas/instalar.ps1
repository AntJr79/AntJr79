# Instalador do editor no Windows. Uso: instalar.bat [-Modelo small|medium|large-v3]
param([string]$Modelo = "medium")
$ErrorActionPreference = "Stop"
$Raiz = Split-Path -Parent $PSScriptRoot
Set-Location $Raiz
Write-Host "== Editor de videos verticais: preparando o ambiente em $Raiz ==" -ForegroundColor Cyan

# 1) Python 3.10 a 3.14 (testado em 3.12 e 3.14)
function Achar-Python {
  foreach ($c in @("py -3.12", "py -3.13", "py -3.14", "py -3.11", "py -3.10", "python", "py")) {
    try {
      $v = & cmd /c "$c -c ""import sys;print(*sys.version_info[:2],sep='.')""" 2>$null
      if ($LASTEXITCODE -eq 0 -and "$v" -match '^3\.(1[0-4])$') { return @($c, "$v") }
    } catch {}
  }
  return $null
}
$r = Achar-Python
if (-not $r -and (Get-Command winget -ErrorAction SilentlyContinue)) {
  Write-Host "Python 3.10 a 3.14 nao encontrado. Instalando o Python 3.12 pelo winget..." -ForegroundColor Yellow
  & winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
  $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
  $r = Achar-Python
}
if (-not $r) {
  Write-Host "Python 3.10 a 3.14 nao encontrado." -ForegroundColor Red
  Write-Host "Instale o Python 3.12 em python.org (marque 'Add python.exe to PATH') e rode instalar.bat de novo."
  exit 1
}
$py, $v = $r
Write-Host "Python: $py ($v)"
if ($Raiz -match 'OneDrive') {
  Write-Host "Aviso: a pasta esta dentro do OneDrive. Se a instalacao ficar lenta ou der erro de arquivo bloqueado," -ForegroundColor Yellow
  Write-Host "       mova o projeto para C:\editor_videos e rode instalar.bat de la." -ForegroundColor Yellow
}

# 2) Ambiente virtual + dependencias
if (-not (Test-Path ".venv\Scripts\python.exe")) { & cmd /c "$py -m venv .venv" }
& .venv\Scripts\python.exe -m pip install --upgrade pip | Out-Null
& .venv\Scripts\python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { Write-Host "Falha ao instalar dependencias." -ForegroundColor Red; exit 1 }

# 3) FFmpeg / ffprobe (PATH ou ferramentas\ffmpeg\bin)
$temFF = (Get-Command ffmpeg -ErrorAction SilentlyContinue) -and (Get-Command ffprobe -ErrorAction SilentlyContinue)
if (-not $temFF -and -not (Test-Path "ferramentas\ffmpeg\bin\ffmpeg.exe")) {
  Write-Host "Baixando FFmpeg (build essentials de gyan.dev) para ferramentas\ffmpeg ..."
  $zip = Join-Path $env:TEMP "ffmpeg-essentials.zip"
  try {
    Invoke-WebRequest "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" -OutFile $zip
    $tmp = Join-Path $env:TEMP "ffmpeg-extr"
    if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
    Expand-Archive $zip -DestinationPath $tmp
    $dir = Get-ChildItem $tmp -Directory | Select-Object -First 1
    New-Item -ItemType Directory -Force "ferramentas\ffmpeg" | Out-Null
    Copy-Item "$($dir.FullName)\bin" "ferramentas\ffmpeg\" -Recurse -Force
  } catch {
    Write-Host "Nao foi possivel baixar. Alternativa: winget install -e --id Gyan.FFmpeg (e reabra o terminal)." -ForegroundColor Yellow
  }
}

# 4) Modelo de transcricao (baixado uma vez; depois funciona offline)
Write-Host "Baixando o modelo de transcricao '$Modelo' (uma vez; pode demorar)..."
& .venv\Scripts\python.exe -c "from faster_whisper import WhisperModel; WhisperModel('$Modelo', device='cpu', compute_type='int8'); print('modelo ok')"

# 5) Pastas e teste rapido
foreach ($d in @("entrada", "apoio", "saida")) { New-Item -ItemType Directory -Force $d | Out-Null }
& .venv\Scripts\python.exe -m editor formatos

# 6) Aplicativo com janelas: confere o tkinter e cria o atalho na area de trabalho
$temTk = $true
try { & .venv\Scripts\python.exe -c "import tkinter" 2>$null; if ($LASTEXITCODE -ne 0) { $temTk = $false } } catch { $temTk = $false }
if (-not $temTk) {
  Write-Host "Aviso: o Python instalado nao tem o tkinter (janelas). Reinstale o Python marcando 'tcl/tk and IDLE'." -ForegroundColor Yellow
} else {
  try {
    $desk = [Environment]::GetFolderPath("Desktop")
    $sh = New-Object -ComObject WScript.Shell
    $lnk = $sh.CreateShortcut((Join-Path $desk "Editor de Videos.lnk"))
    $lnk.TargetPath = (Join-Path $Raiz ".venv\Scripts\pythonw.exe")
    $lnk.Arguments = "-m editor.app"
    $lnk.WorkingDirectory = $Raiz
    $lnk.Description = "Editor de videos verticais (Reels, Shorts, TikTok)"
    $lnk.Save()
    Write-Host "Atalho 'Editor de Videos' criado na area de trabalho."
  } catch {
    Write-Host "Nao foi possivel criar o atalho. Use 'Editor de Videos.bat' na pasta do projeto." -ForegroundColor Yellow
  }
}
Write-Host "`nPronto. Abra o atalho 'Editor de Videos' (ou Editor de Videos.bat) para editar pelo aplicativo" -ForegroundColor Green
