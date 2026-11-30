# Ouvre PEA Radar : démarre le serveur en arrière-plan s'il ne tourne pas déjà, puis ouvre
# l'appli dans sa propre fenêtre (Edge en mode application, sinon le navigateur par défaut).
# Le serveur continue après la fermeture de la fenêtre ; « Arrêter PEA Radar » (menu Démarrer)
# le coupe. Le scan quotidien, lui, est lancé par le Planificateur de tâches (installer.ps1).
param([switch]$SansFenetre)  # démarrage de session : serveur seulement
$ErrorActionPreference = 'Stop'
$journalLanceur = Join-Path $env:LOCALAPPDATA 'PEA Radar\lanceur.log'

trap {
    # La fenêtre PowerShell est cachée : toute erreur doit être affichée et journalisée.
    $msg = "Erreur au lancement de PEA Radar :`n$($_.Exception.Message)"
    New-Item -ItemType Directory -Force (Split-Path $journalLanceur) | Out-Null
    "$(Get-Date -Format s) $msg`n$($_.ScriptStackTrace)" | Add-Content $journalLanceur
    Add-Type -AssemblyName PresentationFramework
    [System.Windows.MessageBox]::Show($msg, 'PEA Radar', 'OK', 'Error') | Out-Null
    exit 1
}

. (Join-Path $PSScriptRoot 'commun.ps1')
$script = Join-Path $PSScriptRoot 'serveur.py'

function Get-ServeurEnDemarrage {
    Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe'" |
        Where-Object { $_.CommandLine -like '*serveur.py*' }
}

function Show-Attente {
    Add-Type -AssemblyName System.Windows.Forms
    $f = New-Object System.Windows.Forms.Form
    $f.Text = 'PEA Radar'
    $f.Size = New-Object System.Drawing.Size(340, 120)
    $f.StartPosition = 'CenterScreen'
    $f.FormBorderStyle = 'FixedToolWindow'
    $f.TopMost = $true
    $l = New-Object System.Windows.Forms.Label
    $l.Text = "Démarrage de PEA Radar…`nLe premier lancement peut prendre une minute."
    $l.Dock = 'Fill'
    $l.TextAlign = 'MiddleCenter'
    $f.Controls.Add($l)
    $f.Show()
    [System.Windows.Forms.Application]::DoEvents()
    return $f
}

if (-not (Test-EnLigne)) {
    $pythonw = Join-Path $Backend '.venv\Scripts\pythonw.exe'
    if (-not (Test-Path $pythonw) -or -not (Test-Path (Join-Path $Racine 'frontend\dist\index.html'))) {
        Show-Message "PEA Radar n'est pas installé : double-cliquez sur « Installer PEA Radar » dans le dossier windows du projet." 'Error'
        exit 1
    }
    $attente = if ($SansFenetre) { $null } else { Show-Attente }
    # Un second clic pendant le démarrage ne relance pas un deuxième serveur.
    $proc = $null
    if (-not (Get-ServeurEnDemarrage)) {
        # pythonw : aucune fenêtre console ; journaux dans %LOCALAPPDATA%\PEA Radar\serveur.log
        $proc = Start-Process -FilePath $pythonw -WorkingDirectory $Backend -PassThru `
            -ArgumentList "`"$script`"", $Port
    }
    $limite = (Get-Date).AddSeconds(180)
    while (-not (Test-EnLigne)) {
        if ($attente) { [System.Windows.Forms.Application]::DoEvents() }
        $journal = Join-Path $Journaux 'serveur.log'
        if (($proc -and $proc.HasExited) -or (Get-Date) -gt $limite) {
            if ($attente) { $attente.Close() }
            $fin = if (Test-Path $journal) { (Get-Content $journal -Tail 8) -join "`n" } else { '(journal vide)' }
            Show-Message "Le serveur n'a pas démarré.`n`n$fin`n`nJournal complet : $journal" 'Error'
            exit 1
        }
        Start-Sleep -Milliseconds 300
    }
    if ($attente) { $attente.Close() }
}

if ($SansFenetre) { exit 0 }
try {
    Start-Process 'msedge' -ArgumentList "--app=$Url"
} catch {
    Start-Process $Url
}
