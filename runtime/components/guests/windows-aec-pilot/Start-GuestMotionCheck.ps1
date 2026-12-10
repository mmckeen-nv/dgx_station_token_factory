# Display a temporary motion and click target in the worker's existing FreeCAD window.
$ErrorActionPreference = 'Stop'
$credential = Import-Clixml (Join-Path $PSScriptRoot 'private\AecSetup.xml')
$vmId = (Get-VM '__DGX_AEC_VM__').Id
for ($attempt=1; $attempt -le 3; $attempt++) {
    try {
        $session = New-PSSession -VMId $vmId -Credential $credential
        break
    } catch {
        if ($attempt -eq 3) { throw }
        Start-Sleep -Milliseconds 400
    }
}
try {
    $inbox = Invoke-Command -Session $session {
        if ($env:COMPUTERNAME -ne '__DGX_AEC_COMPUTER__') { throw 'Unexpected guest' }
        $dir = 'C:\Users\__DGX_AEC_USER__\AppData\Local\AEC\cad-console\inbox'
        if (!(Test-Path -PathType Container -LiteralPath $dir)) { throw 'FreeCAD worker inbox unavailable' }
        $dir
    }
    $tag = 'motion-check-' + [Guid]::NewGuid().ToString('N')
    Copy-Item -ToSession $session -LiteralPath (Join-Path $PSScriptRoot 'GuestMotionCheck.py') -Destination "$inbox\$tag.tmp"
    Invoke-Command -Session $session -ArgumentList $inbox,$tag {
        param($inbox,$tag)
        Move-Item -LiteralPath "$inbox\$tag.tmp" -Destination "$inbox\$tag.py"
        $receipt = Join-Path (Split-Path $inbox) "receipts\$tag.json"
        for ($i=0; $i -lt 40; $i++) {
            if (Test-Path -PathType Leaf -LiteralPath $receipt) {
                $result = Get-Content -Raw $receipt | ConvertFrom-Json
                if (!$result.ok) { throw $result.error }
                $result.output.Trim()
                return
            }
            Start-Sleep -Milliseconds 100
        }
        Remove-Item -LiteralPath "$inbox\$tag.py" -ErrorAction SilentlyContinue
        throw 'FreeCAD did not acknowledge the motion overlay'
    }
} finally {
    Remove-PSSession $session
}
