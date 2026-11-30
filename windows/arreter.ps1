# Arrête le serveur PEA Radar. Inutile en temps normal (fermer la fenêtre suffit) ; sert si
# l'appli s'est ouverte dans un autre navigateur qu'Edge.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'commun.ps1')

if (Stop-Serveur) {
    Show-Message 'PEA Radar est arrêté.'
} else {
    Show-Message "PEA Radar n'était pas lancé."
}
