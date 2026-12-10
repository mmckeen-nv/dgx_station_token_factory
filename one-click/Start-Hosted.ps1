param([switch]$Check)
$ErrorActionPreference='Stop'
$secure=Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'provider.dpapi')
$env:TOKENFACTORY_PROVIDER_KEY=[Net.NetworkCredential]::new('',(ConvertTo-SecureString $secure.Trim())).Password
try {
    $exe=[IO.File]::ReadAllText((Join-Path $PSScriptRoot 'server.path'))
    $config=Join-Path $PSScriptRoot 'provider.toml'
    if ($Check) { & $exe --config $config --dry-run }
    else { & $exe --config $config --host 127.0.0.1 --port 18113 }
    exit $LASTEXITCODE
} finally { Remove-Item Env:TOKENFACTORY_PROVIDER_KEY -ErrorAction SilentlyContinue }
