"""One-shot local microphone and Whisper diagnostic; no audio is saved."""
from pathlib import Path
import argparse
import sys
import wave

import numpy as np
import sounddevice as sd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from sunday_agent.voice import Speech, WAKE_PHRASE


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--save", action="store_true", help="Save this one recording for manual diagnosis")
    args = parser.parse_args()
    speech = Speech()
    try:
        speech.load_recognizer()
        device = sd.query_devices(kind="input")
        sd.check_input_settings(samplerate=16000, channels=1, dtype="int16")
        print(f"Microphone: {device['name']}")
        print('Speak naturally now: "Hey SUNDAY, hello." Recording for 8 seconds...')
        audio = sd.rec(8 * 16000, samplerate=16000, channels=1, dtype="int16")
        sd.wait()
        samples = audio.reshape(-1).astype(np.float32)
        peak = int(np.max(np.abs(samples)))
        rms = float(np.sqrt(np.mean(samples * samples)))
        heard = speech.transcribe(audio.tobytes(), wake=True)
        levels = [round(float(np.sqrt(np.mean(chunk * chunk)))) for chunk in samples.reshape(8, 16000)]
        # Show what Whisper proposed before the app's confidence filter. Also
        # inspect shorter windows, as an eight-second take may include silence.
    except Exception as exc:
        print(f"Microphone or recognition error: {exc}", file=sys.stderr)
        return 1
    print(f"Signal: peak {peak}/32768, RMS {rms:.1f}")
    print(f"Signal by second (RMS): {levels}")
    print(f"Wake mode heard: {heard or '[nothing]'}")
    if args.save:
        target = Path(__file__).resolve().parents[1] / "voice-sample.wav"
        with wave.open(str(target), "wb") as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(16000)
            output.writeframes(audio.tobytes())
        print(f"Saved this recording to: {target}")
    if peak < 150:
        print("Very little sound reached the selected microphone. Check Windows input, mute and microphone position.")
        return 2
    if not heard:
        print("Sound reached the microphone, but speech was not recognized. Try speaking closer and reducing background noise.")
        return 3
    if WAKE_PHRASE.fullmatch(heard):
        print("Wake phrase recognized by the same local model SUNDAY uses while idle.")
        return 0
    print('Speech was recognized, but the wake phrase was not. Say "Hey SUNDAY" clearly at the start.')
    return 4


if __name__ == "__main__":
    raise SystemExit(main())
