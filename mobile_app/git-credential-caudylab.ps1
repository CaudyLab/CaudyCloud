param([string]$Operation = 'get')

$payload = [Console]::In.ReadToEnd()
$manager = 'C:\Program Files\Git\ucrt64\bin\git-credential-manager.exe'
$gh = 'C:\Program Files\GitHub CLI\gh.exe'

# Le helper reçoit le protocole et l'hôte mais pas le chemin du dépôt.
# On utilise donc le remote `origin` du dépôt courant pour choisir le compte.
$origin = ((git remote get-url origin 2>&1 | Out-String))
if ($origin -match '(?i)CaudyLab/CaudyCloud') {
    $payload | & $manager get
} else {
    $payload | & $gh auth git-credential get
}
