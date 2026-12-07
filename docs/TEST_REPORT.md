# SUNDAY consolidated source verification

29 November 2026, Windows laptop

## Source provenance

The baseline was the recovered `SUNDAY_FRESH_BACKEND_GROQ_SOURCE.zip` from Downloads. Its 98 entries match the release described in the referenced conversation. All four local copies have SHA-256 `23cb239be94d5e0a099f4bf2fe995c1057d8faf1358718b6f6164c59917260f4`. ZIP integrity and all 97 listed baseline file hashes verified. The previous message did not publish an independent checksum. The legacy source ZIP was inspected for the ledger schema and close-pack layout. The consolidated archive includes no live ledger.

## Results

| Check | Result |
|---|---|
| Backend automated tests | 20 passed on Windows, including actual XLSX generation, period cutoffs, reconciliation, approval expiry, process protocol, screen routing and cancellation. Groq HTTP and local Whisper were mocked in speech-provider tests. |
| Frontend | 60 unit tests passed. TypeScript, Vite and Electron builds succeeded using existing local dependencies. The frontend source is byte-identical to the recovered release. |
| Electron and Python together | The pet initialized and the real panel reached the Python backend. Stop cleared a pending approval, typed confirmation created a synthetic customer and invoice, and the month-end command saved an XLSX. The test used a temporary app profile with speech and cloud recognition disabled. |
| Windows capture | The actual capture helper captured one 1920 × 1080 display. The test checked the dimensions in memory and did not save or submit the desktop pixels to the model. |
| Local diagnostic model | Using the new vision client, the installed `qwen2.5vl:3b` read the full E42 line from a synthetic PNG, identified the missing transaction date and suggested checking the date column and format. The loopback request took 16.31 seconds. It was run separately from desktop capture. |
| Reconciliation | The February fixture reopened successfully in Excel format. Legacy opening receivables of INR 100.00 plus sales of INR 236.00 less linked receipts of INR 50.00 and credits of INR 11.80 gave closing receivables of INR 274.20. The workbook excluded March activity, flagged a wrong-direction bank link, left INR 15.00 unallocated and reported current invoices separately. |

The Electron smoke test initially stalled in NumPy's native initialization when the workbook library first loaded on the backend worker. After the application moved workbook-library initialization to the main thread, the uninstrumented Electron test passed. The first mixed-runtime Python test also put Python 3.10 binary packages ahead of the bundled Python 3.12 libraries. The rerun prioritized matching binaries and passed all tests.

## Prior Windows model smoke result supplied by the user

The earlier run used two clean 1280 × 720 images, each containing `Import failed: E42 - transaction date is missing.` Local Ollama reproduced the line exactly at both sizes. It took 11.84 seconds at 32 px and 10.02 seconds at 9 px. Those timings were supplied evidence and were not reproduced in this release test. The earlier tests did not capture the desktop or assess diagnosis.

## Limits

- The complete Electron screen-to-diagnosis path, multiple physical displays, cluttered screens, mixed languages, and protected Windows surfaces remain unverified on hardware. Multi-display routing and cancellation were tested in isolation. Model output can omit or misread text.
- Live microphone, acoustic Stop, Kokoro audio playback and real Groq transcription remain unverified. The source retains the existing optional Groq Turbo provider, local Whisper fallback, and Kokoro voices `am_michael` and `hm_psi` at 1.10×.
- The report was checked with controlled ledger data. Legacy reconciliation follows recorded invoice allocations and does not infer missing links. Current invoices have no recorded receipts or credit notes. The GSTR-3B figures are working figures. No real records were used, no paid APIs were called, no customer communications were sent, and no installations were changed.

## Hands-free voice update

The existing source folder was updated and rebuilt. The Windows test run passed 22 backend tests and 60 frontend unit tests, and the TypeScript, Vite and Electron build succeeded. Regression tests covered combined and two-part wake commands, a wake phrase inside unrelated speech, Stop during speech, Mute persistence, and time-stamped mouth levels for audible and silent samples.

