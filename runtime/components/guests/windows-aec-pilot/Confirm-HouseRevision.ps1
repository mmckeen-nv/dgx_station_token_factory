# Open the agent's saved file in a second CPU-only FreeCAD process.
param([Parameter(Mandatory)][string]$RevisionName,[string]$PreviousRevisionName)
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
foreach($file in @($RevisionName,$PreviousRevisionName)){
    if($file -and ([IO.Path]::GetFileName($file) -ne $file -or [IO.Path]::GetExtension($file) -ne '.FCStd')){throw 'Expected a native revision filename'}
}
$s=New-PSSession -VMName __DGX_AEC_VM__ -Credential (Import-Clixml "$PSScriptRoot\private\AecSetup.xml")
try {
    Copy-Item -ToSession $s "$PSScriptRoot\VerifyRevision.FCMacro" 'C:\AEC\VerifyRevision.FCMacro' -Force
    Invoke-Command -Session $s -ArgumentList $RevisionName,$PreviousRevisionName -ScriptBlock {
        param($name,$previous)
        $ErrorActionPreference='Stop'
        $bin='C:\Program Files\FreeCAD 1.1.4\bin'
        $env:PYTHONPATH=$bin
        $env:AEC_REFERENCE='C:\AEC\cliff_house_FREECAD_MASTER.FCStd'
        if($previous){$env:AEC_PREDECESSOR=Join-Path 'C:\Users\__DGX_AEC_USER__\Documents\AEC' $previous}
        $env:AEC_REVISION=Join-Path 'C:\Users\__DGX_AEC_USER__\Documents\AEC' $name
        $env:AEC_VERIFY_REPORT='C:\ProgramData\AEC-Worker\revision-check.json'
        Push-Location $bin
        try {
            $output='C:\ProgramData\AEC-Worker\verification.stderr'
            $python=Start-Process "$bin\python.exe" -ArgumentList 'C:\AEC\VerifyRevision.FCMacro' -Wait -PassThru -NoNewWindow -RedirectStandardError $output
            if($python.ExitCode){throw ("Geometry verification failed. "+((Get-Content $output -Tail 6) -join ' '))}
            Get-Content $env:AEC_VERIFY_REPORT -Raw
        }finally{Pop-Location}
    }
    Copy-Item -FromSession $s 'C:\ProgramData\AEC-Worker\revision-check.json' "$PSScriptRoot\revision-check.json" -Force
}finally{Remove-PSSession $s}
