$ErrorActionPreference='Stop'
$session=New-PSSession -VMName '__DGX_AEC_VM__' -Credential (Import-Clixml (Join-Path $PSScriptRoot 'private\AecSetup.xml'))
try{
    $brief=[IO.File]::ReadAllText((Join-Path $PSScriptRoot 'walkthrough.txt'))
    Invoke-Command -Session $session -ArgumentList $brief -ScriptBlock {
        param($brief)
        $task=Get-ScheduledTask -TaskName AEC-Hermes
        if($task.State -ne 'Ready'){throw 'Hermes already has a turn in progress'}
        if($task.Actions.Arguments -match 'ResumeSession|Gateway'){throw 'Hermes has a different active assignment'}
        $request='C:\AEC\walkthrough-once.txt'
        [IO.File]::WriteAllText($request,$brief)
        try{Start-ScheduledTask -TaskName AEC-Hermes}
        catch{Remove-Item -LiteralPath $request -ErrorAction SilentlyContinue;throw}
    }
}finally{Remove-PSSession $session}