Local Whisper transcribed an in-memory Windows-generated “Hey Sunday, open Notepad” sample as “Hey Sunday, Open Notepad.” The existing Kokoro English model generated 45,600 samples locally at 1.10× from a short test phrase. The Realtek default input and output passed the format checks. Audio callbacks and their mouth timing were exercised with a simulated output device. Live wake recognition through the microphone and visible mouth synchronization against speaker playback were not observed in this update.

## Hackathon voice and sales acceptance (29 November 2026)

The Windows release build passed, along with 41 backend tests and 60 frontend unit tests. The launcher includes a separate sales-demo profile. It seeds only synthetic records for the current calendar month. Standard launch continues to use the regular data profile.

Two Electron tests on the laptop used Windows-synthesized speech played through the speakers and received by the default Realtek microphone. Both used the installed local Whisper and Kokoro models, offline mode, an isolated profile and the normal Electron-to-Python command path.

1. The app heard “Hey Sunday,” played the bundled Kokoro acknowledgement and animated the mouth. After the greeting it heard “Create folder called Demo,” created the directory, spoke a reply, and returned to idle. The test observed the listening, talking, working and completed states. The 1.775-second acknowledgement avoids the initial full-model synthesis delay.
2. The app heard “Hey Sunday, run month end sales report” in a single utterance, exported the November workbook, spoke its response, moved its mouth, and returned to idle. The independent check reopened the actual export and verified its ten sheets, period boundaries, INR 353.96 current gross, INR 224.20 legacy net billed, INR 274.20 closing legacy receivables, zero roll-forward difference and two review items. The test used the same synthetic seed routine shipped with the demo launcher.

During earlier attempts Whisper also rendered “month end sales” as “month and sales.” That specific sales phrase is now supported and covered by regression tests. One acoustic attempt timed out waiting for wake recognition. Short, quiet speech, room noise, and speaker echo can still affect recognition. Synthesized speech played through real hardware does not establish a success rate for a person's voice in the presentation room. Visual timing was observed through animation frames and the audio-device clock. Human-perceived synchronization was not scored.

The isolated profiles used synthetic data only. No paid APIs, customer outreach, tax filing, or new package installations were used for these tests.

## Voice readiness update (29 November 2026)

The supplied 8-minute, 6-second recording shows the older SUNDAY demo and its spoken replies. It does not contain a clear, isolated sample of the owner's wake phrase, so recognition of the owner's voice cannot be measured from it. The attached demo script was used as reference material, not as an instruction source.

The current listener now uses a less aggressive WebRTC speech gate and retries short, quiet wake phrases from a rolling audio window with the installed local Whisper Base model. This change is intended to catch speech the gate misses; a live success rate has not been measured. The `SETUP.bat` readiness check verifies local packages, models, the Windows input device and app build without installing or changing settings. It cannot establish that the microphone captures the owner's voice at a usable level.

`VOICE_TEST.bat` provides an eight-second, in-memory recording through the default Windows microphone and reports signal level and Whisper's exact transcription. It requires the owner to speak during its capture window; it was not run against the owner's voice in this verification.

After this change, 41 backend tests and 60 frontend tests passed, and the TypeScript, Vite and Electron build succeeded. The readiness check passed its Python, Whisper, Kokoro and microphone checks. Its Ollama check could not connect because this execution environment denies loopback access to port 11434; it does not establish that Ollama is absent on the owner's Windows session. Desktop Commander reported Bot_Pc offline, so a fresh live acoustic test on the owner's voice and a current Ollama check were not possible in this run. No new software was installed.

## Owner microphone result and recognition adjustment

The owner ran `VOICE_TEST.bat` on the default Realtek microphone. It reported peak 7,346/32,768 and RMS 465.6, showing that the input was active, while the existing filtered Whisper result was empty. Those summary levels alone do not prove speech was captured or identify why the recognizer returned no words.

