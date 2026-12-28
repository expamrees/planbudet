param(
    [string]$ProjectPath = (Split-Path -Parent $PSScriptRoot)
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $ProjectPath
$results = [System.Collections.Generic.List[string]]::new()

function Run-Docker {
    param([string[]]$Arguments)
    & docker @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Docker command failed (exit $LASTEXITCODE): $($Arguments -join ' ')"
    }
}

function Read-DatabaseScalar {
    param([string]$Sql)
    $sqlLiteral = ConvertTo-Json -InputObject $Sql -Compress
    $program = @"
from sqlalchemy import text
from app.db import engine
with engine.connect() as connection:
    print(connection.scalar(text($sqlLiteral)))
"@
    $value = $program | & docker compose exec -T backend python -
    if ($LASTEXITCODE -ne 0) { throw 'Database verification query failed' }
    return ($value -join '').Trim()
}

function Assert-Http {
    param([string]$Url, [int]$Expected)
    $code = 0
    try {
        $probeUrl = $Url + "?probe=" + [guid]::NewGuid().ToString("N")
        $response = Invoke-WebRequest -Uri $probeUrl -Headers @{"Cache-Control"="no-cache"} -UseBasicParsing -TimeoutSec 15
        $code = [int]$response.StatusCode
    } catch {
        if ($null -ne $_.Exception.Response) {
            $code = [int]$_.Exception.Response.StatusCode
        } else { throw }
    }
    if ($code -ne $Expected) { throw "$Url returned $code; expected $Expected" }
    Write-Host "PASS: $Url -> $code"
}

try {
    Run-Docker -Arguments @('version')
    Run-Docker -Arguments @('compose', 'config', '--quiet')
    Run-Docker -Arguments @('compose', 'up', '--build', '--wait', '--wait-timeout', '300')
    $results.Add('Docker Compose build and startup: PASS')
    Run-Docker -Arguments @('compose', 'run', '--rm', 'backend', 'python', '-m', 'pytest', '-q', '-p', 'no:cacheprovider')
    $results.Add('Backend pytest: PASS')
    Run-Docker -Arguments @('compose', 'exec', '-T', 'backend', 'alembic', 'current')
    $expectedRevision = ((& docker compose exec -T backend alembic heads) -join '').Split(' ')[0].Trim()
    if ($LASTEXITCODE -ne 0 -or !$expectedRevision) { throw 'Cannot determine migration head' }
    $revision = Read-DatabaseScalar -Sql 'SELECT version_num FROM alembic_version'
    if ($LASTEXITCODE -ne 0 -or ($revision -join '').Trim() -ne $expectedRevision) { throw 'Database revision differs from migration head' }
    $results.Add("PostgreSQL migration revision ${expectedRevision}: PASS")
    $clusterBefore = Read-DatabaseScalar -Sql 'SELECT system_identifier FROM pg_control_system()'
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace(($clusterBefore -join ''))) { throw 'Cannot read PostgreSQL cluster identity' }
    Run-Docker -Arguments @('compose', 'exec', '-T', 'worker', 'celery', '-A', 'app.worker:celery_app', 'inspect', 'ping', '--timeout', '5')
    $results.Add('Celery worker ping: PASS')
    Assert-Http -Url 'http://127.0.0.1:3000/' -Expected 200
    Assert-Http -Url 'http://127.0.0.1:3000/api/health' -Expected 200
    Assert-Http -Url 'http://127.0.0.1:8000/health/live' -Expected 200
    $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/health/ready' -TimeoutSec 15
    if ($health.status -ne 'ok' -or $health.checks.postgres -ne $true -or $health.checks.redis -ne $true) { throw 'Readiness dependencies are not healthy' }
    $results.Add('HTTP and PostgreSQL/Redis readiness: PASS')
    try {
        Run-Docker -Arguments @('compose', 'stop', 'redis')
        Assert-Http -Url 'http://127.0.0.1:8000/health/ready' -Expected 503
        Assert-Http -Url 'http://127.0.0.1:8000/health/live' -Expected 200
        $results.Add('Redis failure handling: PASS')
    } finally {
        Run-Docker -Arguments @('compose', 'start', 'redis')
    }
    # Recreate containers while preserving named volumes; never use down -v.
    Run-Docker -Arguments @('compose', 'down')
    Run-Docker -Arguments @('compose', 'up', '--wait', '--wait-timeout', '180')
    $clusterAfter = Read-DatabaseScalar -Sql 'SELECT system_identifier FROM pg_control_system()'
    if ($LASTEXITCODE -ne 0 -or ($clusterAfter -join '').Trim() -ne ($clusterBefore -join '').Trim()) { throw 'PostgreSQL cluster identity changed; volume persistence failed' }
    $revision = Read-DatabaseScalar -Sql 'SELECT version_num FROM alembic_version'
    if ($LASTEXITCODE -ne 0 -or ($revision -join '').Trim() -ne $expectedRevision) { throw 'Migration revision missing after container recreation' }
    Assert-Http -Url 'http://127.0.0.1:8000/health/ready' -Expected 200
    $results.Add('Container recreation with persisted migration state: PASS')
    Run-Docker -Arguments @('compose', 'ps', '--all')
    $results.Add('Mobile visual check: MANUAL CHECK STILL REQUIRED')
} catch {
    $results.Add("FAILED: $($_.Exception.Message)")
    throw
} finally {
    $report = Join-Path $PSScriptRoot 'docker-verification.txt'
    @((Get-Date).ToString('o')) + $results.ToArray() | Set-Content -LiteralPath $report -Encoding UTF8
    Write-Host "Report: $report"
}
