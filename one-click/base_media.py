"""Generate Windows template preparation files from verified Linux installation media."""
import argparse
from pathlib import Path
import tarfile

import shared_media


def prepare(media, output):
    bundle = shared_media.safe(media, shared_media.VERSION)
    records = shared_media.index(shared_media.safe(bundle, 'manifest.json'))
    archive = shared_media.safe(bundle, 'runtime.tar.gz')
    shared_media.check(archive, records['runtime.tar.gz'])
    with tarfile.open(archive, 'r:gz') as source:
        part = source.getmember('work/windows-fleet-20261030/prepare-base.ps1')
        if not part.isfile() or part.size > 65536:
            raise ValueError('Unexpected template preparation script')
        original = source.extractfile(part).read().decode()
    # Preserve the release's control guard. Build the template without copying
    # a Station identity or contacting an existing fleet.
    guard = original[original.index('$root=Join-Path'):original.index('$body=@{phase=')]
    if '# Windows fleet operator takeover' not in guard or '@@' in guard:
        raise ValueError('Unexpected template version')
    launcher = r"""$ErrorActionPreference = 'Stop'
$disc = @([IO.DriveInfo]::GetDrives() | Where-Object {
    $_.DriveType -eq 'CDRom' -and $_.IsReady -and $_.VolumeLabel -eq 'SWARMSEED'
})
if ($disc.Count -ne 1) { throw 'Expected one installation seed' }
$seed = Join-Path $disc[0].Name 'SWARM'
foreach ($name in 'bootstrap.ps1','heartbeat.ps1') {
    Copy-Item -LiteralPath (Join-Path $seed $name) -Destination (Join-Path 'C:\Swarm' $name) -Force
}
& (Join-Path 'C:\Swarm' 'bootstrap.ps1')
"""
    setup = r"""#Requires -RunAsAdministrator
[CmdletBinding()]
param([switch]$Generalize)
$ErrorActionPreference = 'Stop'
if (!(Test-Path "$env:LOCALAPPDATA\hermes\bin\hermes.exe")) { throw 'Install Hermes CLI first' }
if ((Test-Path C:\Swarm) -or (Test-Path "$env:LOCALAPPDATA\hermes\.env")) { throw 'Use a fresh template with no worker or account state' }
if (!((manage-bde.exe -status C: | Out-String) -match 'Fully Decrypted|Percentage Encrypted:\s+0\.0%')) { throw 'Template must be fully decrypted' }
if (!$Generalize) { Write-Host 'Preparation checks passed. Supply -Generalize only on the disposable template.'; return }
""" + guard + r"""
New-Item -ItemType Directory C:\Swarm | Out-Null
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'FirstBoot.ps1') -Destination C:\Swarm
$startup = Join-Path ([Environment]::GetFolderPath('Startup')) 'SwarmWindowsWorker.cmd'
Set-Content -LiteralPath $startup -Value '@powershell.exe -NoProfile -File C:\Swarm\FirstBoot.ps1' -Encoding ASCII
& "$env:WINDIR\System32\Sysprep\sysprep.exe" /audit /generalize /shutdown /mode:vm /quiet
if ($LASTEXITCODE) { throw 'Sysprep did not complete. Inspect the guest Panther logs.' }
"""
    output.mkdir(mode=0o700, exist_ok=False)
    for name, text in [('Prepare.ps1', setup), ('FirstBoot.ps1', launcher)]:
        (output / name).write_bytes(text.replace('\n', '\r\n').encode('utf-8-sig'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('media', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    prepare(args.media, args.output)
