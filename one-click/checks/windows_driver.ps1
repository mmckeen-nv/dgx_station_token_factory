# Run in Windows PowerShell. All GPU responses here are fixtures.
$ErrorActionPreference = 'Stop'
. (Join-Path (Split-Path $PSScriptRoot) 'Windows-Driver.ps1')
function Read-NvidiaDriverRows { return $script:fixture }
function Test-Report($Rows, $Ready, $Count, $Warning) {
    $script:fixture = $Rows
    $report = Get-GB300DriverReport
    if ($report.ready -ne $Ready -or $report.gpus.Count -ne $Count -or
        ($Warning -and ($report.warnings -join ' ') -notmatch $Warning) -or
        (-not $Warning -and $report.warnings.Count)) {
        throw "Unexpected driver report for $Rows $(ConvertTo-Json $report -Depth 5)"
    }
    return $report
}
$id = 'GPU-00000000-0000-0000-0000-000000000001'
$other = 'GPU-00000000-0000-0000-0000-000000000002'
$display = '0, NVIDIA RTX PRO 4000, WDDM, WDDM, GPU-00000000-0000-0000-0000-000000000000'
$good = "1, NVIDIA GB300, MCDM, MCDM, $id"
$tcc = "1, NVIDIA GB300, TCC, TCC, $id"
$pending = "1, NVIDIA GB300, TCC, MCDM, $id"
$report = Test-Report @($display,$good) $true 1 ''
if ($report.gpus[0].index -ne 1) { throw 'Incorrect GPU selected' }
$null = Test-Report $tcc $false 1 'Fleet installation'
$null = Test-Report $pending $false 1 'scheduled'
$null = Test-Report "0, NVIDIA GB300, MCDM, TCC, $id" $true 1 'Recheck'
$null = Test-Report @($good, "2,NVIDIA GB300,N/A,N/A,$other") $false 2 'MCDM'
$null = Test-Report $display $false 0 'No GB300'
$null = Test-Report '1, NVIDIA GB300, MCDM' $false 0 'Unexpected'
$null = Test-Report @() $false 0 'No GB300'
$null = Test-Report @($tcc,"2,NVIDIA GB300,TCC,TCC,$id") $false 0 'Duplicate'
$null = Test-Report '1,NVIDIA GB300,TCC,TCC,bad' $false 0 'Invalid GB300 UUID'
function Read-NvidiaDriverRows { throw 'Query failed' }
$failed = Get-GB300DriverReport
if ($failed.ready -or $failed.warnings[0] -notmatch 'Query failed') {throw 'Query failure not reported'}
Write-Output 'GB300 report checks passed (11 cases)'

# Exercise the real command arguments without launching nvidia-smi.
function Get-NvidiaSmiPath { 'Invoke-FakeSmi' }
function Invoke-FakeSmi {
    $script:calls += ($args -join ' ')
    $script:LASTEXITCODE = $script:status
}
function Read-NvidiaDriverRows {
    $script:reads++
    if ($script:reads -eq 1) { return @($display) + $script:before }
    return @($display) + $script:after
}
function Test-Install($BeforeRows, $AfterRows, $ExpectedCall, $ExpectedPending, $Failure='', $Status=0, $Awaiting=@()) {
    $script:before = @($BeforeRows)
    $script:after = @($AfterRows)
    $script:reads = 0
    $script:calls = @()
    $script:status = $Status
    $reason = ''
    $result = @()
    try { $result = @(Initialize-GB300Driver -Awaiting $Awaiting 3>$null 6>$null) }
    catch { $reason = $_.Exception.Message }
    if (($script:calls -join '|') -ne $ExpectedCall -or ($result -join '|') -ne $ExpectedPending -or
        ($Failure -and $reason -notmatch $Failure) -or (-not $Failure -and $reason)) {
        throw "Unexpected install for $BeforeRows. Calls [$script:calls] pending [$result] failure [$reason]"
    }
}
$set = "-i $id -dm 2 --no-driver-restart"
Test-Install $good $good '' ''
Test-Install $tcc $pending $set $id
Test-Install $pending $pending '' $id
Test-Install $good $good '' '' -Awaiting @($id)
Test-Install $tcc $good $set ''
Test-Install $tcc $tcc $set '' 'Could not verify'
Test-Install $tcc $pending $set '' 'exit 9' 9
Test-Install $tcc "1, NVIDIA GB300, MCDM, MCDM, $other" $set '' 'Could not verify'
Test-Install $tcc $tcc '' '' 'previous GB300' -Awaiting @($id)
Test-Install "1, NVIDIA GB300, WDDM, WDDM, $id" $good '' ''
Test-Install "1, NVIDIA GB300, TCC, WDDM, $id" $good '' '' 'unexpected next boot'
Test-Install @($tcc,"2,NVIDIA GB300,MCDM,MCDM,$other") @("2,NVIDIA GB300,TCC,MCDM,$id","1,NVIDIA GB300,MCDM,MCDM,$other") $set $id
Write-Output 'GB300 install checks passed (12 cases)'

# Run the fleet journal and reboot boundary in isolation with no Windows changes.
function Get-WindowsOptionalFeature { [pscustomobject]@{State='Enabled'} }
function Enable-WindowsOptionalFeature { throw 'Unexpected feature change' }
$source = Get-Content -Raw -LiteralPath (Join-Path (Split-Path $PSScriptRoot) 'Windows-Fleet.ps1')
$start = $source.IndexOf('    function Save-Journal')
$stop = $source.IndexOf("    Step 'import-wsl'")
if ($start -lt 0 -or $stop -le $start) { throw 'Cannot locate fleet reboot boundary' }
$stage = [scriptblock]::Create($source.Substring($start, $stop - $start))
$testRoot = Join-Path ([IO.Path]::GetTempPath()) ('McdmTest-' + [guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($testRoot)
try {
    $journalFile = Join-Path $testRoot 'deployment.json'
    $script:journal = [pscustomobject]@{done=@()}
    $script:before = @($tcc)
    $script:after = @($pending)
    $script:reads = 0
    $script:calls = @()
    $script:status = 0
    $reason = ''
    try { & $stage 3>$null 6>$null } catch { $reason = $_.Exception.Message }
    $script:journal = Get-Content -Raw $journalFile | ConvertFrom-Json
    if ($reason -notmatch 'Reboot Windows' -or ($journal.awaitingMcdm -join '|') -ne $id) {
        throw "Missing reboot checkpoint. $reason"
    }
    $script:before = @($good)
    $script:reads = 0
    & $stage 3>$null 6>$null
    $saved = Get-Content -Raw $journalFile | ConvertFrom-Json
    if ($saved.awaitingMcdm.Count -ne 0 -or ($script:calls -join '|') -ne $set) {
        throw 'Resuming after reboot did not clear the checkpoint cleanly'
    }
    Write-Output 'GB300 fleet reboot and resume passed'
} finally { Remove-Item -LiteralPath $testRoot -Recurse -Force }
