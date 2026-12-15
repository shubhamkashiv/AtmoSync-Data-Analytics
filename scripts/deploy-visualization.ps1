param([switch]$Rebuild, [switch]$Profile, [switch]$SkipRegistration, [switch]$OperationalMarts)

$ErrorActionPreference = "Stop"

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$composeFile = Join-Path $repoRoot "compose.yaml"
$composeOverride = Join-Path $repoRoot "compose.visualization.yaml"
$envFile = Join-Path $repoRoot ".env.visualization"
$envExample = Join-Path $repoRoot ".env.example"
$backendEnvFile = Join-Path $repoRoot ".env"
$composeProject = "atmosync-visualization-snowflake"

if (-not (Test-Path -LiteralPath $envFile)) {
    Copy-Item -LiteralPath $envExample -Destination $envFile
    throw "Created .env.visualization from .env.example. Set its Superset and Snowflake values, then run this script again."
}

$settings = @{}
Get-Content -LiteralPath $envFile | ForEach-Object {
    if ($_ -match '^\s*([^#=\s]+)\s*=\s*(.*)\s*$') {
        $settings[$matches[1]] = $matches[2].Trim('"').Trim("'")
    }
}

function Require-Setting([string]$name) {
    $value = $settings[$name]
    if ([string]::IsNullOrWhiteSpace($value) -or $value.StartsWith("REPLACE_")) {
        throw "Set $name in .env.visualization before starting the visualization stack."
    }
    return $value
}

foreach ($name in @(
    "SUPERSET_META_DB",
    "SUPERSET_META_USER",
    "SUPERSET_META_PASSWORD",
    "SUPERSET_SECRET_KEY",
    "SUPERSET_ADMIN_USERNAME",
    "SUPERSET_ADMIN_PASSWORD",
    "SUPERSET_ADMIN_FIRSTNAME",
    "SUPERSET_ADMIN_LASTNAME",
    "SUPERSET_ADMIN_EMAIL",
    "SUPERSET_PORT"
)) {
    [void](Require-Setting $name)
}

if (-not $SkipRegistration) {
    foreach ($name in @(
        "SNOWFLAKE_ACCOUNT",
        "SNOWFLAKE_USERNAME",
        "SNOWFLAKE_PASSWORD",
        "SNOWFLAKE_ROLE",
        "SNOWFLAKE_WAREHOUSE",
        "SNOWFLAKE_DATABASE",
        "SNOWFLAKE_SCHEMA"
    )) {
        [void](Require-Setting $name)
    }

    $account = $settings["SNOWFLAKE_ACCOUNT"] -replace '^https?://', ''
    $account = $account -replace '\.snowflakecomputing\.com/?$', ''
    $account = $account.TrimEnd('/')
    if ($account -notmatch '^[A-Za-z0-9_.-]+$') {
        throw "SNOWFLAKE_ACCOUNT must be an account identifier or Snowflake account URL."
    }
}

$backendSettings = @{}
if ($OperationalMarts) {
    if (-not (Test-Path -LiteralPath $backendEnvFile)) {
        throw "Create .env and configure the PostgreSQL reader credentials before using -OperationalMarts."
    }
    Get-Content -LiteralPath $backendEnvFile | ForEach-Object {
        if ($_ -match '^\s*([^#=\s]+)\s*=\s*(.*)\s*$') {
            $backendSettings[$matches[1]] = $matches[2].Trim('"').Trim("'")
        }
    }
    foreach ($name in @("POSTGRES_DB", "SUPERSET_DB_USER", "SUPERSET_DB_PASSWORD", "POSTGRES_PORT")) {
        $value = $backendSettings[$name]
        if ([string]::IsNullOrWhiteSpace($value) -or $value.StartsWith("REPLACE_")) {
            throw "Set $name in .env before using -OperationalMarts."
        }
    }
}

function Invoke-Compose {
    docker compose --project-directory $repoRoot -p $composeProject -f $composeFile -f $composeOverride --env-file $envFile @args
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Compose failed with exit code $LASTEXITCODE."
    }
}

