# Execute from a standard user's interactive guest session with its dedicated broker credentials.
param([switch]$Gateway,[ValidatePattern('^local-[0-9a-f]+$')][string]$ResumeSession)
$ErrorActionPreference='Stop'
if (-not (Test-Path 'C:\AEC\guest-kit.json') -or (Get-Process -Id $PID).SessionId -eq 0){throw 'Interactive pilot guest required.'}
if(!$env:AEC_BROKER_URL){$env:AEC_BROKER_URL='http://__DGX_AEC_GATEWAY__:39108/v1'}
if(!$env:AEC_MODEL_ID){$env:AEC_MODEL_ID='station-auto'}
if(!$env:AEC_BROKER_KEY){$env:AEC_BROKER_KEY=[IO.File]::ReadAllText('C:\ProgramData\AEC-Worker\guest-token').Trim()}
$endpoint=$env:AEC_BROKER_URL -as [uri]
if (-not $endpoint -or -not $env:AEC_MODEL_ID -or -not $env:AEC_BROKER_KEY){throw 'Assign this guest its Station broker URL, model ID and scoped worker key first.'}
$runtime=Get-Content (Join-Path $PSScriptRoot 'hermes-runtime.json') -Raw | ConvertFrom-Json
$python=Join-Path $PSScriptRoot $runtime.interpreter
$env:PYTHONPATH=(Join-Path $PSScriptRoot 'hermes')+';'+(Join-Path $PSScriptRoot 'deps')
$env:PYTHONIOENCODING='utf-8'
$env:HERMES_HOME=Join-Path $env:LOCALAPPDATA 'AEC\Hermes'
$env:OPENAI_BASE_URL=$endpoint.AbsoluteUri.TrimEnd('/')
$env:OPENAI_API_KEY=$env:AEC_BROKER_KEY
Set-Location (Join-Path $env:USERPROFILE 'Documents\AEC')
$brief=Get-Content (Join-Path $PSScriptRoot 'brief.txt') -Raw
$walkthrough=Join-Path $PSScriptRoot 'walkthrough-once.txt'
if(!$Gateway -and !$ResumeSession -and (Test-Path -LiteralPath $walkthrough)){
    $brief=[IO.File]::ReadAllText($walkthrough)
    Remove-Item -LiteralPath $walkthrough
}
$turns=Join-Path $env:LOCALAPPDATA 'AEC\turns'
New-Item -ItemType Directory -Force $turns | Out-Null
$ErrorActionPreference='Continue'
if($Gateway){
    $env:HERMES_GATEWAY_DETACHED='1'
    & $python (Join-Path $PSScriptRoot 'hermes-entry.py') gateway run --quiet *> (Join-Path $turns 'gateway.log')
    exit $LASTEXITCODE
}
$log=Join-Path $turns ((Get-Date -Format 'yyyyMMdd-HHmmss')+'.jsonl')
$turnOptions=@('--provider','custom','--model',$env:AEC_MODEL_ID,'--base-url',$env:OPENAI_BASE_URL,'--yolo','-t','terminal,file','--max-turns','2147483647')
if($ResumeSession){
    $turnOptions=@('--resume',$ResumeSession)
    $brief="Continue your own existing CAD work. Review your latest actual measurements and receipts, finish the outstanding architectural edit, save the native revision, close and reopen it, and remeasure. "+$brief
}
& $python (Join-Path $PSScriptRoot 'hermes-entry.py') chat @turnOptions --oneshot --format stream-json -q $brief *> $log
exit $LASTEXITCODE
