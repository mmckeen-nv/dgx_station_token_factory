$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$cred=Import-Clixml "$root\private\CfdSetup.xml"
$session=$null
while($true){
    try{
        if(!$session -or $session.State -ne 'Opened'){$session=New-PSSession -VMName __DGX_CFD_VM__ -Credential $cred}
        $reading=Invoke-Command -Session $session {
            $apps=Get-CimInstance Win32_Process -Filter "Name='SU2_CFD.exe' OR Name='paraview.exe' OR Name='Hermes Agent.exe'"
            $desktop=@($apps|Where-Object {$_.Name -eq 'Hermes Agent.exe' -and $_.SessionId -gt 0 -and $_.CommandLine -notmatch '--type='}).Count -gt 0
            $solver=@($apps|Where-Object Name -eq 'SU2_CFD.exe').Count -gt 0
            $pv=@($apps|Where-Object {$_.Name -eq 'paraview.exe' -and $_.SessionId -gt 0})
            $views=@()
            foreach($process in $pv){
                if($process.CommandLine -match '--state="([^"]+\.pvsm)"'){
                    $path=$Matches[1];$folder='C:\Users\__DGX_CFD_USER__\Documents\CFD\presentation\'
                    if($path.StartsWith($folder,[StringComparison]::OrdinalIgnoreCase)){
                        try{$meta=Get-Content ([IO.Path]::ChangeExtension($path,'.json')) -Raw|ConvertFrom-Json;$views+=@($meta.fields).Count}catch{}
                    }
                }
            }
            @{at=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds();desktop=$desktop;solving=$solver;paraview=($pv.Count -gt 0);fieldCount=[int](($views|Measure-Object -Maximum).Maximum)}
        }
        $state=@{};foreach($k in 'at','desktop','solving','paraview','fieldCount'){$state[$k]=$reading[$k]}
        $dst="$root\live\worker.json";$tmp="$root\live\worker-$PID.tmp"
        [IO.File]::WriteAllText($tmp,($state|ConvertTo-Json -Compress),(New-Object Text.UTF8Encoding($false)))
        if([IO.File]::Exists($dst)){[IO.File]::Replace($tmp,$dst,"$dst.previous")}else{[IO.File]::Move($tmp,$dst)}
    }catch{if($session){Remove-PSSession $session -ErrorAction SilentlyContinue};$session=$null}
    Start-Sleep -Seconds 15
}
