# Installe (ou met à jour) PEA Radar comme appli Windows : dépendances Python, front compilé,
# raccourcis sur le Bureau et dans le menu Démarrer. À relancer après chaque « git pull ».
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

    $demarrage = Join-Path ([Environment]::GetFolderPath('Startup')) 'PEA Radar.lnk'
    $actif = Test-Path $demarrage
    $choix = if ($actif) { 'O/n' } else { 'o/N' }
    $reponse = Read-Host "`nLancer le serveur à chaque ouverture de session, pour que le scan planifié tourne ? ($choix)"
    $oui = if ($reponse) { $reponse -match '^[oOyY]' } else { $actif }
    if ($oui) {
        New-Raccourci $demarrage 'lancer.ps1' 'Serveur PEA Radar' '-SansFenetre'
        Write-Host 'Démarrage automatique activé.'
    } elseif (Test-Path $demarrage) {
        Remove-Item $demarrage
        Write-Host 'Démarrage automatique désactivé.'
    }

    Write-Host "`nPEA Radar est installé : double-cliquez sur l'icône « PEA Radar » du Bureau." -ForegroundColor Green
} catch {
    Write-Host "`nÉchec : $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
