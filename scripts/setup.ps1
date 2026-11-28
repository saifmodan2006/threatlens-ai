$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$dest = Join-Path $repo '.env'
if (-not (Test-Path -LiteralPath $dest)) {
    $secret = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(28)).ToLowerInvariant()
    $sessionSecret = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32)).ToLowerInvariant()
    $sample = Get-Content -LiteralPath (Join-Path $repo '.env.example') -Raw
    $sample = $sample.Replace('POSTGRES_PASSWORD=', "POSTGRES_PASSWORD=$secret").Replace('SESSION_SECRET=', "SESSION_SECRET=$sessionSecret")
    [IO.File]::WriteAllText($dest, $sample)
    Write-Output 'Created .env with generated local credentials.'
} else {
    Write-Output 'Using existing .env.'
}
