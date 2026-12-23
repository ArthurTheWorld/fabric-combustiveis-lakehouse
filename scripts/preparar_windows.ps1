# Prepara a execucao no Windows sem Docker e sem instalar nada no sistema.
# Tudo fica em .ferramentas e .venv, dentro do projeto. Requer o uv: https://docs.astral.sh/uv
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'  # deixa o Expand-Archive mais rapido
Set-Location (Split-Path $PSScriptRoot)

$java = '.ferramentas\java'
if (-not (Test-Path $java)) {
    New-Item -ItemType Directory -Force '.ferramentas' | Out-Null
    $url = 'https://github.com/adoptium/temurin21-binaries/releases/download/jdk-21.0.13.1%2B2/OpenJDK21U-jre_x64_windows_hotspot_21.0.13.1_2.zip'
    $sha = 'e15ee1e54a5a3b38027a09cedfa87bc3348d7dd3ce50866dd3d9671d7fffc6c1'
    # curl.exe vem no Windows e e bem mais rapido que o Invoke-WebRequest do PowerShell 5.1.
    curl.exe -sSfL --retry 3 -o '.ferramentas\jre.zip' $url
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao baixar o Java.' }
    if ((Get-FileHash '.ferramentas\jre.zip' -Algorithm SHA256).Hash -ne $sha) { throw 'SHA-256 do Java nao confere.' }
    Expand-Archive '.ferramentas\jre.zip' '.ferramentas\jre' -Force
    Move-Item (Get-ChildItem '.ferramentas\jre' -Directory | Select-Object -First 1).FullName $java
    Remove-Item '.ferramentas\jre', '.ferramentas\jre.zip' -Recurse
}

$env:UV_PYTHON_INSTALL_DIR = Join-Path (Get-Location) '.ferramentas\python'
if (-not (Test-Path '.venv')) {
    uv python install 3.13 --no-bin
    uv venv --python 3.13 --managed-python .venv
}
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Falha ao instalar os pacotes.' }
.venv\Scripts\python.exe scripts\baixar_jars.py
if ($LASTEXITCODE -ne 0) { throw 'Falha ao baixar os JARs.' }
Write-Output 'Pronto. Rode: .venv\Scripts\python.exe -m pytest'
