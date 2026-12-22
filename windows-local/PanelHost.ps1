param([switch]$Stop)
$ErrorActionPreference='Stop'
# Embedded Python may inherit PowerShell Core module paths. Use the Windows inbox cmdlets.
$env:PSModulePath=Join-Path $PSHOME 'Modules'
Import-Module Microsoft.PowerShell.Utility -ErrorAction Stop
Set-Location $PSScriptRoot
$paths=@{
 llama='llama\llama-server.exe'
 whisper='whisper\Release\whisper-server.exe'
 whisperTurbo='whisper-vulkan\whisper-server.exe'
 brain='app\brain\python\python.exe'
 client='app\bin\freefall-windows.exe'
}
$owned=@{}
function Stop-LocalStack {
 foreach($key in 'brain','whisperTurbo','whisper','llama'){
   $p=$owned[$key]
   if($p -and !$p.HasExited -and $p.Path -eq (Join-Path $PSScriptRoot $paths[$key])){
     $p.Kill()
     [void]$p.WaitForExit(5000)
   }
 }
}
if($Stop){ Write-Output 'Use Stop services in the owning Freefall tray session.'; return }
function Assert-Running {
 if($end.IsCompleted){throw 'Panel disconnected'}
}
function Start-LocalService($key,$arguments){
 Assert-Running
 $p=Start-Process -RedirectStandardInput $empty -FilePath (Join-Path $PSScriptRoot $paths[$key]) -WorkingDirectory $PSScriptRoot -ArgumentList $arguments -WindowStyle Hidden -PassThru -RedirectStandardOutput "$PSScriptRoot\logs\$key.out" -RedirectStandardError "$PSScriptRoot\logs\$key.log"
 $owned[$key]=$p
 return $p
}
function Wait-LocalService($p,$port,$seconds=180){
 for($i=0;$i -lt $seconds;$i++){
   Assert-Running
   if($p.HasExited){throw "Startup failed on port $port. See logs."}
   if(Get-NetTCPConnection -State Listen -LocalAddress 127.0.0.1 -LocalPort $port -OwningProcess $p.Id -ErrorAction SilentlyContinue){return}
   Start-Sleep -Seconds 1
 }
 throw "Timeout on port $port. See logs."
}
function Start-VoiceService([switch]$BaseOnly){
 $common=' --host 127.0.0.1 --port 8178 --inference-path /v1/audio/transcriptions -l en -nth 0.45 -sns -t 4'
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
     # The panel owns stdin. Never let Python wait on the asynchronous shutdown pipe.
     $info=New-Object System.Diagnostics.ProcessStartInfo
     $info.FileName=$voicePython
     $info.WorkingDirectory=$PSScriptRoot
     $info.UseShellExecute=$false
     $info.CreateNoWindow=$true
     $info.RedirectStandardInput=$true
     $info.Arguments='-I -B -c "import sys,os; sys.path.insert(0,os.getcwd()); from ffdesk.live_voice import recognize; recognize(bytes(64000), str())"'
     $warm=[Diagnostics.Process]::Start($info)
     $warm.StandardInput.Close()
     try {
       for($attempt=0;$attempt -lt 120 -and !$warm.WaitForExit(250);$attempt++){Assert-Running}
       if(!$warm.HasExited -or $warm.ExitCode -ne 0){throw 'Turbo failed the transcription probe.'}
     } finally {
       if(!$warm.HasExited){$warm.Kill(); [void]$warm.WaitForExit(3000)}
       $warm.Dispose()
     }
     [Console]::WriteLine('Voice ready: Whisper Turbo (Vulkan), English')
     return $turbo
   } catch {
     [Console]::WriteLine("Voice fallback: $($_.Exception.Message)")
     if($turbo -and !$turbo.HasExited){
       $turbo.Kill()
       $turbo.WaitForExit()
     }
   }
 }
 $base=Start-LocalService whisper ('-m models\ggml-base.bin'+$common)
 Wait-LocalService $base 8178
 [Console]::WriteLine('Voice ready: Whisper Base (CPU), English')
 return $base
}
$env:FREEFALL_OWNER_TOKEN=$null
$control=New-Object System.IO.StreamReader([Console]::OpenStandardInput())
$token=$control.ReadLine()
if(!$token){throw 'Missing session key'}
$end=$control.ReadLineAsync()
# A model switch restarts this script: wait until the previous llama-server has really
# exited, or llama.cpp's automatic fit sees too little free VRAM and silently puts layers
# on the CPU (that is what made Qwen run at 9 tokens/s).
for($i=0;$i -lt 40;$i++){
 Assert-Running
 $old=Get-Process -Name llama-server,whisper-server -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$PSScriptRoot*" }
 if(!$old -and !(Get-NetTCPConnection -State Listen -LocalPort 8080,8178,8765 -ErrorAction SilentlyContinue)){break}
 Start-Sleep -Milliseconds 500
}
if(Get-NetTCPConnection -State Listen -LocalPort 8080,8178,8765 -ErrorAction SilentlyContinue){throw 'Port 8080, 8178 or 8765 is busy. Close the conflicting service first.'}
New-Item -ItemType Directory -Force logs | Out-Null
Get-ChildItem Env: | Where-Object {$_.Name -match '^(FREEFALL_|LLAMA_ARG_|OPENAI_|HTTP_PROXY$|HTTPS_PROXY$|ALL_PROXY$)'} | ForEach-Object { Remove-Item "Env:$($_.Name)" }
$env:NO_PROXY='127.0.0.1,localhost'
$empty=[IO.Path]::GetTempFileName()
try {
 $registry=Get-Content -Raw profiles.json | ConvertFrom-Json
 $profile=$registry.($env:PANEL_MODEL)
 if(!$profile){throw 'Unknown model profile'}
 $config=$profile.config
 foreach($field in 'model','projector'){
   $path=Join-Path models $profile.$field
   if(!(Test-Path -LiteralPath $path)){throw "Missing $field"}
   $hash=$profile.($field+'Hash')
   if($hash -and (Get-FileHash -LiteralPath $path).Hash -ne $hash){throw "Wrong $field hash"}
 }
 $argsModel="-m models\$($profile.model) --mmproj models\$($profile.projector) --alias $($profile.alias)"
 $env:PANEL_MAX_EDGE=[string]$profile.edge
 $reason=$profile.flags
 $llama=Start-LocalService llama ($argsModel+' --host 127.0.0.1 --port 8080 -ngl all -fa on -c 8192 -np 1 --offline --no-webui '+$reason+' -lv 4')
 Wait-LocalService $llama 8080
 $ready=$false
 for($i=0;$i -lt 180;$i++){
  Assert-Running
  if($llama.HasExited){break}
  try { $ready=(Invoke-RestMethod http://127.0.0.1:8080/health -TimeoutSec 3).status -eq 'ok' } catch {}
  if($ready){break}
  Start-Sleep 1
 }
 if(!$ready){throw 'Model did not load. See logs\llama.log.'}
 $models=Invoke-RestMethod http://127.0.0.1:8080/v1/models -TimeoutSec 5
 if($llama.HasExited -or $models.data.id -notcontains $profile.alias){throw 'Unexpected model identity'}
 [Console]::WriteLine("MODEL "+$profile.alias)
 if($profile.parser -eq 'computer_use' -and !(Select-String -Path logs\llama.log -Pattern 'offloaded [1-9]\d*/\d+ layers' -Quiet)){throw 'Model has no GPU offload'}
 $voice=Start-VoiceService
 $voiceIsTurbo=$voice.Path -eq (Join-Path $PSScriptRoot $paths.whisperTurbo)
 $off=Select-String -Path "$PSScriptRoot\logs\llama.log" -Pattern 'offloaded (\d+)/(\d+) layers' -ErrorAction SilentlyContinue | Select-Object -Last 1
 if($off){ $m=$off.Matches[0]; [Console]::WriteLine("GPU layers "+$m.Groups[1].Value+"/"+$m.Groups[2].Value) }
 $env:FREEFALL_OWNER_TOKEN=$token
 $env:FREEFALL_OWNER_BRAIN='ws://127.0.0.1:8765/v1/session'
 $env:FREEFALL_CONFIRMATIONS=$env:PANEL_CONFIRMATIONS
 $brain=Start-LocalService brain "-I -B PanelBrain.py serve --config $config --only-named-hosted"
 Wait-LocalService $brain 8765
 if(!$env:FREEFALL_OWNER_TOKEN){throw 'Missing session key'}
 Assert-Running
 foreach($pair in @(@($llama,8080),@($voice,8178),@($brain,8765))){
   if($pair[0].HasExited -or !(Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort $pair[1] -State Listen -OwningProcess $pair[0].Id -ErrorAction SilentlyContinue)){
     throw "Service ownership changed before readiness."
   }
 }
 [Console]::WriteLine('READY')
 while(!$end.Wait(500)){
  if($brain.HasExited -or $llama.HasExited){throw 'Service exited. See logs.'}
  if($voice.HasExited){
    if(!$voiceIsTurbo){throw 'Whisper Base exited. See logs.'}
    [Console]::WriteLine('Voice fallback: Whisper Turbo exited.')
    $voice=Start-VoiceService -BaseOnly
    $voiceIsTurbo=$false
  }
 }
} finally {
 try { Stop-LocalStack } finally { Remove-Item -LiteralPath $empty -ErrorAction SilentlyContinue }
}
