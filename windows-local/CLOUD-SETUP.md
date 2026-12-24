# Set up cloud models

1. Launch the installed Freefall shortcut or open FreefallDesk.pyw with the existing Python and PySide6 installation.
2. Open **Settings → Models**, choose Cloud or Hybrid, select a provider and enter the HTTPS base URL if shown.
3. Enter the API key in the masked field and select **Save key**. You can replace or remove it from the same provider and endpoint.
4. Use **Refresh model list** where available. Select a model or enter the model or deployment ID from the provider console. **Test generation** sends a synthetic prompt only after you approve the potential charge.
5. Choose **Cloud** or **Hybrid**. In View, try “What is two plus two?” If review is on, select **Send once**.
6. For Cloud Drive, select Drive, grant Drive consent and review sharing if prompted. Start Gemini Live once to give successive commands.
7. Stop ends an active request. Choose **Local** in Models to switch back.

If discovery succeeds and generation fails, confirm the selected model supports that API and check the provider's access or billing settings. If your network requires an HTTP proxy, this build uses direct connections and may fail to reach the provider.

## Voice only

1. Start Freefall with `Start.bat`. At the first start it asks everything aloud. Answer aloud.
2. A key or a settings file has to be entered once with keyboard or mouse. Freefall opens the page, waits, and goes on by itself when it is there. Never read a key aloud.
3. Speech is recognised on this PC. Only the text of your request, the names of what is on the screen of the app, and sometimes a picture of the window go to the provider.
4. "Freefall settings" opens the settings later. "Set up hands-free" goes through the set-up again.

[HANDS-FREE.md](HANDS-FREE.md) has everything you can say. [CLOUD-PROVIDERS.md](CLOUD-PROVIDERS.md) lists the providers, also Microsoft Foundry.

## Rollback

Exit Freefall after removing saved keys in Models for each provider and endpoint you configured. Open PowerShell in the installed FreefallLocal folder. Review the manifest first if you have edited these files since installation. Restore the originals in both source trees and remove files that this change created.

    $manifest = Get-Content -Raw -LiteralPath 'backups/cloud-integration/manifest.json' | ConvertFrom-Json
    foreach ($entry in $manifest) {
        if ($entry.existing -and (Get-FileHash -LiteralPath $entry.backup).Hash -ne $entry.sha256) {
            throw "Backup failed verification: $($entry.backup)"
        }
    }
    foreach ($entry in $manifest) {
        if ($entry.existing) {
            Copy-Item -LiteralPath $entry.backup -Destination $entry.path -Force
        } elseif (Test-Path -LiteralPath $entry.path -PathType Leaf) {
            Remove-Item -LiteralPath $entry.path -Force
        }
    }

The restored version ignores the local cloud preference fields.

## Gemini without local models

The installed app starts in Cloud mode with Google Gemini selected. Gemini Helium handles text. Gemini Live 1 handles voice through the same Gemini key. Cloud mode blocks local service startup and local fallback. Hybrid retains the option to run local models.

Save your key in **Settings → Models**. Refresh the catalog to populate the dropdown with eligible generation models returned for that key. The recommendation is shown first when the account catalog includes it. Existing model selections are kept until you change them.

## Gemini limits

On 22 December 2026 a free key allowed 20 Gemini Helium requests a day. A Drive task uses two or more. Freefall shows when the limit is reached and when it resets. For regular use, enable billing on the key's project in Google AI Studio.

## Continuous Gemini Live

Click the microphone once or tap the displayed talk shortcut. Wait for Listening. Speak normally, then pause. Continue with another command without touching the microphone. When a new transcript starts during an action, Freefall cancels the active task before processing a replacement. The first transcript fragment can interrupt work. Only completed user transcripts can start actions. Background speech can interrupt or start tasks.

Say “stop” to cancel work and stay connected. Say “stop listening” or use the microphone shortcut again to disconnect. Ctrl+Alt+X stops work and ends listening. The live indicator remains visible when the command bar is hidden. Changing modes or opening Settings or History ends the stream. The microphone remains off at launch unless you turn on Start listening when Freefall opens in Settings → Voice.

Continuous listening requires Send audio directly to Gemini. Disable continuous listening for the original single-clip mode. In continuous mode View answers in text to avoid speaker feedback. In Drive, Automatic Drive, direct task sharing and immediate voice execution enable hands-free commands. Turn off immediate execution to review transcriptions.
