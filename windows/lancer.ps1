# Ouvre PEA Radar : démarre le serveur en arrière-plan s'il ne tourne pas déjà, puis ouvre
# l'appli dans sa propre fenêtre (Edge en mode application, sinon le navigateur par défaut).
# Le serveur continue après la fermeture de la fenêtre, pour que le scan planifié tourne ;
# « Arrêter PEA Radar » (menu Démarrer) le coupe.
param([switch]$SansFenetre)  # démarrage de session : serveur seulement
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'commun.ps1')

if (-not (Test-EnLigne)) {
    $pythonw = Join-Path $Backend '.venv\Scripts\pythonw.exe'
    if (-not (Test-Path $pythonw) -or -not (Test-Path (Join-Path $Racine 'frontend\dist\index.html'))) {
        Show-Message "PEA Radar n'est pas installé : double-cliquez sur « Installer PEA Radar » dans le dossier windows du projet." 'Error'
        exit 1
    }
    # pythonw : aucune fenêtre console ; journaux dans %LOCALAPPDATA%\PEA Radar\serveur.log
    Start-Process -FilePath $pythonw -WorkingDirectory $Backend `
        -ArgumentList "`"$(Join-Path $PSScriptRoot 'serveur.py')`"", $Port
    $limite = (Get-Date).AddSeconds(120)  # le premier démarrage applique les migrations
    while (-not (Test-EnLigne)) {
        if ((Get-Date) -gt $limite) {
            Show-Message "Le serveur ne répond pas. Journal : $Journaux\serveur.log" 'Error'
            exit 1
        }
        Start-Sleep -Milliseconds 500
    }
}

if ($SansFenetre) { exit 0 }
try {
    Start-Process 'msedge' -ArgumentList "--app=$Url"
} catch {
    Start-Process $Url
}
