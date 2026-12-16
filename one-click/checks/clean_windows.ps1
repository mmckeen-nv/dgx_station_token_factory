$ErrorActionPreference='Stop'
$base=Split-Path $PSScriptRoot
. (Join-Path $base 'Clean-Windows.ps1')
. (Join-Path $base 'Windows-Enrollment.ps1')
$runtime=Join-Path $base 'runtime'
if(!(Test-Path $runtime)){$runtime=Join-Path (Split-Path $base) 'runtime'}
$media=@(Get-DesktopFiles $runtime)
if($media.Count -ne 13 -or @($media|Where-Object {$_.hash -notmatch '^[a-f0-9]{64}$'}).Count){throw 'Incomplete application manifest'}
$sample=Get-Content -Raw -LiteralPath (Join-Path $base 'profiles\clean.windows.json')|ConvertFrom-Json
$sample.modelPath='weights'
$sample.modelManifestSha256='a'*64
$sample.desktopMedia='test'
$sample.operatorTls='private'
$prefix=@(10,0,0)
foreach($i in 0,1){
    $sample.guests[$i].gateway=($prefix[0..2] -join '.')+'.'+(4*$i+1)
    $sample.guests[$i].address=($prefix[0..2] -join '.')+'.'+(4*$i+2)
}
Test-CleanProfile $sample
$sample.guests[0].address=$sample.guests[0].gateway
$refused=$false
try { Test-CleanProfile $sample } catch { $refused=$true }
if(!$refused){throw 'Duplicate guest address accepted'}
Write-Host 'Clean Windows media list, guest identities and address checks passed'
