#Requires -Version 5.1
[CmdletBinding()]
param([switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
$local = Join-Path $env:LOCALAPPDATA 'LinearOptStudio'
$runtime = Join-Path $local 'runtime'
$compose = Join-Path $runtime 'compose.yml'
$original = Join-Path $runtime 'compose.pre-ami1.yml'
$identity = Join-Path $env:USERPROFILE '.linearopt\Configure-ClerkDev.ps1'
$node = Join-Path $local 'tools\node-v24.22.1-win-x64\node.exe'
$image = 'linearoptstudio-dev-python:3.11.17'
$prefix = 'linearoptstudio_local'
$mongo = "$prefix-mongo-1"
$api = "$prefix-api-1"
$worker = "$prefix-worker-1"
$site = 'http://127.0.0.1:3000'
$service = 'http://127.0.0.1:8000'
$utf8 = [Text.UTF8Encoding]::new($false)
$OutputEncoding = $utf8

function Assert-NativeResult([string]$Action) {
    if ($LASTEXITCODE -ne 0) { throw "$Action failed ($LASTEXITCODE)" }
}
function Get-LocalWebOwner {
    $sockets = @(Get-NetTCPConnection -State Listen -LocalPort 3000 -ErrorAction SilentlyContinue)
    if ($sockets.Count -eq 0) { return $null }
    if ($sockets.Count -ne 1 -or $sockets[0].LocalAddress -ne '127.0.0.1') { throw 'Unexpected listener on port 3000' }
    $process = Get-CimInstance Win32_Process -Filter "ProcessId=$($sockets[0].OwningProcess)"
    $src = (Invoke-WebRequest -UseBasicParsing "$site/src/pages/JobDetail.tsx" -TimeoutSec 10).Content
    if ($process.Name -ne 'node.exe' -or $process.CommandLine -notmatch 'vite[\\/]bin[\\/]vite\.js' -or
        -not $src.Contains($frontend.Replace('\','/') + '/src/pages/JobDetail.tsx')) {
        throw 'Port 3000 is not served by this worktree. Refusing to stop an unrelated process.'
    }
    return Get-Process -Id $process.ProcessId
}
function Assert-BackendMount([string]$Container) {
    if ((docker inspect --format '{{.State.Running}}' $Container) -ne 'true') {
        throw "Service is not running: $Container"
    }
    $mounts = docker inspect --format '{{json .Mounts}}' $Container | ConvertFrom-Json
    Assert-NativeResult 'Backend mount inspection'
    $src = ($mounts | Where-Object { $_.Destination -eq '/app/backend' -and -not $_.RW }).Source
    if ($src.Replace('/','\') -ne $backend) { throw "Unexpected backend source for $Container" }
}
function Test-ReadyBuild {
    try {
        $r = Invoke-WebRequest -UseBasicParsing "$service/api/ready" -TimeoutSec 4
        $data = $r.Content | ConvertFrom-Json
        return ($r.StatusCode -eq 200 -and [string]$r.Headers['X-LinearOpt-Build'] -ceq $build -and
                $data.status -eq 'ready' -and $data.production_ready -eq $false -and
                ($data.release_blockers -join ',') -ceq 'non_live_environment')
    } catch { return $false }
}
function Test-WebBuild {
    try {
        $src = (Invoke-WebRequest -UseBasicParsing "$site/src/main.tsx" -TimeoutSec 5).Content
        $apiSrc = (Invoke-WebRequest -UseBasicParsing "$site/src/lib/api.ts" -TimeoutSec 5).Content
        return $src.Contains($build) -and $apiSrc.Contains($service)
    } catch { return $false }
}

if ((Split-Path (Split-Path $root -Parent) -Leaf) -ne 'ami1' -or
    (git -C $root branch --show-current) -ne 'codex/mathematical-intelligence-1') {
    throw 'Start from the designated ami1 checkout.'
}
foreach ($path in @($node, $identity, $compose, "$frontend/node_modules/vite/bin/vite.js", "$backend/local_runtime.py")) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "Local prerequisite missing $path" }
}
if (Test-Path -LiteralPath "$backend/.env") { throw 'Private environment files must stay outside the backend mount.' }
if ((docker info --format '{{.CgroupVersion}}/{{.CgroupDriver}}') -ne '2/cgroupfs') {
    throw 'Docker Desktop with Linux cgroup v2 and cgroupfs is required.'
}
$dbMounts = docker inspect --format '{{json .Mounts}}' $mongo | ConvertFrom-Json
$volume = ($dbMounts | Where-Object Destination -eq '/data/db').Name
if ($volume -ne 'linearoptstudio_local_linearopt_mongo_data') { throw 'Expected the existing local Mongo volume.' }
$mongoId = docker inspect --format '{{.Id}}' $mongo
$ui = & $node "$PSScriptRoot/ui-revision.mjs"
Assert-NativeResult 'UI fingerprint'
if ($ui -cnotmatch '^[a-f0-9]{64}$') { throw 'Invalid UI build' }
$env:LINEAROPT_BACKEND_DIR = $backend
$build = docker run --rm --network none --read-only --cap-drop ALL --user 19027:19027 -e "LINEAROPT_UI_REVISION=$ui" -v "$($backend):/app/backend:ro" -w /app/backend $image python -B local_runtime.py
Assert-NativeResult 'API and Worker fingerprint'
if ($build -cnotmatch '^[a-f0-9]{64}$') { throw 'Invalid backend build' }
$web = Get-LocalWebOwner
$webReady = $web -and (Test-WebBuild)
if (-not $CheckOnly) {
    if (-not (Test-Path -LiteralPath $original)) {
        if (Select-String -LiteralPath $compose -SimpleMatch 'compose.pre-ami1.yml' -Quiet) { throw 'Missing base Compose file.' }
        [IO.File]::Copy($compose, $original, $false)
    } elseif (-not (Select-String -LiteralPath $compose -SimpleMatch 'compose.pre-ami1.yml' -Quiet) -and
              (Get-FileHash -LiteralPath $original).Hash -ne (Get-FileHash -LiteralPath $compose).Hash) {
        throw 'Unexpected changes in local Compose configuration.'
    }
    $template = [IO.File]::ReadAllText("$PSScriptRoot/compose.template.yml")
    $rendered = $template.Replace('__UI__',$ui).Replace('__BUILD__',$build).Replace('__BACKEND__',$backend.Replace('\','/').Replace("'","''"))
    $candidate = Join-Path $runtime 'compose.ami1.stage.yml'
    [IO.File]::WriteAllText($candidate, $rendered, $utf8)
    docker compose -p $prefix -f $candidate config --quiet
    Assert-NativeResult 'Compose validation'
    Get-Content -LiteralPath "$PSScriptRoot/delegate.sh" -Raw | wsl.exe -d docker-desktop -u root --exec sh -c "tr -d '\015' | sh -eu"
    Assert-NativeResult 'Dedicated job subtree'
    docker compose -p $prefix -f $candidate run --rm --no-deps -T worker python -B -c "import containment,local_runtime,os;assert containment.service_ready() and local_runtime.BUILD=='$build' and not os.environ.get('CLERK_SECRET_KEY')"
    Assert-NativeResult 'Nonprivileged kernel and source preflight'
    if ((docker inspect -f '{{.State.Running}}' $mongo) -ne 'true') {
        docker start $mongo
        Assert-NativeResult 'Existing database start'
    }
    $busy = docker compose -p $prefix -f $candidate run --rm --no-deps -T worker python -B -c "from core import sync_db;from job_store import TERMINAL;print(sync_db.jobs.count_documents({'state':{'`$nin':list(TERMINAL)}}))"
    Assert-NativeResult 'Local queue check'
    if ($busy -ne '0') { throw 'Active jobs found. Wait for completion before switching builds.' }
    [IO.File]::Copy($candidate, $compose, $true)
    docker compose -p $prefix -f $compose up -d --no-deps worker
    Assert-NativeResult 'Worker startup'
    Assert-BackendMount $worker
    if (-not (Test-ReadyBuild)) {
        # Do not read, copy or print credentials. Only the installed Development
        # configurator can supply them to the existing local API service.
        & powershell.exe -NonInteractive -File $identity -ApplyStored *> $null
        $configExit = $LASTEXITCODE
        # The installed helper also checks /ready. A replaced worker's heartbeat
        # can block it for 30 seconds. Require a fresh matching response below.
        if ($configExit -ne 0 -and $configExit -ne 1) { throw 'Stored Clerk Development configuration unavailable.' }
    }
    $until = (Get-Date).AddSeconds(50)
    while (-not (Test-ReadyBuild) -and (Get-Date) -lt $until) { Start-Sleep -Seconds 1 }
}
Assert-BackendMount $worker
Assert-BackendMount $api
if ($mongoId -ne (docker inspect --format '{{.Id}}' $mongo)) { throw 'Database identity changed.' }
if (-not (Test-ReadyBuild)) { throw 'Matching isolated Worker and Development API required. Check /api/ready.' }
if (-not $CheckOnly -and -not $webReady) {
    if ($web -and -not $web.HasExited) {
        Stop-Process -InputObject $web -ErrorAction Stop
        if (-not $web.WaitForExit(5000)) { throw 'Vite did not stop.' }
    }
    $env:VITE_BACKEND_URL = $service
    $env:LINEAROPT_LOCAL_BUILD = $build
    $vite = Start-Process -FilePath $node -ArgumentList @('node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','3000','--strictPort') -WorkingDirectory $frontend -WindowStyle Hidden -PassThru
    $until = (Get-Date).AddSeconds(45)
    while (-not (Test-WebBuild) -and (Get-Date) -lt $until -and -not $vite.HasExited) { Start-Sleep -Milliseconds 500 }
    if ($vite.HasExited) { throw 'Vite startup failed.' }
}
if (-not (Get-LocalWebOwner) -or -not (Test-WebBuild) -or -not (Test-ReadyBuild)) { throw 'Local version check failed.' }
Write-Output "LinearOpt Studio $site | API and isolated Worker matched $($build.Substring(0,12)) | production NO-GO"
