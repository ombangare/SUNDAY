# SUNDAY source candidate — start on Windows

Run `SETUP.bat` in the project root for a read-only readiness check. It reports missing packages, local models, microphone access and the app build. Run `scripts\setup.ps1` only when the check reports missing dependencies.

Run `VOICE_TEST.bat` in the same folder and say “Hey SUNDAY, hello” during the eight-second window. It prints the microphone signal and local transcription without saving the audio. This checks your voice directly; the setup check only confirms that Windows exposes a microphone.

The idle “Hey SUNDAY” wake check uses local Whisper restricted to English and Hindi for Hinglish speech, with deterministic decoding and short wake windows. If the phrase is still missed, run `VOICE_TEST.bat --save` and say it once. Only that optional command saves `voice-sample.wav` in the project folder, which you can attach for diagnosis and delete afterward. The ordinary voice test does not save audio.

The wake listener uses a second local Whisper check for short or quiet speech that the first speech detector may miss. Say `Sunday` or `Hey Sunday` at your usual volume. The greeting opens an eight-second command window, and each reply opens an eight-second follow-up window. Use the microphone status in the panel to see whether the device initialized.

Use a separate folder. Keep original frontend and previous installations. From the extracted `sunday` root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

Python 3.11, Node and Ollama are already installed on Bot_Pc. Ensure `ollama list` shows `qwen2.5:3b`. Setup downloads models only if missing in Hugging Face cache. Existing `node_modules` from the exact frontend may be reusable; setup still verifies install/build. Kokoro may require local phonemizer dependencies; if model warmup fails, inspect the actual error rather than assuming voice works. For text-only diagnosis set `$env:SUNDAY_VOICE='0'` before starting.

## Groq online speech recognition
Create your own free-tier key at https://console.groq.com/keys. Do not share it in chat. Run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-online.ps1
```

Enter the key privately at the prompt. Then type `use the internet` in SUNDAY. A separate command after the wake phrase uses Groq Turbo when configured and online. Wake detection, Stop, and a wake phrase spoken in the same breath as the command use local Whisper. Say `work offline` to switch back. No API key is required for local mode.

## Hands-free voice

SUNDAY listens for the wake phrase when it starts. Say **“Hey SUNDAY, open Notepad”** or say **“Hey SUNDAY”** and wait for **“Hi, I'm listening.”** You have eight seconds to start your command. After each reply you get another eight seconds to start a follow-up. Once you start speaking, you can continue past the eight-second mark. Silence or **“Stop”** returns SUNDAY to waiting for the wake phrase. **Mute mic** pauses the microphone across restarts. **Enable mic** resumes it.

To enable automatic launch for your Windows account from a configured source folder, run `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1 -EnableSignIn` once. You can turn it off in SUNDAY Settings under **Behaviour → Start with Windows**. Windows uses the executable and project paths from this folder. Repeat the command after moving the project. The separate sales demo uses a temporary profile and never registers itself at sign-in.

The pet's mouth follows the loudness of Kokoro's audio at its expected speaker playback time. Silent audio blocks close the mouth. Kokoro uses the same English and Hindi voices at 1.10×.

## Supported command examples

- `Open Chrome`, `Open Notepad`, `Chrome kholo`
- `Create folder called Notes`, `write file note.txt with hello`, `edit file note.txt with updated`, `read file note.txt`
- `Create PPT on artificial intelligence` then `minimalist 5 slides` (or professional / creative)
- `Create Word document on artificial intelligence`, `create PDF on artificial intelligence`
- `Use the internet`, `open YouTube and search Python tutorials`, `play the first video`, `pause it`, `scroll down`, `open another tab`
- `Add customer Test Trader phone 0000000000` then type `confirm` (sample only)
- `Create invoice for Test Trader item Books quantity 3 price 99.99 tax 18` then type `confirm` (sample tax, not legal advice)
- `Create invoice for Test Trader`, `edit customer Test Trader phone 0000000001` then type `confirm`, `list customers`, `run month end sales`
- `Call customer Test Trader` retrieves record count; cannot dial. No real calls configured.
- `Status`, `work offline`, `Stop`

## Screen review

Type `read my screen` for visible text or `diagnose my screen` for text, likely problems and suggested checks. SUNDAY captures each active Windows display once and reviews the images in order using the local Ollama model `qwen2.5vl:3b`. Set `SUNDAY_VISION_MODEL` before launch to use a different locally available vision model. The screenshot stays in memory and is sent only to Ollama on this computer. Results appear in the panel, with a short Kokoro completion message when speech is enabled. The identified text and suggestions are not saved in SUNDAY's database. Use Stop to cancel the active review.

Screen recognition can miss small text, misread identifiers and overlook problems. Compare extracted codes and suggested steps with the original screen before acting. Protected, locked or otherwise inaccessible Windows surfaces may be blank or unavailable.

## Offline month-end close

For the hackathon, quit any running SUNDAY from its tray menu and launch a separate demo profile. The launcher prepares synthetic invoices, credit notes and bank transactions for the current month:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1 -SalesDemo
```

