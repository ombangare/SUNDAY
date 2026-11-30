import os, subprocess
from urllib.parse import urlencode
from pathlib import Path

class Browser:
    def __init__(self): self.page=None; self.context=None; self.pw=None; self.source=None
    def open_app(self,app):
        if os.name!='nt': raise RuntimeError('Windows application controls require Windows.')
        if app=='chrome':
            exe=next((p for p in [Path(os.environ.get('PROGRAMFILES','C:/Program Files'))/'Google/Chrome/Application/chrome.exe',Path(os.environ.get('PROGRAMFILES(X86)','C:/Program Files (x86)'))/'Google/Chrome/Application/chrome.exe',Path(os.environ.get('LOCALAPPDATA',''))/'Google/Chrome/Application/chrome.exe'] if p.is_file()),None)
            if not exe: raise RuntimeError('Chrome is not installed in a known location.')
            subprocess.Popen([str(exe),'about:blank']); return 'Requested Chrome to open.'
        exe={'notepad':'notepad.exe','calculator':'calc.exe','file explorer':'explorer.exe','edge':'msedge.exe','vs code':'code'}.get(app)
        if not exe: raise ValueError('Application not supported.')
        subprocess.Popen([exe]); return f'Requested {app} to open.'
    def ensure(self):
        if self.page is not None and not self.page.is_closed(): return self.page
        if self.pw: self.close()
        from playwright.sync_api import sync_playwright
        self.pw=sync_playwright().start()
        try: self.context=self.pw.chromium.launch(channel='chrome',headless=False,timeout=15000).new_context()
        except Exception: self.pw.stop(); self.pw=None; raise
        self.page=self.context.new_page(); self.page.set_default_timeout(5000); return self.page
    def navigate(self,url):
        from urllib.parse import urlsplit
        u=urlsplit(url)
        if u.scheme!='https' or not u.hostname or u.username or u.password: raise ValueError('Only HTTPS websites are supported.')
        p=self.ensure(); r=p.goto(url,wait_until='domcontentloaded',timeout=15000)
        if r and r.status>=400: raise RuntimeError(f'Website returned HTTP {r.status}.')
        return 'Opened '+(p.title() or u.hostname)[:100]+'.'
    def search(self,query,source):
        self.source=source; return self.navigate(('https://www.youtube.com/results?' + urlencode({'search_query':query})) if source=='youtube' else ('https://www.google.com/search?'+urlencode({'q':query})))
    def first(self,play=False):
        p=self.ensure()
        if self.source!='youtube': raise ValueError('First-result selection is currently supported on YouTube only.')
        links=p.locator('a#video-title'); links.first.wait_for(timeout=6000); href=links.first.get_attribute('href')
        if not href or not href.startswith('/watch?'): raise ValueError('No verified video result.')
        result=self.navigate('https://www.youtube.com'+href)
        if play: return self.media(True)
        return result
    def scroll(self,direction): self.ensure().mouse.wheel(0,650 if direction=='down' else -650); return 'Scrolled '+direction+'.'
    def tab(self): self.ensure(); self.page=self.context.new_page(); return 'New tab opened.'
    def media(self,play):
        p=self.ensure(); v=p.locator('video');
        if v.count()!=1: raise ValueError('No unique video found.')
        v.evaluate('(v, play) => play ? v.play() : v.pause()',play); paused=v.evaluate('v => v.paused')
        if paused==play: raise RuntimeError('Playback state did not change.')
        return 'Playing.' if play else 'Paused.'
    def close(self):
        if self.context: self.context.close()
        if self.pw: self.pw.stop()
        self.page=None; self.context=None; self.pw=None; self.source=None