function Wait-Superset([int]$timeoutSeconds = 300) {
    $deadline = (Get-Date).AddSeconds($timeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        $containerId = docker compose --project-directory $repoRoot -p $composeProject -f $composeFile -f $composeOverride --env-file $envFile ps -q superset
        if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($containerId)) {
            $state = docker inspect $containerId.Trim() --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}'
            if ($LASTEXITCODE -eq 0 -and $state.Trim() -eq "healthy") {
                Write-Host "Superset is healthy"
                return
            }
            if ($LASTEXITCODE -eq 0 -and $state.Trim() -in @("unhealthy", "exited", "dead")) {
                docker compose --project-directory $repoRoot -p $composeProject -f $composeFile -f $composeOverride --env-file $envFile logs --tail 80 superset superset-init
                throw "Superset entered state '$($state.Trim())'."
            }
        }
        Start-Sleep -Seconds 3
    }
    docker compose --project-directory $repoRoot -p $composeProject -f $composeFile -f $composeOverride --env-file $envFile logs --tail 80 superset superset-init
    throw "Superset did not become healthy within $timeoutSeconds seconds."
}

if ($SkipRegistration) {
    Invoke-Compose config --quiet
    if ($Profile) {
        Invoke-Compose exec -T superset python /app/atmosync/profile_snowflake_views.py
    }
    Invoke-Compose exec -T superset python /app/atmosync/create_atmosync_dashboard.py
    Write-Host "AtmoSync dashboard updated using the registered datasets."
    Write-Host "Superset: http://localhost:$($settings['SUPERSET_PORT'])"
    return
}

Invoke-Compose config --quiet
if ($Rebuild) {
    Invoke-Compose build superset superset-init
    Invoke-Compose up -d superset
} else {
    Invoke-Compose up -d --build superset
}
Wait-Superset

if (-not $SkipRegistration) {
    $payload = @{
        snowflake = @{
            account = $account
            username = $settings["SNOWFLAKE_USERNAME"]
            password = $settings["SNOWFLAKE_PASSWORD"]
            role = $settings["SNOWFLAKE_ROLE"]
            warehouse = $settings["SNOWFLAKE_WAREHOUSE"]
            database = $settings["SNOWFLAKE_DATABASE"]
            schema = $settings["SNOWFLAKE_SCHEMA"]
        }
    }
    if ($OperationalMarts) {
        $tcpProbe = Test-NetConnection -ComputerName "localhost" -Port ([int]$backendSettings["POSTGRES_PORT"]) -WarningAction SilentlyContinue
        if (-not $tcpProbe.TcpTestSucceeded) {
            throw "The PostgreSQL reader port is not reachable. Start the AtmoSync backend data services first, then rerun with -OperationalMarts."
        }
        $payload.username = $backendSettings["SUPERSET_DB_USER"]
        $payload.password = $backendSettings["SUPERSET_DB_PASSWORD"]
        $payload.host = "host.docker.internal"
        $payload.port = [int]$backendSettings["POSTGRES_PORT"]
        $payload.database = $backendSettings["POSTGRES_DB"]
    }
    $payloadJson = $payload | ConvertTo-Json -Depth 5 -Compress
    $payloadJson |
        docker compose --project-directory $repoRoot -p $composeProject -f $composeFile -f $composeOverride --env-file $envFile exec -T superset python /app/atmosync/superset_register.py
    if ($LASTEXITCODE -ne 0) {
        throw "Superset data-source registration failed. Check the configured Snowflake and PostgreSQL connections and reader grants."
    }
}

if ($Profile) {
    Invoke-Compose exec -T superset python /app/atmosync/profile_snowflake_views.py
}
Invoke-Compose exec -T superset python /app/atmosync/create_atmosync_dashboard.py

Write-Host "Superset, its registered data sources, and the AtmoSync dashboard are ready."
Write-Host "Superset: http://localhost:$($settings['SUPERSET_PORT'])"
