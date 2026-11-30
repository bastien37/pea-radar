# Installe (ou met à jour) PEA Radar comme appli Windows : dépendances Python, front compilé,
# raccourcis sur le Bureau et dans le menu Démarrer, tâche planifiée du scan quotidien.
# À relancer après chaque « git pull ».
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'commun.ps1')
$Frontend = Join-Path $Racine 'frontend'

function Write-Etape([string]$Texte) { Write-Host "`n==> $Texte" -ForegroundColor Cyan }
function Assert-Ok([string]$Quoi) { if ($LASTEXITCODE -ne 0) { throw "$Quoi a échoué" } }

try {
    if (Stop-Serveur) { Write-Host 'Serveur PEA Radar arrêté pour la mise à jour.' }

    Write-Etape 'uv'
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
        Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
        $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
    }

    Write-Etape 'Dépendances Python'
    Push-Location $Backend
    uv sync --locked --no-dev
    Assert-Ok 'uv sync'
    if (-not (Test-Path '.env')) {
        Copy-Item '.env.example' '.env'
        Write-Host 'backend\.env créé : renseignez OPENROUTER_API_KEY pour l''analyse des actualités.' -ForegroundColor Yellow
    }
    Pop-Location

    Write-Etape 'Compilation de l''interface'
    if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
        throw 'Node.js est nécessaire pour compiler l''interface : installez-le depuis https://nodejs.org puis relancez.'
    }
    Push-Location $Frontend
    npm.cmd ci --no-audit --no-fund
    Assert-Ok 'npm ci'
    npm.cmd run build
    Assert-Ok 'La compilation'
    Pop-Location

    Write-Etape 'Raccourcis'
    $shell = New-Object -ComObject WScript.Shell
    $powershell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $icone = Join-Path $PSScriptRoot 'pea-radar.ico'
    function New-Raccourci([string]$Chemin, [string]$Script, [string]$Description, [string]$Options = '') {
        $lnk = $shell.CreateShortcut($Chemin)
        $lnk.TargetPath = $powershell
        $lnk.Arguments = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$(Join-Path $PSScriptRoot $Script)`" $Options".Trim()
        $lnk.WorkingDirectory = $Racine
        $lnk.IconLocation = "$icone,0"
        $lnk.WindowStyle = 7  # réduit : la console PowerShell ne fait que passer
        $lnk.Description = $Description
        $lnk.Save()
    }
    $menu = Join-Path ([Environment]::GetFolderPath('Programs')) 'PEA Radar'
    New-Item -ItemType Directory -Force $menu | Out-Null
    New-Raccourci (Join-Path ([Environment]::GetFolderPath('Desktop')) 'PEA Radar.lnk') 'lancer.ps1' 'Ouvrir PEA Radar'
    New-Raccourci (Join-Path $menu 'PEA Radar.lnk') 'lancer.ps1' 'Ouvrir PEA Radar'
    New-Raccourci (Join-Path $menu 'Arrêter PEA Radar.lnk') 'arreter.ps1' 'Arrêter le serveur PEA Radar'

    # Ancienne option : serveur lancé à l'ouverture de session (le scan ne dépend plus du serveur).
    $demarrage = Join-Path ([Environment]::GetFolderPath('Startup')) 'PEA Radar.lnk'
    if (Test-Path $demarrage) { Remove-Item $demarrage }

    Write-Etape 'Scan quotidien (Planificateur de tâches)'
    # Jours ouvrés à 18 h 30, rattrapé au démarrage du PC s'il était éteint, même appli fermée.
    $tache = 'PEA Radar - scan quotidien'
    $action = New-ScheduledTaskAction -Execute (Join-Path $Backend '.venv\Scripts\pythonw.exe') `
        -Argument "`"$(Join-Path $PSScriptRoot 'scan_quotidien.py')`"" -WorkingDirectory $Backend
    $declencheur = New-ScheduledTaskTrigger -Weekly -At '18:30' `
        -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday
    $reglages = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 2)
    $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive
    try {
        Register-ScheduledTask -TaskName $tache -Action $action -Trigger $declencheur -Settings $reglages `
            -Principal $principal -Description 'Scan PEA Radar (journal : %LOCALAPPDATA%\PEA Radar\scan.log)' `
            -Force | Out-Null
        Write-Host "Tâche « $tache » enregistrée (jours ouvrés, 18 h 30)."
        $reponse = Read-Host "`nLancer un scan maintenant ? Le premier télécharge 15 ans de cours (quelques minutes). (o/N)"
        if ($reponse -match '^[oOyY]') {
            Start-ScheduledTask -TaskName $tache
            Write-Host "Scan lancé en arrière-plan ; résultats dans l'appli une fois terminé."
        }
    } catch {
        Write-Host "Tâche planifiée non créée ($($_.Exception.Message)). Scan manuel possible :" -ForegroundColor Yellow
        Write-Host "  cd `"$Backend`" ; .venv\Scripts\python.exe -m app.daily_scan" -ForegroundColor Yellow
    }

    Write-Host "`nPEA Radar est installé : double-cliquez sur l'icône « PEA Radar » du Bureau." -ForegroundColor Green
} catch {
    Write-Host "`nÉchec : $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