Wait for the mic-ready message. Say **“Hey SUNDAY”**, wait for **“Hi, I'm listening”**, then say **“Run month-end sales report.”** SUNDAY speaks the sales figures and displays the workbook path. Each demo run has its own data and output folder. The standard launch uses your regular SUNDAY profile.

Type `run month end sales 2026-02` to export that month, or omit the month to use the Windows calendar month. The workbook is generated locally and its path appears in the panel. To include the old SUNDAY business ledger, set this variable in the same PowerShell session before starting SUNDAY, using the actual location of the ledger you want:

```powershell
$env:SUNDAY_LEGACY_LEDGER = "$env:APPDATA\SUNDAY\business.db"
```

The legacy database is opened read-only. The workbook lists in-period invoices, issued credit notes, bank transactions, calls, approvals and audit events. Receivables include older sales with a balance at close. The opening-to-closing bridge uses recorded bank and credit-note links and flags exceptions for review. Current invoices are shown separately because the current store has no payment allocations, credit notes or tax-head breakdown. Dates use the stored ledger dates, including UTC timestamps for current invoices. Legacy payment links and log statuses reflect the snapshot available at export. Review the GSTR-3B working figures before filing. Export itself only writes the workbook.

Data/output defaults to Electron userData/backend-v1/output (path printed in chat on success). To use a separate test database set `$env:SUNDAY_DATA_DIR` to a fresh local directory before launch. New database is empty by design. No invented records. For tests use fake customer data only. For complete test instructions use `scripts/test-all.ps1` and `docs/TEST_REPORT.md`. Do not use Electron Builder's existing installer script as a finished backend installer; it only packages original frontend assets. Source launch is the supported candidate workflow.


## Integrated month-end workflow

Start the existing app with `scripts\start.ps1`. Use the Owner console button or say “Hey Sunday, start month end close”. The separate fictional business ledger imports seven invoice PDFs, reconciles the bank, runs local customer conversations, requests approval for the credit note and practice tax payment, and exports the close pack. Call replies, approvals, captcha and OTP can be entered in the console. “Next day”, “close status” and “retry close” control progress. Stop cancels the active workflow; retry resumes a blocked step. No real phone service or tax site is connected.

“Run month end sales report” still exports the regular ledger report. The workflow uses the previous calendar month and stores its data beneath the app data folder in `close-workspace`, with a separate `business.db`. The command/follow-up window is five seconds. The wake listener remains active while the app runs unless muted.

Current-fact questions use public web search and display the result source. Internet is required for this feature. Search snippets may be incomplete; the app reports when no result can be verified. The month-end workflow itself uses only the local practice portal and local files.


## Local Large-v3-Turbo

The existing laptop project now has Large-v3-Turbo installed. Restart SUNDAY and look for `Mic on. Large-v3-Turbo / cuda`. First loading/inference is slower than later commands. The five-second listening window remains unchanged.

For a fresh source extraction, run setup once with internet; `scripts/install-turbo.ps1` installs the model and NVIDIA libraries into the project. Model weights and the virtual environment are not inside the source ZIP. To force CPU mode, set `$env:SUNDAY_STT_DEVICE='cpu'` before launch; it is slower. Avoid loading a large vision model concurrently if GPU memory is exhausted. No API key is required for local speech.
