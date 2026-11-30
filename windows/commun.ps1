# Réglages partagés par les scripts Windows de PEA Radar.
$Racine = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Racine 'backend'
$Port = if ($env:PEA_PORT) { [int]$env:PEA_PORT } else { 8765 }
$Url = "http://127.0.0.1:$Port"
$Journaux = Join-Path $env:LOCALAPPDATA 'PEA Radar'

function Test-EnLigne {
    try {
        # Requête directe : un proxy système (réseau d'entreprise) ne doit pas l'intercepter.
        $req = [System.Net.WebRequest]::Create("$Url/api/health")
        $req.Proxy = $null
        $req.Timeout = 2000
        $rep = $req.GetResponse()
        $ok = [int]$rep.StatusCode -eq 200
        $rep.Close()
        return $ok
    } catch {
        return $false
    }
}

function Show-Message([string]$Texte, [string]$Icone = 'Information') {
    Add-Type -AssemblyName PresentationFramework
    [System.Windows.MessageBox]::Show($Texte, 'PEA Radar', 'OK', $Icone) | Out-Null
}

function Stop-Serveur {
    $ecoute = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    $pids = @($ecoute | Select-Object -ExpandProperty OwningProcess -Unique)
    foreach ($p in $pids) { Stop-Process -Id $p -Force -ErrorAction SilentlyContinue }
    return $pids.Count -gt 0
}
