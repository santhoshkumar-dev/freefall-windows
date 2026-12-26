# The recogniser that is part of Windows, for the few things that must not leave this PC: a name, "stop", and letters and digits. It needs no download and no internet.
# The first line of the input says what to listen for: {"call": ["<rule>", ...], "spell": ["<rule>", ...]}, each a rule of the Speech Recognition Grammar Specification.
# Then comes one line for each piece of sound: "call" or "spell", a space, and 16 kHz mono PCM as base64. The answer is a line with how sure it is of the whole,
# how sure of the word that it is least sure of, and the words. "0 0" for none.
$ErrorActionPreference = 'Stop'
$out = New-Object IO.StreamWriter ([Console]::OpenStandardOutput()), (New-Object Text.UTF8Encoding $false)
$out.AutoFlush = $true
$in = New-Object IO.StreamReader ([Console]::OpenStandardInput()), ([Text.Encoding]::UTF8), $false, 65536
Add-Type -AssemblyName System.Speech
$who = [Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() | Where-Object { $_.Culture.TwoLetterISOLanguageName -eq 'en' } | Sort-Object { $_.Culture.Name -ne 'en-IN' } | Select-Object -First 1
if (-not $who) { $out.WriteLine('none'); exit }
$words = $in.ReadLine() | ConvertFrom-Json
$format = New-Object Speech.AudioFormat.SpeechAudioFormatInfo 16000, Sixteen, Mono

$ears = @{}
foreach ($kind in $words.PSObject.Properties) {
    $ear = New-Object Speech.Recognition.SpeechRecognitionEngine $who
    $ear.InitialSilenceTimeout = [TimeSpan]::Zero
    $ear.BabbleTimeout = [TimeSpan]::Zero
    $ear.EndSilenceTimeout = [TimeSpan]::FromSeconds(1.5)
    $ear.EndSilenceTimeoutAmbiguous = [TimeSpan]::FromSeconds(1.5)
    $ear.UpdateRecognizerSetting('CFGConfidenceRejectionThreshold', 0)
    $ear.UpdateRecognizerSetting('AdaptationOn', 0)         # it would take every sentence for a call, and learn that
    foreach ($rule in $kind.Value) {
        $rule = '<grammar version="1.0" xml:lang="' + $who.Culture.Name + '" root="r" xmlns="http://www.w3.org/2001/06/grammar"><rule id="r" scope="public">' + $rule + '</rule></grammar>'
        $ear.LoadGrammar((New-Object Speech.Recognition.Grammar (New-Object IO.MemoryStream (, [Text.Encoding]::UTF8.GetBytes($rule)))))
    }
    $ears[$kind.Name] = $ear
}
$out.WriteLine('ready')
while ($line = $in.ReadLine()) {
    $kind, $sound = $line.Split(' ', 2)
    $heard = @()
    $sure = 1.0
    $least = 1.0
    try {
        $ears[$kind].SetInputToAudioStream((New-Object IO.MemoryStream (, [Convert]::FromBase64String($sound))), $format)
        while ($found = $ears[$kind].Recognize()) { 
            $heard += $found.Text
            $sure = [Math]::Min($sure, $found.Confidence)
            $least = [Math]::Min($least, ($found.Words | Where-Object { $_.Text -ne '...' } | Measure-Object Confidence -Minimum).Minimum)
        }
    } catch [InvalidOperationException] { }       # the sound is at its end
    if ($heard) { $out.WriteLine([string]::Format([Globalization.CultureInfo]::InvariantCulture, '{0:F3} {1:F3} {2}', $sure, $least, ($heard -join ' '))) } else { $out.WriteLine('0 0') }
}
