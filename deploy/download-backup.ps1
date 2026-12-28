# Downloads the newest nightly backup from the production server and keeps the 7 newest copies.
# Works with Windows PowerShell 5.1:
#   powershell -ExecutionPolicy Bypass -File deploy\download-backup.ps1
#
# Exit code 1: nothing was downloaded, or the newest backup on the server is older than 36 hours.
param(
    [string]$Destination = (Join-Path $env:USERPROFILE 'OwlaBackups'),
    [string]$KeyFile = (Join-Path $env:USERPROFILE '.ssh\owla-key.pem'),
    [string]$Server = 'ubuntu@13.229.100.103'
)
$ErrorActionPreference = 'Stop'
$folder = '/opt/owla/backups/nightly'
$keep = 7
$maxAgeHours = 36

function Stop-Download([string]$Message) {
    Write-Host "FAILED: $Message" -ForegroundColor Red
    exit 1
}

# Only "deploy" may read the backups, so every command uses sudo and nothing is copied on the server.
# No double quotes in the commands: Windows PowerShell 5.1 drops them.
function Invoke-Server([string]$Command) {
    $output = & ssh -i $KeyFile -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=15 $Server $Command
    if ($LASTEXITCODE -ne 0) { Stop-Download "the server cannot be reached or refused a command (exit code $LASTEXITCODE)." }
    return $output
}

if (-not (Test-Path -LiteralPath $KeyFile)) { Stop-Download "there is no key file at $KeyFile." }

[string]$name = Invoke-Server "sudo find $folder -maxdepth 1 -name '*.dump' -printf '%f\n' | sort | tail -n 1"
if ($name -notmatch '^\d{8}T\d{6}Z\.dump$') { Stop-Download 'there is no nightly backup on the server.' }
$hash = (Invoke-Server "sudo sha256sum $folder/$name").Split(' ')[0]

New-Item -ItemType Directory -Force -Path $Destination | Out-Null
$file = Join-Path $Destination $name
if ((Test-Path -LiteralPath $file) -and (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -eq $hash) {
    Write-Host "Already downloaded: $file"
} else {
    # Base64, because PowerShell 5.1 changes binary data that passes through ">" or a pipe.
    $bytes = [Convert]::FromBase64String((Invoke-Server "sudo base64 --wrap=0 $folder/$name"))
    [IO.File]::WriteAllBytes("$file.partial", $bytes)
    if ((Get-FileHash -LiteralPath "$file.partial" -Algorithm SHA256).Hash -ne $hash) {
        Remove-Item -LiteralPath "$file.partial"
        Stop-Download 'the downloaded file differs from the one on the server. Run the script again.'
    }
    Move-Item -LiteralPath "$file.partial" -Destination $file -Force
    Write-Host "Downloaded: $file ($($bytes.Length) bytes)"
}
Write-Host "SHA-256, same as on the server: $($hash.ToLower())"

Get-ChildItem -LiteralPath $Destination -Filter '*.dump' | Where-Object { $_.Name -match '^\d{8}T\d{6}Z\.dump$' } |
    Sort-Object Name -Descending | Select-Object -Skip $keep | Remove-Item

$utc = [Globalization.DateTimeStyles]'AssumeUniversal, AdjustToUniversal'
$created = [DateTime]::ParseExact($name.Substring(0, 16), "yyyyMMdd'T'HHmmss'Z'", [Globalization.CultureInfo]::InvariantCulture, $utc)
$age = ([DateTime]::UtcNow - $created).TotalHours
if ($age -gt $maxAgeHours) {
    Stop-Download "the newest backup on the server is $([int]$age) hours old, so the nightly backup has stopped. See docs/backend/deploy-runbook.md."
}
