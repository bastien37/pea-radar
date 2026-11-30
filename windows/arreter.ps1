# Arrête le serveur PEA Radar (un calcul en cours sera marqué « Interrompu » au prochain lancement).
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'commun.ps1')

if (Stop-Serveur) {
    Show-Message 'PEA Radar est arrêté.'
} else {
    Show-Message "PEA Radar n'était pas lancé."
}