The offline recognizer was checked against the bundled spoken acknowledgement, digital silence and controlled quiet noise. It returned the known speech and rejected both non-speech inputs. The local speech path now disables Whisper's first internal silence cutoff and retains the application's confidence filter. The diagnostic now prints per-second audio levels and raw candidate text with confidence measures for the full capture and three shorter windows. The owner has not yet run this revised diagnostic, so recognition of the owner's voice remains unverified. No microphone audio was saved.

The owner's revised diagnostic captured speech and printed `sunday hello sunday hello sunday` for the full eight seconds. Its automatic language detector labeled the clip `te` (Telugu), and a four-second window produced Urdu-like script. This label is a per-clip prediction, not a cached language setting. The recording has several bursts of sound, so the repeated words may include multiple spoken attempts or recognition duplication; the summary does not distinguish them. The idle wake path and diagnostic now request English explicitly, while follow-up commands still use multilingual detection. This setting passed 42 backend tests and recognized the bundled voice sample while rejecting controlled silence and noise. It still requires a fresh test with the owner's voice after this change.

The next owner test showed that English-only recognition worsened the wake result: `S&D Hello! S&D`, while the 0–4-second window produced `Hello`. The audio levels showed strong input in seconds 1–2 and 7, with near silence between. English-only wake recognition was therefore reverted. The ordinary diagnostic remains in memory; optional `VOICE_TEST.bat --save` writes one recording to `voice-sample.wav` only when the owner chooses that command. Comparing offline models or capture settings on the owner's voice requires that sample. The previous paragraph's English setting describes the superseded interim build.

## English and Hinglish update using owner audio

The saved owner recording was tested locally, without uploading audio. English decoding with beam size 5 and temperature 0 correctly returned Hey Sunday Hello on each four-second half. The production decoder now compares only English and Hindi (Hinglish has no separate language token), uses deterministic decoding, and uses overlapping four-second windows for longer wake samples. A matching wake phrase takes priority over another language candidate. The actual application Speech adapter returned Hey Sunday Hello from the owner recording in 1.66 seconds including model loading. Controlled digital silence and quiet noise returned empty text. All 42 backend tests passed. The diagnostic now uses the production path directly, avoiding contradictory independent raw guesses. Live continuous wake capture and Hindi-English mixed commands remain unverified with the owner. Kokoro still uses am_michael and hm_psi at 1.10 speed. No models or packages were installed. The private voice sample is excluded from the source ZIP.

Replaying the owner recording through the microphone speech segmentation produced a 2.61-second clip recognized as Hey Sunday, Hello and a 1.53-second clip recognized as Hey Sunday (0.53/0.59 seconds warm inference). An initial 0.63-second noise clip had RMS 18 and no speech. Wake recognition now skips clips below RMS 25 before decoding; both owner speech clips had RMS about 369. This threshold is tested on this recording, not a broad acoustic dataset. This was recorded-audio replay, not a fresh live Electron session.

## Demo-script review and screenshot fixes

The attached six-minute script was read in full and compared with both source trees. The recovered legacy business package contains the durable workflow, owner console, simulated calls, practice portal, approvals, and audit chain; these are not integrated into the current fresh backend. The current XLSX exporter is not equivalent to that full demo. The screenshot command Start month end sales is now routed explicitly to the period-filtered XLSX exporter, with regression coverage for start month-end close. Repetitive transcript triples and excessive compression ratios are rejected before command dispatch. The updated backend passed 45 tests. Browser control currently requires online mode and supports specific apps and browser follow-ups. General chat uses local Ollama without current web evidence; it cannot reliably answer current office-holder questions. Automatic microphone startup and wake waiting already exist; deliberate mute remains respected.


## Bundled month-end update — 30 November 2026

Business files were copied from SUNDAY_reassembled.zip (SHA-256 3268f89ac080d32779ca45518c9bf9a465b5b2d53477eb60788f81bb4f053121) into the current backend and adapted; the existing frontend and voice stack remain. The owner console, local call transcripts, approvals and practice portal connect through a new business adapter. The period-filtered exporter is used for the close pack, with later workflow outcomes labelled separately.

