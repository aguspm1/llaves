# run_django.ps1
$ErrorActionPreference = "Stop"

# 1. Ir a la carpeta del proyecto (ajusta la ruta si el script está en otro lado)
$ProjectPath = $PSScriptRoot
Set-Location $ProjectPath

# 2. Activar el entorno virtual (.venv o venv)
if (Test-Path ".\.venv\Scripts\Activate.ps1") {
    . .\.venv\Scripts\Activate.ps1
} elseif (Test-Path ".\venv\Scripts\Activate.ps1") {
    . .\venv\Scripts\Activate.ps1
} else {
    Write-Warning "No se encontro un entorno virtual (.venv o venv). Usando el Python global."
}

# 3. Configurar puerto y URL
$DjangoPort = "8000"
$DjangoUrl  = "http://127.0.0.1:$DjangoPort"

# 4. Abrir el navegador en segundo plano tras una breve espera
Start-Job -ScriptBlock {
    param($url)
    Start-Sleep -Seconds 2
    Start-Process $url
} -ArgumentList $DjangoUrl | Out-Null

# 5. Levantar el servidor de Django
Write-Host "Iniciando servidor Django en $DjangoUrl ..." -ForegroundColor Green
python manage.py runserver "127.0.0.1:$DjangoPort"