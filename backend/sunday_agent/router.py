import re, datetime, time
from .month_end import close_report
from .screen_review import review_screen

STOP={'stop','cancel','that\'s all','enough','ruk jao','bas','band karo','रुक जाओ','बस','बंद करो','stop speaking','never mind','leave it','abhi mat karo','ho gaya','हो गया','बस बंद करो'}

def clean(text): return text.strip().strip(' .!?').lower()

def stop_command(text): return clean(text) in STOP

SCREEN_READ = {"read screen", "read my screen", "read my entire screen"}
SCREEN_DIAGNOSE = {"diagnose screen", "diagnose my screen", "what is wrong on my screen"}

MONTH_END = re.compile(
    r"(?:please\s+)?(?:(?:start|begin|run|generate|prepare|create|make|export|show)\s+)?"
    r"(?:(?:my|the|a)\s+)?month[\s‐‑–—-]+(?:end|(?:and|in)(?=\s+(?:sales|sells)\b))\b"
    r"(?:\s+(?:sales|sells|close))?(?:\s+reports?)?(?:\s+(.*))?",
    re.IGNORECASE,
)
MONTH_NAMES = ("january", "february", "march", "april", "may", "june", "july",
               "august", "september", "october", "november", "december")


def report_month(spoken, today):
    words = (spoken or "").lower().replace(",", " ").split()
    if words and words[-1] == "please":
        words.pop()
    if not words:
        return today.strftime("%Y-%m")
    if words[0] == "for":
        words = words[1:]
    if words == ["this", "month"]:
        return today.strftime("%Y-%m")
    if words == ["last", "month"]:
        return (today.replace(day=1) - datetime.timedelta(days=1)).strftime("%Y-%m")
    if len(words) == 1 and re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])", words[0]):
        return words[0]
    if len(words) == 2 and words[0] in MONTH_NAMES and re.fullmatch(r"\d{4}", words[1]):
        return f"{words[1]}-{MONTH_NAMES.index(words[0]) + 1:02d}"
    raise ValueError("Which sales month? Say 'run month end sales for February 2026', 'this month', or 'last month'.")


def screen_command(text):
    return clean(text) in SCREEN_READ | SCREEN_DIAGNOSE