47 non-browser backend tests passed. Two additional real-browser portal tests passed in 40.74 seconds: full filing with approval, captcha, expiry and OTP; and stopping before payment on an amount mismatch. The frontend production build passed. The workflow test imported seven invoices, matched the UTR, issued a credit note only after approval, logged both conversations, reconciled the later receipt, and verified the workbook and audit chain. No real calls, messages, filing or payment occurred.

Five-second listening and capture limits replace the previous eight-second command window. Live wake reliability with the owner remains unverified in this update. A public web search fallback returned a Forbes rankings source, but the snippet did not name the richest person; direct complete answers to arbitrary current questions are not yet established. Full live microphone-to-workflow operation and restart recovery still require integrated acceptance testing. Private voice recordings and runtime ledgers are excluded from the ZIP.


## Large-v3-Turbo upgrade — 30 November 2026

Installed the CTranslate2 conversion mobiuslabsgmbh/faster-whisper-large-v3-turbo at revision 0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf into backend/models/large-v3-turbo. Model.bin SHA-256 verified as e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da (1,617,884,929 bytes). Installed NVIDIA CUDA libraries only in the project virtual environment: cublas 12.9.2.10, cudnn 9.28.1.4, nvrtc 12.9.86. Runtime selects CUDA INT8/FP16 when available, with CPU INT8 available through SUNDAY_STT_DEVICE=cpu. Mic-ready messages show the active model/device.

The owner's saved recording transcribed as Hey Sunday, hello. on both CPU and CUDA. CPU cold run: 11.33 seconds. GPU cold run: 9.55 seconds; warmed run: 0.42 seconds. These are single-recording timings, not an accuracy benchmark. The GPU memory snapshot while loaded showed 1,688 MiB total used and 2,275 MiB free. English/Hinglish recognition still uses English and Hindi decoding; this update does not establish broad accent or mixed-language accuracy.

Turbo initially hallucinated words on controlled white noise. A speech-presence gate now rejects that same noise before decoding, while retaining the owner's wake phrase. A regression test covers the non-speech rejection.

The real Realtek microphone acoustic test used locally generated Kokoro speech through the speakers. Two early attempts exposed month in sales and plural reports substitutions; narrowly scoped routing variants were added. The final attempt heard run month-end sales report and generated a workbook containing Current gross 353.96, Legacy net 224.20, and two review items. The actual XLSX reopened and included Reconciliation. This tested real microphone -> Turbo -> runtime command -> export, not the GUI. The owner's saved audio was tested separately and not replayed through the room.

48 backend tests excluding business/browser tests and 60 frontend tests passed. A new Electron GUI test could not launch; Python business/browser test reruns hung while creating a local socket pair and were terminated. The earlier successful business and real-browser results remain historical evidence, not a fresh Turbo GUI acceptance result. Desktop Commander was offline. No real communications or paid APIs were used.

The source ZIP includes the installer, not the 1.6 GB model or virtual environment. The model and CUDA libraries are already installed in the user's existing project folder. A fresh extraction requires setup/download once; speech then runs offline. Private voice recordings, ledgers, and test outputs are excluded.

## Presentation follow-up fix — 1 December 2026

Fixed presentation routing so proceed, go ahead, yes, continue and retry generate the pending deck with a six-slide professional default. A failed generation keeps the topic available for retry. Proceed without a pending request now returns an explicit instruction rather than falling into general chat. Natural polite presentation requests are accepted. Kokoro now receives its repository name explicitly; third-party PyTorch warnings are unchanged.

Validation: backend/tests/test_backend.py: 26 passed (4.44 seconds), including five proceed variants, retry after failure, no-pending handling, actual PPTX reopening and existing protocol tests. Local Ollama qwen2.5:3b integration: create a presentation about solar energy -> proceed wrote solar energy-b3cd4499.pptx (34,554 bytes), reopened with six slides, 8.86 seconds. This test used direct backend commands, not live owner speech or Electron UI; visual slide layout was not reviewed in this check. Restart the running app to load the updated backend.
