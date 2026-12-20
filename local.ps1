param([ValidateSet('check','api','web','model')] [string]$Mode = 'check')
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$python = '.\.venv\Scripts\python.exe'
if ($Mode -in 'api','check' -and !(Test-Path -LiteralPath $python)) { throw 'Python sanal ortami eksik.' }
if ($Mode -eq 'web' -and (!(Get-Command npm.cmd -ErrorAction SilentlyContinue) -or !(Test-Path '.\frontend\node_modules\vite\bin\vite.js'))) { throw 'npm veya Vite eksik.' }
if ($Mode -eq 'check') {
    & $python -X utf8 -B -m backend.app.preflight
    exit $LASTEXITCODE
}
$port = @{api=8000;web=5173;model=11435}[$Mode]
if ([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners().Port -contains $port) {
    throw "Port $port kullanimda. Calisan hizmeti kontrol edin."
}
switch ($Mode) {
    api { & $python -B -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 }
    web { Set-Location frontend; npm.cmd run dev }
    model {
        $env:OLLAMA_HOST='127.0.0.1:11435'
        $env:OLLAMA_NO_CLOUD='1'
        $env:OLLAMA_MODELS=Join-Path $PSScriptRoot 'model-cache\ollama-models'
        $exe = '.\model-cache\ollama-0.40.23\ollama.exe'
        if (!(Test-Path $exe)) { $exe = (Get-Command ollama.exe -ErrorAction Stop).Source }
        & $exe serve
    }
}
