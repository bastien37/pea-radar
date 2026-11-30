# Ouvre PEA Radar dans sa propre fenêtre et arrête le serveur quand on la ferme :
# rien ne tourne en arrière-plan une fois l'appli fermée.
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
# Profil Edge réservé à l'appli : on sait ainsi quand sa fenêtre est fermée (et la session
# de connexion y est conservée d'un lancement à l'autre).
$profilEdge = Join-Path $Journaux 'edge'

function Get-FenetresAppli {
    Get-CimInstance Win32_Process -Filter "Name = 'msedge.exe'" |
        Where-Object { $_.CommandLine -like "*$profilEdge*" }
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

function Open-Fenetre {
    New-Item -ItemType Directory -Force $profilEdge | Out-Null
    try {
        Start-Process 'msedge' -ArgumentList "--app=$Url", "--user-data-dir=`"$profilEdge`"",
            '--no-first-run', '--no-default-browser-check'
        return $true
    } catch {
        Start-Process $Url  # pas d'Edge : navigateur par défaut, fermeture non détectable
        return $false
    }
}

# Appli déjà ouverte : on remet simplement sa fenêtre au premier plan (nouvelle fenêtre).
if (Test-EnLigne) {
    Open-Fenetre | Out-Null
    exit 0
}

$pythonw = Join-Path $Backend '.venv\Scripts\pythonw.exe'
if (-not (Test-Path $pythonw) -or -not (Test-Path (Join-Path $Racine 'frontend\dist\index.html'))) {
    Show-Message "PEA Radar n'est pas installé : double-cliquez sur « Installer PEA Radar » dans le dossier windows du projet." 'Error'
    exit 1
}

$attente = Show-Attente
# pythonw : aucune fenêtre console ; journaux dans %LOCALAPPDATA%\PEA Radar\serveur.log
$proc = Start-Process -FilePath $pythonw -WorkingDirectory $Backend -PassThru `
    -ArgumentList "`"$script`"", $Port
$limite = (Get-Date).AddSeconds(180)
while (-not (Test-EnLigne)) {
    [System.Windows.Forms.Application]::DoEvents()
    if ($proc.HasExited -or (Get-Date) -gt $limite) {
        $attente.Close()
        Stop-Serveur | Out-Null
        $journal = Join-Path $Journaux 'serveur.log'
        $fin = if (Test-Path $journal) { (Get-Content $journal -Tail 8) -join "`n" } else { '(journal vide)' }
        Show-Message "Le serveur n'a pas démarré.`n`n$fin`n`nJournal complet : $journal" 'Error'
        exit 1
    }
    Start-Sleep -Milliseconds 300
}
$attente.Close()

if (-not (Open-Fenetre)) { exit 0 }  # sans Edge, « Arrêter PEA Radar » coupe le serveur

# Attend la fermeture de toutes les fenêtres de l'appli, puis arrête le serveur.
Start-Sleep -Seconds 5
while (Get-FenetresAppli) { Start-Sleep -Seconds 2 }
Stop-Serveur | Out-Null
