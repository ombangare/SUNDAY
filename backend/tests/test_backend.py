import os,sys,subprocess,json,queue,threading,time,datetime
from pathlib import Path
import pytest
from sunday_agent.storage import Store,totals
from sunday_agent.documents import Documents
from sunday_agent.router import Router,stop_command

class Token:
    def check(self): pass
class Brain:
    def draft(self,topic,count,kind): return [{'title':f'Section {i}','points':['First point','Second point']} for i in range(count)]
    def chat(self,*a): return 'Hello.'
class Browser:
    def __init__(self): self.calls=[]
    def search(self,q,source): self.calls.append((q,source)); return 'Verified test page.'
    def close(self): self.calls.append('close')
    def open_app(self,a): self.calls.append(a); return 'Requested app.'
@pytest.fixture
def rt(tmp_path): return Router(Store(tmp_path/'db.sqlite3'),Documents(tmp_path/'out'),Browser(),Brain())
def run(rt,s): return rt.run(s,Token())
def test_startup_safe(rt):
    assert not rt.online and rt.browser.calls==[] and rt.store.customers()==[]
def test_customer_invoice_sales(rt):
    from openpyxl import load_workbook
    assert 'confirm' in run(rt,'add customer Test Trader phone 0000000000'); assert not rt.store.customers(); run(rt,'confirm')
    run(rt,'create invoice for Test Trader item Books quantity 3 price 99.99 tax 18'); assert not rt.store.invoices(); reply=run(rt,'confirm')
    row=rt.store.invoices()[0]; assert totals(row)==(29997,5399,35396)
    w=load_workbook(reply.split(': ',1)[1]); assert w.active['I2'].value==353.96; w.close()
    assert 'saved' in run(rt,'run month end sales')
    run(rt,'edit customer Test Trader phone 0000000001'); run(rt,'confirm'); assert rt.store.customer('Test Trader')['phone']=='0000000001'
def test_no_fake_invoice(rt):
    with pytest.raises(ValueError): run(rt,'create invoice for Unknown')
    assert 'No recorded' in run(rt,'run month end sales')
def test_template_and_word(rt):
    from pptx import Presentation
    from docx import Document
    assert 'proceed' in run(rt,'create ppt on AI'); p=run(rt,'minimalist 5 slides').split(': ',1)[1]; assert len(Presentation(p).slides)==5
    p=run(rt,'create word document on AI').split(': ',1)[1]; assert Document(p).paragraphs[0].text=='AI'
def test_offline_and_browser(rt):
    with pytest.raises(ValueError): run(rt,'open chrome and search for Python')
    assert not rt.browser.calls; run(rt,'use the internet'); run(rt,'open youtube and search Python'); assert rt.browser.calls==[('Python','youtube')]; run(rt,'search for Java'); assert rt.browser.calls[-1]==('Java','youtube'); run(rt,'work offline'); assert rt.browser.calls[-1]=='close'
def test_files(rt):
    run(rt,'create folder called Test'); assert (rt.docs.root/'Test').is_dir()
    with pytest.raises(ValueError): run(rt,'create folder ../escape')
    run(rt,'write file note.txt with original'); reply=run(rt,'edit file note.txt with revised'); assert Path(reply.split(': ',1)[1]).read_text()=='revised'; assert (rt.docs.root/'note.txt').read_text()=='original'
def test_recovery(tmp_path):
    s=Store(tmp_path/'db'); i=s.start('test'); s=Store(tmp_path/'db');
    with s.db() as c: assert c.execute('select status from tasks where id=?',(i,)).fetchone()[0]=='interrupted'
