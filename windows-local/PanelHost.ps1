param([switch]$Stop)
$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
$paths=@{
 llama='llama\llama-server.exe'
 whisper='whisper\Release\whisper-server.exe'
 whisperTurbo='whisper-vulkan\whisper-server.exe'
 brain='app\brain\python\python.exe'
 client='app\bin\freefall-windows.exe'
}
function Stop-LocalStack {
 foreach($key in 'client','brain','whisperTurbo','whisper','llama'){
   $expected=Join-Path $PSScriptRoot $paths[$key]
   Get-Process -Name ([IO.Path]::GetFileNameWithoutExtension($expected)) -ErrorAction SilentlyContinue |
     Where-Object { $_.Path -eq $expected } | Stop-Process -ErrorAction SilentlyContinue
 }
}
if($Stop){Stop-LocalStack; return}
function Start-LocalService($key,$arguments){
 $p=Start-Process -FilePath (Join-Path $PSScriptRoot $paths[$key]) -WorkingDirectory $PSScriptRoot -ArgumentList $arguments -WindowStyle Hidden -PassThru -RedirectStandardOutput "$PSScriptRoot\logs\$key.out" -RedirectStandardError "$PSScriptRoot\logs\$key.log"
 return $p
}
function Wait-LocalService($p,$port,$seconds=180){
 for($i=0;$i -lt $seconds;$i++){
   if($p.HasExited){throw "Startup failed on port $port. See logs."}
   if(Get-NetTCPConnection -State Listen -LocalPort $port -OwningProcess $p.Id -ErrorAction SilentlyContinue){return}
   Start-Sleep -Seconds 1
 }
 throw "Timeout on port $port. See logs."
}
function Start-VoiceService([switch]$BaseOnly){
 $common=' --host 127.0.0.1 --port 8178 --inference-path /v1/audio/transcriptions -l auto -t 4'
 $turbo=$null
 if(!$BaseOnly){
   try {
     $turbo=Start-LocalService whisperTurbo ('-m models\ggml-large-v3-turbo-q5_0.bin -bo 1'+$common)
     Wait-LocalService $turbo 8178 20
     if(!(Select-String -Path logs\whisperTurbo.log -Pattern 'using Vulkan\d+ backend' -Quiet)){
       throw 'Turbo did not initialize the Vulkan backend.'
     }
     # Confirm the actual transcription route and warm a short request using synthetic silence.
     $voicePython=Join-Path $PSScriptRoot $paths.brain
     & $voicePython -B -c 'import sys,os; sys.path.insert(0,os.getcwd()); from ffdesk.live_voice import recognize; recognize(bytes(64000), str())' | Out-Null
     if($LASTEXITCODE -ne 0){throw 'Turbo failed the transcription probe.'}
     [Console]::WriteLine('Voice ready: Whisper Turbo (Vulkan), Tamil and English autodetection')
     return $turbo
   } catch {
     [Console]::WriteLine("Voice fallback: $($_.Exception.Message)")
     if($turbo -and !$turbo.HasExited){
       Stop-Process -Id $turbo.Id -ErrorAction SilentlyContinue
       $turbo.WaitForExit()
     }
   }
 }
 $base=Start-LocalService whisper ('-m models\ggml-base.bin'+$common)
 Wait-LocalService $base 8178
 [Console]::WriteLine('Voice ready: Whisper Base (CPU)')
 return $base
}
# A model switch restarts this script: wait until the previous llama-server has really
# exited, or llama.cpp's automatic fit sees too little free VRAM and silently puts layers
# on the CPU (that is what made Qwen run at 9 tokens/s).
for($i=0;$i -lt 40;$i++){
 $old=Get-Process -Name llama-server,whisper-server -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$PSScriptRoot*" }
 if(!$old -and !(Get-NetTCPConnection -State Listen -LocalPort 8080,8178,8765 -ErrorAction SilentlyContinue)){break}
 Start-Sleep -Milliseconds 500
}
if(Get-NetTCPConnection -State Listen -LocalPort 8080,8178,8765 -ErrorAction SilentlyContinue){throw 'Port 8080, 8178 or 8765 is busy. Close the conflicting service first.'}
New-Item -ItemType Directory -Force logs | Out-Null
Get-ChildItem Env: | Where-Object {$_.Name -match '^(FREEFALL_|LLAMA_ARG_|OPENAI_|HTTP_PROXY$|HTTPS_PROXY$|ALL_PROXY$)'} | ForEach-Object { Remove-Item "Env:$($_.Name)" }
$env:NO_PROXY='127.0.0.1,localhost'
try {
 $config='local.toml'
 $argsModel='-m models\Qwen3.5-9B-Q4_K_M.gguf --mmproj models\mmproj-F16.gguf --alias Qwen3.5-9B'
$reason='--reasoning off'
 if($env:PANEL_MODEL -eq 'fast'){
   $config='fast.toml'
   # Previous Fast model (rollback): -m models\LFM3-VL-2B-QAD-Q4_0.gguf --mmproj models\mmproj-LFM3-VL-2B-F16.gguf --alias LFM3-VL-2B --temp 0.1 --top-k 50 --top-p 1 --min-p 0 --repeat-penalty 1.1
  # Holo plans with thinking (budget-capped); clicks and checks turn it off per request.
  $reason='--reasoning auto --reasoning-format deepseek --reasoning-budget 512'
  $argsModel='-m models\Holo-3.1-4B-q4_k_m.gguf --mmproj models\Holo-3.1-4B-f16.mmproj --alias Holo-3.1-4B --temp 0.1 --top-k 20 --top-p 0.95 --min-p 0'
   $env:PANEL_MAX_EDGE='1024'
 } else { $env:PANEL_MAX_EDGE='1024' }
 $llama=Start-LocalService llama ($argsModel+' --host 127.0.0.1 --port 8080 -ngl all -fa on -c 8192 -np 1 --offline --no-webui '+$reason+' -lv 4')
 Wait-LocalService $llama 8080
 $ready=$false
 for($i=0;$i -lt 180;$i++){
  if($llama.HasExited){break}
  try { $ready=(Invoke-RestMethod http://127.0.0.1:8080/health -TimeoutSec 3).status -eq 'ok' } catch {}
  if($ready){break}
  Start-Sleep 1
 }
 if(!$ready){throw 'Model did not load. See logs\llama.log.'}
 $voice=Start-VoiceService
 $voiceIsTurbo=$voice.Path -eq (Join-Path $PSScriptRoot $paths.whisperTurbo)
 $off=Select-String -Path "$PSScriptRoot\logs\llama.log" -Pattern 'offloaded (\d+)/(\d+) layers' -ErrorAction SilentlyContinue | Select-Object -Last 1
 if($off){ $m=$off.Matches[0]; [Console]::WriteLine("GPU layers "+$m.Groups[1].Value+"/"+$m.Groups[2].Value) }
 $bytes=New-Object byte[] 32
 $rng=[Security.Cryptography.RandomNumberGenerator]::Create()
 $rng.GetBytes($bytes)
 $rng.Dispose()
 $env:FREEFALL_OWNER_TOKEN=[Console]::ReadLine()
 $env:FREEFALL_OWNER_BRAIN='ws://127.0.0.1:8765/v1/session'
 $env:FREEFALL_CONFIRMATIONS=$env:PANEL_CONFIRMATIONS
 $brain=Start-LocalService brain "-I -B PanelBrain.py serve --config $config --only-named-hosted"
 Wait-LocalService $brain 8765
 if(!$env:FREEFALL_OWNER_TOKEN){throw 'Missing session key'}
 [Console]::WriteLine('READY')
 $end=[Console]::In.ReadLineAsync()
 while(!$end.Wait(500)){
  if($brain.HasExited -or $llama.HasExited){throw 'Service exited. See logs.'}
  if($voice.HasExited){
    if(!$voiceIsTurbo){throw 'Whisper Base exited. See logs.'}
    [Console]::WriteLine('Voice fallback: Whisper Turbo exited.')
    $voice=Start-VoiceService -BaseOnly
    $voiceIsTurbo=$false
  }
 }
} finally { Stop-LocalStack }
