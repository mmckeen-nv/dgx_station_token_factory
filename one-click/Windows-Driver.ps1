# Run on the Windows host. WSL does not report the Windows driver model.
function Get-NvidiaSmiPath {
    $exe = Join-Path ([Environment]::SystemDirectory) 'nvidia-smi.exe'
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) {
        $exe = Join-Path $env:ProgramFiles 'NVIDIA Corporation\NVSMI\nvidia-smi.exe'
    }
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw 'Cannot find nvidia-smi.exe.' }
    return $exe
}

function Read-NvidiaDriverRows {
    $exe = Get-NvidiaSmiPath
    $rows = & $exe '--query-gpu=index,name,driver_model.current,driver_model.pending,uuid' '--format=csv,noheader' 2>$null
    if ($LASTEXITCODE -ne 0) { throw "nvidia-smi exited with code $LASTEXITCODE." }
    return $rows
}

function Get-GB300DriverReport {
    $cards = @()
    $warnings = @()
    $ready = $true
    $seen = @{}
    try {
        $rows = @(Read-NvidiaDriverRows)
        foreach ($line in $rows) {
            if (-not $line.Trim()) { continue }
            $fields = $line.Split(',').Trim()
            if ($fields.Count -ne 5 -or $fields[0] -notmatch '^\d+$' -or -not $fields[1]) {
                throw 'Unexpected nvidia-smi output.'
            }
            $index, $name, $current, $pending, $uuid = $fields
            if ($seen[$uuid] -or $seen[$index]) { throw 'Duplicate GPU identity.' }
            $seen[$uuid] = $seen[$index] = $true
            if ($name -notmatch '\bGB300\b') { continue }
            if ($uuid -notmatch '^GPU-[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$') { throw 'Invalid GB300 UUID.' }
            $cards += [pscustomobject]@{index=[int]$index;name=$name;current=$current;pending=$pending;uuid=$uuid}
            if ($current -ne 'MCDM') {
                $ready = $false
                if ($pending -eq 'MCDM') {
                    $warnings += "GPU $index ($name) reports '$current' now. MCDM is scheduled for the next boot. Verify again after restart before benchmarking."
                } elseif ($current -eq 'TCC' -and $pending -eq 'TCC') {
                    $warnings += "GPU $index ($name) is running TCC. Fleet installation will select MCDM for the next boot."
                } else {
                    $warnings += "GPU $index ($name) reports '$current' now. Select MCDM for the GB300 and verify it is active before benchmarking."
                }
            } elseif ($pending -ne 'MCDM') {
                $warnings += "GPU $index ($name) has MCDM active. Recheck after restart because the next boot mode reports '$pending'."
            }
        }
        if (-not $cards.Count) { throw 'No GB300 found.' }
    } catch {
        $ready = $false
        $cards = @()
        $warnings += "Could not verify GB300 driver mode. $($_.Exception.Message)"
    }
    [pscustomobject]@{ready=$ready;gpus=$cards;warnings=$warnings}
}

function Show-GB300DriverReport($Report) {
    foreach ($gpu in $Report.gpus) {
        Write-Host "GPU $($gpu.index) ($($gpu.name)) | Active now = $($gpu.current) | Next boot = $($gpu.pending)"
    }
    foreach ($message in $Report.warnings) { Write-Warning $message }
}

# The default driver restart affects every GPU. Stage only the named device.
function Set-GB300NextBoot([string]$Uuid) {
    $exe = Get-NvidiaSmiPath
    & $exe -i $Uuid -dm 2 --no-driver-restart | Out-Host
    if ($LASTEXITCODE -ne 0) {
        throw "nvidia-smi failed to schedule MCDM (exit $LASTEXITCODE). Check driver support for -dm 2 and --no-driver-restart."
    }
}

# Called only from elevated fleet provisioning, after media and ownership checks.
# Return the UUIDs that still need a reboot. Never journal a pending change as done.
function Initialize-GB300Driver([string[]]$Awaiting) {
    $report = Get-GB300DriverReport
    Show-GB300DriverReport $report
    foreach ($uuid in $Awaiting) {
        $card = $report.gpus | Where-Object { $_.uuid -eq $uuid }
        if (-not $card -or $card.pending -ne 'MCDM' -or $card.current -notin @('MCDM','TCC')) {
            throw 'Cannot confirm the previous GB300 MCDM request. Inspect the Windows driver state before resuming.'
        }
    }
    $targets = @($report.gpus | Where-Object { $_.current -eq 'TCC' })
    if (-not $targets.Count) { return }
    foreach ($gpu in $targets) {
        if ($gpu.pending -notin @('TCC','MCDM')) {
            throw "GPU $($gpu.index) has an unexpected next boot mode '$($gpu.pending)'. Review it before installing."
        }
    }
    foreach ($gpu in $targets) {
        if ($gpu.pending -eq 'TCC') {
            Write-Host "Scheduling MCDM for GPU $($gpu.index) ($($gpu.name))"
            Set-GB300NextBoot $gpu.uuid
        }
    }
    $after = Get-GB300DriverReport
    foreach ($gpu in $targets) {
        $card = $after.gpus | Where-Object { $_.uuid -eq $gpu.uuid }
        if (-not $card -or $card.pending -ne 'MCDM' -or $card.current -notin @('MCDM','TCC')) {
            throw "Could not verify MCDM selection for GPU $($gpu.index). Check nvidia-smi before retrying."
        }
        if ($card.current -eq 'TCC') { $card.uuid }
    }
}
