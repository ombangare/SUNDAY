"""Voice provider adapters. No cloud audio until the explicit online STT setting is enabled."""
import os, io, wave, re, threading, time, queue
import requests
from .router import stop_command

# Short English wake phrases may be transcribed in Devanagari by multilingual Whisper.
# Require a boundary after the name so names inside unrelated words cannot wake the pet.
WAKE_PHRASE = re.compile(
    r"(?:(?:hey|हे|हाय)[\s,!.?।-]+)?(?:sunday|sundae|संडे|सन्डे)"
    r"(?:[\s,!.?।:—-]+(.*))?", re.I
)


def voice_stop(text):
    match = WAKE_PHRASE.fullmatch(text.strip())
    return stop_command(text) or bool(match and stop_command(match[1] or ""))

def reliable_transcript(text):
    from collections import Counter
    words = text.lower().split()
    if '\ufffd' in text:
        return False
    if len(words) >= 8:
        triples = Counter(tuple(words[i:i+3]) for i in range(len(words)-2))
        if max(triples.values(), default=0) >= 3:
            return False
    return bool(text.strip())

class Speech:
    def __init__(self): self.local=None; self.kokoro={}; self.play_lock=threading.Lock(); self.playing=False; self.last_end=0; self._stream=None
    def load_recognizer(self):
        if self.local is None:
            from pathlib import Path
            import sys
            model_path = Path(__file__).resolve().parents[1] / 'models' / 'large-v3-turbo'
            model = os.getenv('SUNDAY_STT_MODEL') or (str(model_path) if (model_path/'model.bin').is_file() else 'base')
            self._dll_dirs = []
            if os.name == 'nt':
                for folder in (Path(sys.prefix)/'Lib/site-packages/nvidia').glob('*/bin'):
                    os.environ['PATH'] = str(folder) + os.pathsep + os.environ.get('PATH','')
                    self._dll_dirs.append(os.add_dll_directory(str(folder)))
            from faster_whisper import WhisperModel
            device = os.getenv('SUNDAY_STT_DEVICE','auto')
            if device == 'auto':
                device = 'cpu'
                try:
                    import ctypes, ctranslate2
                    if os.name == 'nt':
                        ctypes.WinDLL('cublas64_12.dll'); ctypes.WinDLL('cudnn64_9.dll')
                    if ctranslate2.get_cuda_device_count(): device = 'cuda'
                except (OSError, RuntimeError): pass
            self.local=WhisperModel(model,device=device,compute_type='int8_float16' if device=='cuda' else 'int8',local_files_only=True)
            self.recognizer_label = ('Large-v3-Turbo' if str(model)==str(model_path) else str(model)) + ' / ' + device
        return self.local
    def transcribe(self,pcm,online=False,language=None,wake=False):
        if online and os.getenv('SUNDAY_GROQ_ENABLED')=='1' and os.getenv('GROQ_API_KEY'):
            buf=io.BytesIO()
            with wave.open(buf,'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(pcm)
            try:
                r=requests.post('https://api.groq.com/openai/v1/audio/transcriptions',headers={'Authorization':'Bearer '+os.environ['GROQ_API_KEY']},files={'file':('command.wav',buf.getvalue(),'audio/wav')},data={'model':'whisper-large-v3-turbo','temperature':'0','response_format':'json'},timeout=(3,8)); r.raise_for_status(); return r.json()['text'].strip()
            except (requests.RequestException,ValueError,KeyError): pass # local fallback; no retry storm
        import numpy as np
        samples=np.frombuffer(pcm,dtype=np.int16).astype('float32')/32768
        if not samples.size:
            return ""
        if wake and float(np.sqrt(np.mean(samples * samples))) < 25 / 32768:
            return ""
        # Reject sustained non-speech before asking a generative recognizer to decode it.
        # Short clips retain the existing path; VAD startup alone is not speech evidence.
        if len(samples) >= 8000:
            import webrtcvad
            detector = webrtcvad.Vad(1)
            flags = [detector.is_speech(pcm[i:i+960],16000) for i in range(0,len(pcm)-959,960)]
            if sum(flags) <= 4:
                return ''
        # Hinglish has no separate Whisper language token. Compare only English
        # and Hindi decoding; never let a short wake clip choose another language.
        languages = (language,) if language in ('en', 'hi') else ('en', 'hi')
        windows = [samples]
        if wake and len(samples) > 64000:
            windows = [samples[start:start+64000] for start in range(0, len(samples), 56000)
                       if len(samples[start:]) >= 8000]
        candidates = []
        for window in windows:
            window = window.copy()
            peak = float(np.max(np.abs(window)))
            if peak:
                window *= min(16.0, .8/peak)
            for lang in languages:
                segments, _ = self.load_recognizer().transcribe(
                    window, beam_size=5, temperature=0,
                    condition_on_previous_text=False, vad_filter=False,
                    no_speech_threshold=None, language=lang)
                accepted = [s for s in segments if s.no_speech_prob < .65 and s.avg_logprob > -1.2 and getattr(s, "compression_ratio", 0) < 2.4]
                text = ' '.join(s.text.strip() for s in accepted).strip()
                if reliable_transcript(text):
                    if wake and (WAKE_PHRASE.fullmatch(text) or voice_stop(text)):
                        return text
                    score = sum(s.avg_logprob for s in accepted) / len(accepted)
                    candidates.append((score, text))
        return max(candidates, key=lambda candidate: candidate[0])[1] if candidates else ''
    def stop(self):
        with self.play_lock:
            if self._stream is not None:
                try: self._stream.abort()
                except Exception: pass
    def acknowledge(self, token, on_playback):
        """Play the bundled am_michael 1.10× wake phrase without a cold model load."""
        from pathlib import Path
        import numpy as np

        token.check()
        try:
            with wave.open(str(Path(__file__).parent / "assets" / "wake_ack.wav"), "rb") as ack:
                if (ack.getframerate(), ack.getnchannels(), ack.getsampwidth()) != (24000, 1, 2):
                    raise ValueError("Unsupported wake acknowledgement format")
                samples = np.frombuffer(ack.readframes(ack.getnframes()), dtype="<i2")
                if not len(samples):
                    raise ValueError("Empty wake acknowledgement")
        except (OSError, EOFError, ValueError, wave.Error):
            self.speak("Hi, I'm listening.", token, on_playback)
            return
        self.playing = True
        try:
            self._play_samples(samples.astype("float32") / 32768, token, on_playback)
        finally:
            self.last_end = time.monotonic()
            self.playing = False

    def speak(self,text,token,on_playback):
        from kokoro import KPipeline
        # Devanagari uses Hindi G2P; English uses American English G2P.
        lang='h' if re.search('[\u0900-\u097f]',text) else 'a'; voice='hm_psi' if lang=='h' else 'am_michael'
        if lang not in self.kokoro: self.kokoro[lang]=KPipeline(lang_code=lang,device='cpu',repo_id='hexgrad/Kokoro-82M')
        token.check()
        self.playing=True
        try:
            for _,_,audio in self.kokoro[lang](text[:240],voice=voice,speed=1.10):
                token.check()
                arr=audio.numpy() if hasattr(audio,'numpy') else audio
                self._play_samples(arr.reshape(-1), token, on_playback)
        finally:
            self.last_end=time.monotonic()
            self.playing=False

    def _play_samples(self, samples, token, on_playback):
        import sounddevice as sd

        if not len(samples):
            return
        frames = queue.SimpleQueue()
        finished = threading.Event()
        position = 0

        def output(out, count, timing, _status):
            nonlocal position
            out.fill(0)
            chunk = samples[position:position + count]
            out[:len(chunk), 0] = chunk
            position += len(chunk)
            rms = float((chunk @ chunk / len(chunk)) ** .5) if len(chunk) else 0
            play_at = time.time() + max(0, timing.outputBufferDacTime - timing.currentTime)
            frames.put((min(1, (max(0, rms - .012) * 8) ** .5), round(play_at * 1000)))
            if position >= len(samples):
                raise sd.CallbackStop

        # PortAudio gives each block's expected DAC time. Send mouth levels
        # outside its real-time callback, keeping IPC off the audio thread.
        with self.play_lock:
            token.check()
            self._stream = sd.OutputStream(samplerate=24000, channels=1, dtype='float32',
                                           blocksize=960, callback=output,
                                           finished_callback=finished.set)
            stream = self._stream
        try:
            with self.play_lock:
                token.check()
                stream.start()
            while not finished.is_set() or not frames.empty():
                token.check()
                try:
                    on_playback(*frames.get(timeout=.04))
                except queue.Empty:
                    continue
        finally:
            with self.play_lock:
                self._stream = None
                stream.close()
        on_playback(0, round(time.time() * 1000))

class Microphone:
    """Bounded VAD capture. Wake phrase is recognized locally, not by a trained keyword model.
    During playback only explicit Stop is accepted; real acoustic echo cancellation is not implemented."""
    def __init__(self,speech,callback,mode,on_error,on_listen,on_ready):
        self.speech=speech; self.callback=callback; self.mode=mode; self.on_error=on_error; self.on_listen=on_listen; self.on_ready=on_ready; self.closed=threading.Event(); self.arm_until=0; self.thread=None
        self.guard = threading.Lock()
        self.restart = False
    def arm(self): self.arm_until=time.monotonic()+5; self.on_listen()
    def start(self):
        with self.guard:
            if self.thread:
                self.restart = self.closed.is_set()
                return
            self._start()
    def _start(self):
        self.closed.clear(); self.thread=threading.Thread(target=self.run,daemon=True); self.thread.start()
    def stop(self):
        with self.guard:
            self.restart = False
            self.closed.set()
            self.arm_until = 0
    def run(self):
        try:
            import sounddevice as sd, webrtcvad
            self.speech.load_recognizer()
            if self.closed.is_set(): return
            vad=webrtcvad.Vad(1); clip=[]; silence=0; seen=False; prev=[]; started=0
            frames = queue.Queue(250)
            wake_frames = []
            wake_next = time.monotonic() + 1.5
            def callback(data,*_):
                if self.closed.is_set():
                    raise sd.CallbackStop
                captured=time.monotonic()
                playback=self.speech.playing
                try: frames.put_nowait((bytes(data),captured,playback))
                except queue.Full: pass
            with sd.RawInputStream(samplerate=16000,channels=1,dtype='int16',blocksize=480,callback=callback):
                if not self.closed.is_set(): self.on_ready()
                while not self.closed.is_set():
                    try: frame,captured,playback=frames.get(timeout=.1)
                    except queue.Empty:
                        if self.arm_until and time.monotonic()>self.arm_until and not clip:
                            self.arm_until=0; self.callback('',False)
                        continue
                    if self.arm_until and captured>self.arm_until and not clip: self.arm_until=0; self.callback('',False)
                    if not self.arm_until and not clip and not playback:
                        wake_frames = (wake_frames + [frame])[-80:]
                        if captured >= wake_next and len(wake_frames) >= 40:
                            wake_next = captured + 1.5
                            # This second path catches brief or quiet wake words
                            # that WebRTC did not classify as speech.
                            if not vad.is_speech(frame, 16000):
                                import numpy as np
                                window = np.frombuffer(b''.join(wake_frames), dtype=np.int16)
                                if float(np.sqrt(np.mean(window.astype('float32') ** 2))) >= 25:
                                    heard = self.speech.transcribe(window.tobytes(),wake=True)
                                    if WAKE_PHRASE.fullmatch(heard):
                                        wake_frames = []
                                        self.callback(heard, False)
                                        continue
                    speech=vad.is_speech(frame,16000)
                    if not clip:
                        prev=(prev+[frame])[-5:]
                        if not speech: continue
                        clip=prev[:]; started=captured; silence=0; seen=playback; continue
                    clip.append(frame); seen=seen or playback; silence=0 if speech else silence+1
                    if silence<15 and len(clip)<167: continue
                    pcm=b''.join(clip); clip=[]; prev=[]; wake_frames=[]
                    if len(pcm)<6400: continue
                    deadline=self.arm_until
                    armed=bool(deadline and started<=deadline)
                    # Always recognize wake/interrupt locally; cloud is used for explicitly armed commands only.
                    text=self.speech.transcribe(pcm,online=armed and not seen and self.mode(),wake=not armed); 
                    if self.closed.is_set(): break
                    if text and (not seen or voice_stop(text)):
                        if armed and self.arm_until != deadline and not voice_stop(text):
                            continue
                        if armed and not seen and self.arm_until == deadline:
                            self.arm_until=0
                        self.callback(text,armed and not seen)
        except Exception as exc:
            if not self.closed.is_set():
                self.on_error(f'Microphone/STT unavailable: {str(exc)[:160] or type(exc).__name__}')
        finally:
            with self.guard:
                self.thread = None
                if self.restart:
                    self.restart = False
                    self._start()