@pytest.mark.parametrize('s',['Stop!','ruk jao','रुक जाओ','cancel','bas'])
def test_stop(s): assert stop_command(s)
def test_real_protocol(tmp_path):
    env={**os.environ,'SUNDAY_DATA_DIR':str(tmp_path),'SUNDAY_VOICE':'0','SUNDAY_AUTO_MIC':'0'}
    proc=subprocess.Popen([sys.executable,'-u','-m','sunday_agent'],cwd=Path(__file__).resolve().parents[1],env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
    q=queue.Queue(); threading.Thread(target=lambda:[q.put(json.loads(line)) for line in proc.stdout],daemon=True).start()
    def send(m): proc.stdin.write(json.dumps(m)+'\n'); proc.stdin.flush()
    def until(predicate):
        end=time.monotonic()+10
        while time.monotonic()<end:
            v=q.get(timeout=max(.1,end-time.monotonic()))
            if predicate(v): return v
        raise AssertionError('event not found')
    try:
        until(lambda v:v['type']=='ready'); send({'type':'command','text':'create folder called ProtocolTest'}); msg=until(lambda v:v['type']=='message' and v.get('role')=='sunday'); assert 'Folder ready' in msg['text']; assert (tmp_path/'output'/'ProtocolTest').is_dir(); send({'type':'stop'}); until(lambda v:v['type']=='clear'); send({'type':'shutdown'}); assert proc.wait(timeout=6)==0
    finally:
        if proc.poll() is None: proc.kill(); proc.wait()

def test_approval_expires(rt):
    run(rt,'add customer Test Trader phone 0000000000'); rt.pending_until=0
    with pytest.raises(ValueError): run(rt,'confirm')
    assert not rt.store.customers()

def test_groq_provider_and_offline_fallback(monkeypatch):
    from sunday_agent.voice import Speech
    import sunday_agent.voice as voice
    class Response:
        def raise_for_status(self): pass
        def json(self): return {'text':'Chrome kholo'}
    class Local:
        def transcribe(self,*a,**k):
            from types import SimpleNamespace
            return [SimpleNamespace(text='local',no_speech_prob=.1,avg_logprob=-.2)],None
    calls=[]
    def post(url,**kwargs):
        calls.append((url,kwargs)); return Response()
    monkeypatch.setattr(voice.requests,'post',post); monkeypatch.setenv('GROQ_API_KEY','test-only-fake'); monkeypatch.setenv('SUNDAY_GROQ_ENABLED','1')
    s=Speech(); s.local=Local(); assert s.transcribe(b'\x00\x00'*1600,online=False)=='local'; assert not calls
    assert s.transcribe(b'\x00\x00'*1600,online=True)=='Chrome kholo'; assert calls[0][1]['data']['model']=='whisper-large-v3-turbo'; assert calls[0][1]['files']['file'][1][:4]==b'RIFF'
    def limited(*a,**k): raise voice.requests.HTTPError('429')
    monkeypatch.setattr(voice.requests,'post',limited); assert s.transcribe(b'\x00\x00'*1600,online=True)=='local'

def test_reasoning_rejected(monkeypatch):
    from sunday_agent.intelligence import Intelligence
    import sunday_agent.intelligence as intelligence
    class Response:
        def raise_for_status(self): pass
        def json(self): return {'message':{'content':'Hmm, the user asked me to reply with just the word'}}
    monkeypatch.setattr(intelligence.requests,'post',lambda *a,**k:Response())
    with pytest.raises(ValueError): Intelligence().request([])

def test_pdf(rt):
    from pypdf import PdfReader
    result=run(rt,'create pdf on AI'); assert len(PdfReader(result.split(': ',1)[1]).pages)>0


def test_hands_free_wake_and_mute_persistence(tmp_path):
    script = """
from pathlib import Path
import sys, threading, time
from sunday_agent.__main__ import Runtime

root = Path(sys.argv[1])
runtime = Runtime(root)
heard = []
runtime.submit = lambda text, voice=False: heard.append((text, voice))
runtime.heard('Someone said hey Sunday open Notepad', False)
assert heard == []
runtime.heard('Hey Sunday, open Notepad.', False)
assert heard == [('open Notepad', True)]
greeted = threading.Event()
runtime.speech.acknowledge = lambda token, callback: greeted.set()
runtime.voice_enabled = True
before_wake = time.monotonic()
runtime.heard('Hey Sunday.', False)
assert greeted.wait(2)
deadline = time.monotonic() + 2
while not runtime.mic.arm_until and time.monotonic() < deadline:
    time.sleep(.01)
assert before_wake + 5 <= runtime.mic.arm_until <= time.monotonic() + 5
assert runtime.conversation
runtime.heard('Open Calculator', True)
assert heard[-1] == ('Open Calculator', True)
runtime.speech.playing = True
runtime.heard('Hey Sunday, Stop!', False)
assert runtime.mic.arm_until == 0
assert not runtime.conversation
runtime.speech.playing = False
runtime.heard('Open Chrome', True)
assert heard[-1] == ('Open Calculator', True)
runtime.receive({'type': 'mute'})
assert runtime.store.mic_muted()
runtime.receive({'type': 'shutdown'})
runtime.worker.join(2)
assert Runtime(root).store.mic_muted()
"""
    subprocess.run([sys.executable, "-c", script, str(tmp_path)],
                   cwd=Path(__file__).resolve().parents[1], check=True, timeout=10,
                   capture_output=True, text=True)


def test_kokoro_mouth_events_follow_audio_blocks(monkeypatch):
    import numpy as np
    from types import SimpleNamespace
    from sunday_agent.voice import Speech

    class CallbackStop(Exception):
        pass

    class Output:
        def __init__(self, *, callback, finished_callback, **kwargs):
            self.callback = callback
            self.finished = finished_callback

        def start(self):
            timing = SimpleNamespace(currentTime=1, outputBufferDacTime=1.04)
            self.callback(np.empty((960, 1)), 960, timing, None)
            with pytest.raises(CallbackStop):
                self.callback(np.empty((960, 1)), 960, timing, None)
            self.finished()

        def close(self):
            pass

    monkeypatch.setitem(sys.modules, "sounddevice", SimpleNamespace(OutputStream=Output, CallbackStop=CallbackStop))
    audio = np.concatenate((np.full(960, .12), np.zeros(960)))
    monkeypatch.setitem(sys.modules, "kokoro", SimpleNamespace(KPipeline=lambda **kwargs: lambda *args, **kwargs: [(None, None, audio)]))
    changes = []
    started = time.time() * 1000
    Speech().speak("Hello.", Token(), lambda level, play_at: changes.append((level, play_at)))
    assert [level for level, _ in changes] == [pytest.approx(.93, abs=.01), 0, 0]
    assert changes[0][1] >= started + 35


@pytest.mark.parametrize('reply',['proceed','go ahead','yes','please proceed','continue'])
def test_presentation_proceed_writes_file(rt,reply):
    from pptx import Presentation
    run(rt,'Please can you create a presentation about solar energy')
    result=run(rt,reply)
    deck=Presentation(result.split(': ',1)[1])
    assert len(deck.slides)==6
    assert deck.slides[0].shapes[0].text=='solar energy'
    assert rt.pending is None

def test_presentation_retry_retains_request(rt):
    run(rt,'make a presentation on solar energy')
    original=rt.brain.draft
    def fail(*args): raise ValueError('Invalid generated section.')
    rt.brain.draft=fail
    with pytest.raises(ValueError): run(rt,'proceed')
    assert rt.pending==('ppt','solar energy')
    rt.brain.draft=original
    assert 'Presentation saved:' in run(rt,'retry')

def test_proceed_without_request_is_explicit(rt):
    with pytest.raises(ValueError,match='No presentation is waiting'):
        run(rt,'proceed')
