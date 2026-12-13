#Requires -Version 5.1
#Requires -RunAsAdministrator
<#
TCASH Core 1.0.0, Linux x86_64. Windows PowerShell 5.1 + Microsoft Defender.
Par defaut : telecharger et verifier, sans installer.
-Installer : installer les programmes dans une NOUVELLE VM Ubuntu 24.04 via SSH.
La signature Minisign est verifiee dans la VM avant toute extraction.
Aucun EXE Desktop, aucune exclusion, aucune cle de wallet, aucun minage.
Guide : https://www.tcash.one/docs/get-started/install
Cle Mainnet : https://www.tcash.one/specs
#>
[CmdletBinding()]
param(
    [switch]$Installer,
    [string]$AdresseVM,
    [string]$CompteVM
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$release = 'https://releases.tcash.one/v1.0.0'
$archive = 'tcash-v1.0.0-linux-x86_64.tar.gz'
$manifestHash = '164cbefb055c46d429c3fff9e69439bb6cdc57d69ae2ef921d7288bc1e0f6e7b'
$archiveHash = '86f4bd4762869aca32000b448b64300ce2c27f38bef4d84ceb497c81d8f8262c'
$sessionName = 'tcsh-setup-' + [Guid]::NewGuid().ToString('N')
$workDir = Join-Path ([System.IO.Path]::GetTempPath()) $sessionName
$files = @('SHA256SUMS', 'SHA256SUMS.minisig', $archive)

function Assert-TcshDefender {
    $mp = Get-MpComputerStatus
    if (-not ($mp.AMServiceEnabled -and $mp.AntivirusEnabled -and $mp.RealTimeProtectionEnabled)) {
        throw 'Arret : Microsoft Defender et sa protection en temps reel doivent etre actifs.'
    }
}

function Assert-TcshHash([string]$Path, [string]$Expected) {
    $computed = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash
    if ($computed -ne $Expected) { throw "Empreinte SHA-256 incorrecte : $Path" }
}

function Assert-TcshScan([datetime]$Since) {
    Assert-TcshDefender
    $alerts = @(Get-MpThreatDetection -ErrorAction Stop | Where-Object {
        ($_.InitialDetectionTime -ge $Since) -or
        (($_.Resources -join ' ') -like "*$sessionName*")
    })
    if ($alerts.Count -gt 0) {
        throw 'Alerte Defender pendant la verification. Arret. Consultez Historique de protection.'
    }
}

Assert-TcshDefender
if ($Installer) {
    $ssh = Join-Path $env:SystemRoot 'System32\OpenSSH\ssh.exe'
    $scp = Join-Path $env:SystemRoot 'System32\OpenSSH\scp.exe'
    if (-not (Test-Path -LiteralPath $ssh -PathType Leaf) -or -not (Test-Path -LiteralPath $scp -PathType Leaf)) {
        throw 'Activez le client OpenSSH de Windows et lancez PowerShell 64 bits.'
    }
    if (-not $AdresseVM) { $AdresseVM = Read-Host 'IPv4 de la VM Ubuntu (dans sa console : hostname -I)' }
    if (-not $CompteVM) { $CompteVM = Read-Host 'Compte Ubuntu de la VM, hors root' }
    [Net.IPAddress]$ip = [Net.IPAddress]::None
    if (-not [Net.IPAddress]::TryParse($AdresseVM, [ref]$ip) -or
        $ip.ToString() -ne $AdresseVM -or
        $AdresseVM -notmatch '^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)') {
        throw 'Renseignez une adresse IPv4 privee de votre VM.'
    }
    if ($CompteVM -notmatch '^[a-z_][a-z0-9_-]{0,31}$' -or $CompteVM -eq 'root') {
        throw 'Utilisez un compte Ubuntu ordinaire, hors root.'
    }
    $dest = "$CompteVM@$AdresseVM"
    $options = @('-o','HostKeyAlgorithms=ssh-ed25519','-o','ForwardAgent=no','-o','ClearAllForwardings=yes','-o','ConnectTimeout=12')
    Write-Host 'Au premier acces, comparez la cle SSH avec celle affichee dans la console Ubuntu :'
    Write-Host 'ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub'
    & $ssh @options $dest 'test -f /etc/os-release && . /etc/os-release && test $ID = ubuntu && test $VERSION_ID = 24.04 && test $(uname -m) = x86_64 && test $(id -u) != 0 && systemd-detect-virt --vm --quiet && test ! -e .tcash && test ! -L .tcash'
    if ($LASTEXITCODE -ne 0) { throw 'SSH ou VM non conforme. VM neuve Ubuntu 24.04 x86_64 requise, sans dossier .tcash.' }
}
$null = New-Item -ItemType Directory -Path $workDir
$startTime = Get-Date
try {
    foreach ($file in $files) {
        $path = Join-Path $workDir $file
        Write-Host "Telechargement depuis releases.tcash.one : $file"
        Invoke-WebRequest -UseBasicParsing -Uri "$release/$file" -MaximumRedirection 0 -OutFile $path
        Set-Content -LiteralPath $path -Stream Zone.Identifier -Value "[ZoneTransfer]`r`nZoneId=3" -Encoding ASCII
        if ($file -eq 'SHA256SUMS') { Assert-TcshHash $path $manifestHash }
        if ($file -eq $archive) { Assert-TcshHash $path $archiveHash }
    }
    Write-Host 'Analyse du dossier avec Microsoft Defender...'
    Start-MpScan -ScanType CustomScan -ScanPath $workDir -ErrorAction Stop
    Assert-TcshScan $startTime
    Assert-TcshHash (Join-Path $workDir 'SHA256SUMS') $manifestHash
    Assert-TcshHash (Join-Path $workDir $archive) $archiveHash
    if (-not (Test-Path -LiteralPath (Join-Path $workDir 'SHA256SUMS.minisig') -PathType Leaf)) {
        throw 'Signature absente.'
    }
    Write-Host 'Empreintes du manifeste et de Core Linux conformes. Aucune nouvelle alerte signalee.'
    if (-not $Installer) {
        Write-Host 'Verification Windows terminee. Fichiers temporaires supprimes a la sortie.'
        Write-Host 'Pour installer et valider Minisign dans la VM, relancez avec -Installer.'
        return
    }

    $guest = @'
#!/usr/bin/env bash
set -euo pipefail
umask 077
export LC_ALL=C
cd -- "$(dirname -- "$0")"
[[ $(id -u) -ne 0 && ! -e "$HOME/.tcash" && ! -L "$HOME/.tcash" ]] || exit 10
file=tcash-v1.0.0-linux-x86_64.tar.gz
expected=86f4bd4762869aca32000b448b64300ce2c27f38bef4d84ceb497c81d8f8262c
key='RWSHLeJSOexE76pVp/002ZbiRPQ51tDbYcf+7fspW8swD14HGOu9U+U4'
if ! command -v minisign >/dev/null; then
    echo "Installation de Minisign depuis les depots Ubuntu."
    sudo apt-get update
    sudo apt-get install -y --no-install-recommends minisign
fi
printf '%s  SHA256SUMS\n' 164cbefb055c46d429c3fff9e69439bb6cdc57d69ae2ef921d7288bc1e0f6e7b | sha256sum -c -
minisign -V -P "$key" -m SHA256SUMS -x SHA256SUMS.minisig
test "$(sed -n '3p' SHA256SUMS.minisig)" = 'trusted comment: TCASH v1.0.0'
grep -Fxq "$expected  $file" SHA256SUMS
printf '%s  %s\n' "$expected" "$file" | sha256sum -c -
echo 'Signature Mainnet et empreinte Linux verifiees.'
tar -xzf "$file" --no-same-owner --no-same-permissions
cd tcash-v1.0.0-linux-x86_64
./tcash install --url ..
test -x "$HOME/.tcash/bin/tcash"
echo 'Core installe. Aucun wallet initialise par ce script.'
'@
    $guestPath = Join-Path $workDir 'verify-and-install.sh'
    [IO.File]::WriteAllText($guestPath, ($guest.Replace("`r", '') + "`n"), [Text.Encoding]::ASCII)
    Assert-TcshScan $startTime
    & $ssh @options $dest "mkdir -m 700 -- $sessionName"
    if ($LASTEXITCODE -ne 0) { throw 'Creation du dossier prive impossible.' }
    $paths = @($files | ForEach-Object { Join-Path $workDir $_ })
    $paths += $guestPath
    & $scp @options @paths ("${dest}:" + $sessionName + '/')
    if ($LASTEXITCODE -ne 0) { throw 'Transfert refuse ou incomplet. Aucune installation.' }
    Assert-TcshScan $startTime
    & $ssh @options -t $dest "bash $sessionName/verify-and-install.sh"
    if ($LASTEXITCODE -ne 0) { throw "Installation incomplete. Controlez la sortie et le dossier $sessionName dans la VM." }
    Write-Host 'Utilisez maintenant la console privee Ubuntu dans MinerOS, pas cette fenetre Windows.'
    Write-Host '1. ~/.tcash/bin/tcash init --network mainnet'
    Write-Host '2. ~/.tcash/bin/tcash wallet backup --show    (hors partage ecran, noter sur papier)'
    Write-Host '3. ~/.tcash/bin/tcash wallet backup --confirm'
    Write-Host '4. ~/.tcash/bin/tcash node start'
    Write-Host '5. ~/.tcash/bin/tcash status'
    Write-Host '6. ~/.tcash/bin/tcash wallet address --pq3'
    Write-Host 'Seule votre adresse publique tcpq1... va dans HiveOS. Ne partagez jamais les mots.'
} finally {
    # Ne supprimer que les fichiers temporaires de cette invocation.
    foreach ($item in ($files + @('verify-and-install.sh'))) {
        $path = Join-Path $workDir $item
        if (Test-Path -LiteralPath $path -PathType Leaf) {
            Remove-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue
        }
    }
    if (-not (Get-ChildItem -LiteralPath $workDir -Force)) {
        Remove-Item -LiteralPath $workDir -ErrorAction SilentlyContinue
    }
}
