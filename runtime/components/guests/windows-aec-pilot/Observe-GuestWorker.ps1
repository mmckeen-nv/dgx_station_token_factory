# Publish native worker state without exposing the prompts, tool payloads, or broker key.
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
$dir=Join-Path $PSScriptRoot 'live'
$cred=Import-Clixml "$PSScriptRoot\private\AecSetup.xml"
$session=$null
while($true){
    try{
        if(!$session -or $session.State -ne 'Opened'){
            if($session){Remove-PSSession $session -ErrorAction SilentlyContinue}
            $session=New-PSSession -VMName __DGX_AEC_VM__ -Credential $cred
        }
        $result=Invoke-Command -Session $session {
            $base='C:\Users\__DGX_AEC_USER__\AppData\Local\AEC'
            $shell=Get-CimInstance Win32_Process -Filter "Name='Hermes Agent.exe'" | Where-Object {
                $_.SessionId -gt 0 -and $_.CommandLine -notmatch '--type=' -and
                $_.ExecutablePath -like '*\WindowsApps\NousResearch.HermesBundled_*\app\Hermes Agent.exe'
            } | Select-Object -First 1
            $cad=Get-Process FreeCAD -ErrorAction SilentlyContinue | Where-Object SessionId -gt 0
            $state=@{active=$false;turn=$null}
            if($shell){
                $reader=(Get-Content C:\AEC\hermes-runtime.json -Raw | ConvertFrom-Json).interpreter
                $python=Join-Path 'C:\AEC' $reader
                $backendPids=@(Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object {
                    $_.SessionId -eq $shell.SessionId -and $_.ExecutablePath -like '*\WindowsApps\NousResearch.HermesBundled_*'
                } | Select-Object -ExpandProperty ProcessId)
                $raw=@'
import json, re, sqlite3, sys, time
from pathlib import Path
home = Path(r"C:\Users\__DGX_AEC_USER__\AppData\Local\hermes")
pids = {int(value) for value in sys.argv[1:]}
current, latest = None, None
if (home / "state.db").is_file():
    with sqlite3.connect((home / "state.db").as_uri() + "?mode=ro", uri=True, timeout=1) as db:
        rows = db.execute("SELECT conversation_id, holder FROM session_turn_leases WHERE expires_at > ? ORDER BY acquired_at DESC", (time.time(),))
        for session_id, holder in rows:
            match = re.match(r"^pid=(\d+)\b.*:platform=desktop$", holder)
            if match and int(match.group(1)) in pids:
                current = session_id
                break
        row = db.execute("SELECT id FROM sessions WHERE source='desktop' ORDER BY COALESCE(last_activity_at, started_at) DESC, started_at DESC LIMIT 1").fetchone()
        latest = row[0] if row else None
print(json.dumps({"active":bool(current), "turn":current or latest}))
'@ | & $python - @backendPids
                if($LASTEXITCODE){throw 'Hermes Desktop session status could not be read'}
                $state=$raw | ConvertFrom-Json
            }
            $receipt=Get-ChildItem "$base\cad-console\receipts\worker-*.json" -ea 0 | Sort-Object LastWriteTime -Descending | Select-Object -First 1
            [pscustomobject]@{desktop=[bool]$shell;desktopPid=$shell.ProcessId;active=[bool]($shell -and $state.active);cad=[bool]$cad;turn=$state.turn;lastCommand=$receipt.BaseName}
        }
        $body=@{runtime='hermes-desktop';desktop=$result.desktop;desktopPid=$result.desktopPid;active=$result.active;cad=$result.cad;turn=$result.turn;lastCommand=$result.lastCommand;at=[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()}
        $tmp=Join-Path $dir 'worker-new.json'
        $dst=Join-Path $dir 'worker.json'
        [IO.File]::WriteAllText($tmp,($body|ConvertTo-Json -Compress))
        if([IO.File]::Exists($dst)){[IO.File]::Replace($tmp,$dst,"$dst.previous");[IO.File]::Delete("$dst.previous")}else{[IO.File]::Move($tmp,$dst)}
    }catch{if($session){Remove-PSSession $session -ErrorAction SilentlyContinue};$session=$null}
    Start-Sleep -Seconds 4
}