class Router:
    def __init__(self,store,docs,browser,brain):
        self.store=store; self.docs=docs; self.browser=browser; self.brain=brain; self.online=False; self.pending=None; self.pending_until=0; self.source='google'; self.browser_active=False
    def reset(self): self.pending=None; self.pending_until=0
    def ask(self,kind,data): self.pending=(kind,data); self.pending_until=time.monotonic()+120
    def require_online(self):
        if not self.online: raise ValueError('Offline mode is active. Say use the internet first.')
    def run(self,text,token):
        text=re.sub(r'^(?:(?:please|can you|could you|will you)\s+)+','',text.strip(),flags=re.I)
        raw=text.strip().strip(' .!?'); t=raw.lower(); m=lambda p:re.fullmatch(p,raw,re.I)
        if not raw: raise ValueError('Please repeat your command.')
        if t in ('work offline','offline mode','turn internet mode off'):
            self.online=False; self.browser_active=False; self.pending=None; self.browser.close(); return 'Offline mode.'
        if t in ('use the internet','online mode','go online'):
            self.online=True; return 'Online mode enabled.'
        if t in ('status','what can you do','help'):
            return ('Online' if self.online else 'Offline')+' mode. I can open apps, create files, prepare presentations and invoices, and manage sales records.'
        if self.pending and time.monotonic()>self.pending_until: self.reset()
        if self.pending:
            kind,data=self.pending
            if kind=='ppt':
                a=m(r'(minimalist|professional|creative)(?:[,. ]+(?:make it )?(\d+) slides?)?')
                proceed=t in ('proceed','go ahead','yes','yes proceed','yes go ahead','do it','continue','retry','haan','haan karo')
                if a or proceed:
                    count=int(a[2] or 6) if a else 6
                    if not 3<=count<=12: raise ValueError('Choose 3 to 12 slides.')
                    style=a[1].lower() if a else 'professional'
                    sections=self.brain.draft(data,count-1,'presentation')
                    token.check()
                    p=self.docs.ppt(data,sections,style)
                    self.pending=None
                    return f'Presentation saved: {p}'
                if not re.match(r'(create|make|open|run|start|search|write|read|show)\b',t):
                    return 'Your presentation topic is '+data+'. Say proceed to create six professional slides, or choose minimalist, professional, or creative.'
                self.pending=None
            elif kind in ('edit','add','invoice'):
                if t=='confirm':
                    self.pending=None; token.check()
                    if kind=='edit': self.store.edit_customer(*data); return 'Customer phone updated.'
                    if kind=='add': self.store.add_customer(*data); return 'Customer added.'
                    id=self.store.add_invoice(*data); rows=[r for r in self.store.invoices(name=data[0]) if r['id']==id]; token.check(); p=self.docs.spreadsheet('Invoice '+id,rows); return f'Invoice saved: {p}'
                self.pending=None
        if t in ('proceed','go ahead','yes proceed','yes go ahead','do it','continue','retry'):
            raise ValueError('No presentation is waiting. Say: create a presentation about solar energy. Then say proceed.')
        if t=='confirm': raise ValueError('No active approval. Ask for the action again.')
        if screen_command(t):
            return review_screen(token, diagnose=t in SCREEN_DIAGNOSE)
        if a:=m(r'(?:create|make|prepare|build)(?: me)?(?: a)? (?:ppt|power\s?point|presentation)(?: presentation)? (?:on|about|for) (.+)'):
            self.ask('ppt',a[1]); return 'Say proceed to create six professional slides, or choose minimalist, professional, or creative.'
        if a:=m(r'(?:create|write|make)(?: a)? (?:word document|word report|report|document) (?:on|about) (.+)'):
            sections=self.brain.draft(a[1],4,'report'); token.check(); return f'Word document saved: {self.docs.word(a[1],sections)}'
        if a:=m(r'(?:create|write|make)(?: a)? pdf (?:on|about) (.+)'):
            sections=self.brain.draft(a[1],4,'report'); token.check(); return f'PDF saved: {self.docs.pdf(a[1],sections)}'
        if a:=m(r'(?:create|make)(?: a)? folder(?: called| named)? (.+)'):
            name=a[1].strip(); path=(self.docs.root/name).resolve()
            if path.parent!=self.docs.root or not re.fullmatch(r'[\w -]{1,80}',name): raise ValueError('Choose a simple folder name in SUNDAY workspace.')
            token.check(); path.mkdir(exist_ok=True); return f'Folder ready: {path}'
        if a:=m(r'(?:write|create) (?:text )?file ([\w -]{1,80}\.txt) (?:with|containing) (.+)'):
            p=(self.docs.root/a[1]).resolve()
            if p.parent!=self.docs.root: raise ValueError('Invalid file path.')
            token.check()
            with p.open('x',encoding='utf-8') as f: f.write(a[2])
            return f'File saved: {p}'
        if a:=m(r'read file ([\w -]{1,80}\.txt)'):
            p=(self.docs.root/a[1]).resolve()
            if p.parent!=self.docs.root or not p.is_file() or p.stat().st_size>65536: raise ValueError('File not found or too large.')
            token.check(); return p.read_text(encoding='utf-8')[:3000]
        if a:=m(r'edit file ([\w -]{1,80}\.txt) (?:with|to) (.+)'):
            p=(self.docs.root/a[1]).resolve()
            if p.parent!=self.docs.root or not p.is_file(): raise ValueError('File not found in SUNDAY workspace.')
            token.check(); out=self.docs.output(p.stem+' revised','txt'); out.write_text(a[2],encoding='utf-8'); return f'Revised copy saved: {out}'
        if a:=m(r'(?:open|launch) (chrome|notepad|calculator|file explorer|edge|vs code)'):
            token.check(); return self.browser.open_app(a[1].lower())
        if t in ('chrome kholo','chrome khol do','क्रोम खोलो'):
            token.check(); return self.browser.open_app('chrome')
        if a:=m(r'(?:open )?(chrome|google|youtube)(?: and)? search(?: for)? (.+)'):
            self.require_online(); token.check(); self.source='youtube' if a[1].lower()=='youtube' else 'google'; result=self.browser.search(a[2],self.source); self.browser_active=True; return result
        if t=='open youtube':
            self.require_online(); token.check(); result=self.browser.navigate('https://www.youtube.com'); self.source='youtube'; self.browser_active=True; return result
        if a:=m(r'(?:search(?: for)?|google) (.+)'):
            self.require_online(); token.check(); result=self.browser.search(a[1],self.source); self.browser_active=True; return result
        if a:=m(r'open (https://\S+)'):
            self.require_online(); token.check(); result=self.browser.navigate(a[1]); self.browser_active=True; return result
        if t in ('play the first video','open the first result','play first video','scroll down','scroll up','new tab','open another tab','pause video','pause it','play video','play it'):
            self.require_online()
            if not self.browser_active: raise ValueError('Open or search a website first.')
            token.check()
            if t.startswith(('play the first','open the first','play first')): return self.browser.first(play=t.startswith("play"))
            if t.startswith('scroll'): return self.browser.scroll(t.split()[-1])
            if 'tab' in t: return self.browser.tab()
            return self.browser.media(t.startswith('play'))
        if t=='list customers': return ', '.join(c['name'] for c in self.store.customers()) or 'No customers saved yet.'
        if a:=m(r'(add|edit) customer (.+?) phone ([+\d][\d -]{5,19})'):
            if a[1].lower()=='edit' and not self.store.customer(a[2]): raise ValueError('Customer not found.')
            self.ask(a[1].lower(),(a[2],a[3])); return f'{a[1].capitalize()} customer {a[2]} with phone {a[3]}? Type confirm to proceed.'
        if a:=m(r'create invoice for (.+?) item (.+?) quantity (\d+) price (\d+(?:\.\d{1,2})?) tax (\d+(?:\.\d{1,2})?)'):
            if not self.store.customer(a[1]): raise ValueError('Customer not found.')
            self.ask('invoice',(a[1],a[2],int(a[3]),a[4],a[5])); return f'Create invoice for {a[1]}: {a[3]} × INR {a[4]}, tax {a[5]}%? Type confirm.'
        if a:=m(r'(?:create|export|show)(?: an?)? invoice (?:for|of) (.+)'):
            if not self.store.customer(a[1]): raise ValueError('Customer not found. Add the customer first.')
            rows=self.store.invoices(name=a[1]);
            if not rows: return 'No invoices saved. Supply item, quantity, price and tax to create one.'
            token.check(); return f'Invoice export saved: {self.docs.spreadsheet("Invoices "+a[1],rows)}'
        if a:=MONTH_END.fullmatch(raw):
            month=report_month(a[1], datetime.date.today())
            path, activity, highlights = close_report(self.store, self.docs, month, token)
            label = f"For {month}, {highlights} Month-end sales report saved" if activity else f"No recorded sales or credits for {month}. Report saved"
            return f"{label}: {path}"
        if a:=m(r'call(?: customer)? (.+)'):
            c=self.store.customer(a[1]);
            if not c: raise ValueError('Customer not found.')
            return f'{c["name"]} has {len(self.store.invoices(name=a[1]))} saved invoices. Real calling is not configured.'
        if t in ('hello','hi','hey','namaste','नमस्ते','hey sunday','sunday'): return 'Hi! How can I help?'
        if re.search(r'\b(open|create|delete|call|send|buy|search|edit|run|restart|shutdown|download|click|play|invoice|kholo|karo|banao|bhejo)\b',t) or re.search('[खोलबनभेज]', t) and any(x in t for x in ('खोल','बना','भेज')): raise ValueError('That action is not supported in this form. Please rephrase.')
        if len(t.split())<=1: return 'Could you repeat that?'
        return self.brain.chat(raw,self.store.history())
