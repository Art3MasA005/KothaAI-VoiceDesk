param([switch]$NoVoice)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$runtimePath = Join-Path $projectRoot '.local'
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
$webPath = Join-Path $projectRoot 'web'
$nodePath = (Get-Command node.exe).Source

if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw 'Python environment missing. Run uv sync first.'
}
if (-not (Test-Path -LiteralPath (Join-Path $webPath '.next\BUILD_ID'))) {
    throw 'Web production build missing. Run pnpm build in web first.'
}
New-Item -ItemType Directory -Force -Path $runtimePath | Out-Null

$previousEnvironment = @{}
foreach ($key in @('BACKEND_URL', 'BACKGROUND_JOBS', 'CHAT_COOKIE_SECURE')) {
    $previousEnvironment[$key] = [Environment]::GetEnvironmentVariable($key, 'Process')
}

try {
    $env:BACKEND_URL = 'http://127.0.0.1:8010'
    $env:BACKGROUND_JOBS = 'false'
    $env:CHAT_COOKIE_SECURE = 'false'

    if (-not (Get-NetTCPConnection -LocalPort 8010 -State Listen -ErrorAction SilentlyContinue)) {
        $backendProcess = Start-Process -FilePath $pythonPath `
            -ArgumentList @('-X', 'utf8', '-m', 'uvicorn', 'backend.app.main:app', '--host', '127.0.0.1', '--port', '8010') `
            -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput (Join-Path $runtimePath 'backend.out.log') `
            -RedirectStandardError (Join-Path $runtimePath 'backend.err.log')
        Write-Output "Started backend (PID $($backendProcess.Id))"
    } else {
        Write-Output 'Port 8010 already has a listener; kept it running.'
    }

    if (-not (Get-NetTCPConnection -LocalPort 3000 -State Listen -ErrorAction SilentlyContinue)) {
        $webProcess = Start-Process -FilePath $nodePath `
            -ArgumentList @('node_modules/next/dist/bin/next', 'start', '--hostname', '127.0.0.1', '--port', '3000') `
            -WorkingDirectory $webPath -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput (Join-Path $runtimePath 'web.out.log') `
            -RedirectStandardError (Join-Path $runtimePath 'web.err.log')
        Write-Output "Started storefront (PID $($webProcess.Id))"
    } else {
        Write-Output 'Port 3000 already has a listener; kept it running.'
    }

    if (-not $NoVoice) {
        $existingWorker = Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" |
            Where-Object { $_.CommandLine -match '(?:-m\s+agent\.main|agent[\\/]main\.py)\s+(?:dev|start)' }
        if (-not $existingWorker) {
            $voiceProcess = Start-Process -FilePath $pythonPath `
                -ArgumentList @('-X', 'utf8', '-m', 'agent.main', 'dev') `
                -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru `
                -RedirectStandardOutput (Join-Path $runtimePath 'voice.out.log') `
                -RedirectStandardError (Join-Path $runtimePath 'voice.err.log')
            Write-Output "Started voice worker (PID $($voiceProcess.Id))"
        } else {
            Write-Output 'Voice worker is already running.'
        }
    }
} finally {
    foreach ($key in $previousEnvironment.Keys) {
        [Environment]::SetEnvironmentVariable($key, $previousEnvironment[$key], 'Process')
    }
}

Write-Output 'Storefront: http://127.0.0.1:3000'
Write-Output 'Backend: http://127.0.0.1:8010/health'
Write-Output 'Automatic customer email is disabled. Commerce jobs follow COMMERCE_JOBS in .env.'
