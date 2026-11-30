"""A deliberately messy *practice* tax portal with no API (for the SUNDAY demo).

Not a government website and not a copy of one: generic look, clearly marked DEMO. It behaves
like the real-world portals a small-business operator fights with:
  * login with an image captcha (the employee must ask the owner for it)
  * a notice pop-up on the dashboard, dropdown menus, random element ids on every page load
  * slow spinners, tiles that open modal forms, "your session is about to expire" interruptions
  * money moves only after a confirm dialog, filing needs an OTP sent to the owner's phone
The only way to file is to operate the pages, like a person would.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import random
import secrets
import string
from typing import Any

MONTHS = ["April", "May", "June", "July", "August", "September", "October", "November", "December", "January", "February", "March"]


def fy_of(year: int, month: int) -> str:
    start = year if month >= 4 else year - 1
    return f"{start}-{str(start + 1)[2:]}"


def _rid(prefix: str = "f") -> str:
    return prefix + "_" + secrets.token_hex(3)


CSS = """
*{box-sizing:border-box}body{margin:0;font:14px/1.45 Segoe UI,Arial,sans-serif;background:#eef1f5;color:#222}
.demo{background:#ffe08a;color:#5a4300;text-align:center;font-size:12px;padding:3px;font-weight:600}
header{background:#24364f;color:#fff;padding:12px 24px;display:flex;align-items:center;gap:16px}
header b{font-size:18px;letter-spacing:.5px}header small{opacity:.75}
nav{background:#31496b;padding:0 24px;display:flex;gap:4px;position:relative}
nav .m{color:#fff;padding:10px 14px;cursor:pointer;user-select:none}nav .m:hover{background:#3d5a82}
.dd{display:none;position:absolute;top:40px;background:#fff;border:1px solid #bbb;min-width:210px;box-shadow:0 4px 12px #0003;z-index:5}
.dd a,.dd span{display:block;padding:9px 14px;color:#1d3557;text-decoration:none;cursor:pointer}.dd a:hover,.dd span:hover{background:#e8eef7}
.sub{display:none;position:absolute;left:209px;top:70px;background:#fff;border:1px solid #bbb;min-width:200px}
main{max-width:1060px;margin:22px auto;background:#fff;padding:22px 26px;border-radius:4px;box-shadow:0 1px 3px #0002;min-height:420px}
h2{margin:0 0 14px;color:#24364f;font-size:19px}label{display:block;margin:10px 0 4px;font-weight:600}
input[type=text],input[type=password],select{width:100%;max-width:360px;padding:8px;border:1px solid #9aa;border-radius:3px}
button,.btn{background:#24364f;color:#fff;border:0;padding:9px 18px;border-radius:3px;cursor:pointer;font-weight:600;margin:4px 6px 4px 0;text-decoration:none;display:inline-block}
button[disabled]{background:#aab4c2;cursor:not-allowed}.alt{background:#fff;color:#24364f;border:1px solid #24364f}
.err{color:#b00020;font-weight:600;margin:8px 0}.ok{color:#11752f;font-weight:600}
table{border-collapse:collapse;width:100%;margin:10px 0}td,th{border:1px solid #c9d1dc;padding:6px 8px;text-align:left;font-size:13px}th{background:#e8eef7}
td input{width:110px;padding:5px;border:1px solid #9aa}
.tiles{display:flex;gap:14px;flex-wrap:wrap}.tile{border:1px solid #c9d1dc;border-top:4px solid #24364f;padding:14px;width:310px;border-radius:3px;background:#fafcff}
.tile h3{margin:0 0 6px;font-size:15px}.modal-bg{position:fixed;inset:0;background:#0006;display:none;align-items:center;justify-content:center;z-index:9}
.modal{background:#fff;padding:20px 24px;border-radius:4px;max-width:900px;width:92%;max-height:86vh;overflow:auto}
.spin{display:none;position:fixed;inset:0;background:#fff9;z-index:20;align-items:center;justify-content:center;font-weight:700;color:#24364f;font-size:16px}
.toast{position:fixed;top:14px;right:14px;background:#11752f;color:#fff;padding:10px 16px;border-radius:3px;display:none;z-index:30}
.amt{font-weight:700}
"""

JS = """
function $(s){return document.querySelector(s)}
function spin(ms){return new Promise(r=>{const s=$('#spin');s.style.display='flex';setTimeout(()=>{s.style.display='none';r()},ms)})}
function toast(t){const e=$('#toast');e.textContent=t;e.style.display='block';setTimeout(()=>e.style.display='none',3500)}
function openM(id){document.getElementById(id).style.display='flex'}function closeM(id){document.getElementById(id).style.display='none'}
function menu(){const d=$('#dd');d.style.display=d.style.display=='block'?'none':'block'}
function sub(){const d=$('#sub');d.style.display=d.style.display=='block'?'none':'block'}
"""


def page(title: str, body: str, logged_in: bool = True, extra_js: str = "") -> str:
    nav = ""
    if logged_in:
        nav = f"""<nav><div class="m" onclick="location.href='/gst/dashboard'">Dashboard</div>
<div class="m" id="{_rid('svc')}" onclick="menu()">Services ▾</div>
<div class="m">Downloads</div><div class="m">Help</div><div class="m" onclick="location.href='/gst/logout'">Logout</div>
<div class="dd" id="dd" style="left:120px"><span>Registration</span><span>Ledgers</span><span onclick="sub()">Returns ▸</span><span>Payments</span>
<div class="sub" id="sub"><a href="/gst/returns">Returns Dashboard</a><a href="#">Track Return Status</a><a href="#">View e-Filed Returns</a></div></div></nav>"""
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{html.escape(title)} | Taxpayer Services (Demo)</title><style>{CSS}</style></head>
<body><div class="demo">PRACTICE PORTAL FOR THE SUNDAY DEMO — NOT A GOVERNMENT WEBSITE — NO REAL TAX IS FILED OR PAID</div>
<header><b>Taxpayer Services Portal</b><small>Goods &amp; Services Tax · demo environment</small></header>{nav}
<main>{body}</main><div class="spin" id="spin">Please wait… loading</div><div class="toast" id="toast"></div>
<script>{JS}{extra_js}</script></body></html>"""


def captcha_svg(code: str) -> str:
    rnd = random.Random(code)
    parts = []
    for i, ch in enumerate(code):
        x, y, rot = 18 + i * 26, 34 + rnd.randint(-5, 5), rnd.randint(-25, 25)
        parts.append(f'<text x="{x}" y="{y}" transform="rotate({rot} {x} {y})" font-size="26" font-family="Courier New" font-weight="bold" fill="#{rnd.randint(0x202020, 0x555555):06x}">{ch}</text>')
    lines = "".join(f'<line x1="{rnd.randint(0,150)}" y1="{rnd.randint(0,50)}" x2="{rnd.randint(0,150)}" y2="{rnd.randint(0,50)}" stroke="#889" stroke-width="1.5"/>' for _ in range(6))
    dots = "".join(f'<circle cx="{rnd.randint(0,150)}" cy="{rnd.randint(0,50)}" r="1.2" fill="#667"/>' for _ in range(40))
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="150" height="50" style="background:#e9edf2">{lines}{dots}{"".join(parts)}</svg>'


class Portal:
    """State + pages. `handle()` is called by the local HTTP server."""

    def __init__(self, username: str, password: str, gstin: str, owner: str, mobile: str = "+91 98XXXXX821", session_expiry: bool = False, seed: int | None = None):
        self.username, self.password, self.gstin, self.owner, self.mobile = username, password, gstin, owner, mobile
        self.session_expiry = session_expiry
        self.rand = random.Random(seed)
        self.sessions: dict[str, dict] = {}
        self.pre: dict[str, str] = {}          # pre-login token → captcha code
        self.returns: dict[str, dict] = {}     # "2026-27/October" → state
        self.sms: list[dict] = []
        self.filings: list[dict] = []
        self.cash_balance = 100000.0
        self._expired_once = False

    # ------------------------------------------------------------------ helpers
    def _ret(self, fy: str, month: str) -> dict:
        return self.returns.setdefault(f"{fy}/{month}", {"t31": None, "t4": None, "saved": False, "paid": False, "arn": None, "otp": None})

    def latest_sms(self) -> dict | None:
        return self.sms[-1] if self.sms else None

    def _liability(self, r: dict) -> dict:
        t31, t4 = r["t31"] or {}, r["t4"] or {}
        heads = {}
        for h, k31, k4 in (("Integrated Tax", "igst", "igst"), ("Central Tax", "cgst", "cgst"), ("State/UT Tax", "sgst", "sgst")):
            liab = float(t31.get(k31, 0) or 0)
            itc = min(liab, float(t4.get(k4, 0) or 0))
            heads[h] = {"liability": liab, "itc": itc, "cash": round(liab - itc, 2)}
        return heads

    # ------------------------------------------------------------------ routing
    def handle(self, method: str, path: str, query: dict, form: dict, cookies: dict) -> tuple[int, dict, str | bytes]:
        sid = cookies.get("gstsid")
        sess = self.sessions.get(sid or "")
        if path in ("/gst", "/gst/"):
            return self._login_page(cookies)
        if path == "/gst/captcha.svg":
            code = self.pre.get(cookies.get("gstpre", ""), "")
            return 200, {"Content-Type": "image/svg+xml", "Cache-Control": "no-store"}, captcha_svg(code or "00000")
        if path == "/gst/login" and method == "POST":
            return self._login(form, cookies)
        if path == "/gst/dev/sms":
            return 200, {"Content-Type": "application/json"}, json.dumps(self.sms[-5:])
        if path == "/gst/dev/filings":
            return 200, {"Content-Type": "application/json"}, json.dumps(self.filings)
        if not sess:
            return self._expired()
        if self.session_expiry and sess.get("expire_on") == path and not self._expired_once:
            self._expired_once = True  # happens once, like a real time-out, not on every visit
            self.sessions.pop(sid, None)
            return self._expired()
        if path == "/gst/logout":
            self.sessions.pop(sid, None)
            return 302, {"Location": "/gst/"}, ""
        if path == "/gst/dashboard":
            return self._dashboard()
        if path == "/gst/returns":
            return self._returns()
        if path == "/gst/3b":
            return self._3b(query)
        if path == "/gst/api/3b/save" and method == "POST":
            return self._save(form)
        if path == "/gst/3b/payment":
            return self._payment(query)
        if path == "/gst/api/3b/pay" and method == "POST":
            return self._pay(form)
        if path == "/gst/api/3b/otp" and method == "POST":
            return self._send_otp(form)
        if path == "/gst/api/3b/file" and method == "POST":
            return self._file(form)
        if path == "/gst/3b/ack":
            return self._ack(query)
        return 404, {"Content-Type": "text/html"}, page("Not found", "<h2>Page not found</h2>")

    # ------------------------------------------------------------------ login
    def _login_page(self, cookies: dict, error: str = "") -> tuple[int, dict, str]:
        token = secrets.token_hex(8)
        self.pre[token] = "".join(self.rand.choice(string.digits) for _ in range(5))
        u, p, c = _rid("u"), _rid("p"), _rid("c")
        body = f"""<h2>Login</h2>{f'<div class="err">{html.escape(error)}</div>' if error else ''}
<form method="post" action="/gst/login" autocomplete="off">
<label for="{u}">Username*</label><input type="text" id="{u}" name="username" placeholder="Enter Username">
<label for="{p}">Password*</label><input type="password" id="{p}" name="password" placeholder="Enter Password">
<label for="{c}">Type the characters you see in the image below*</label><input type="text" id="{c}" name="captcha" placeholder="Enter Characters shown below" maxlength="6">
<div style="margin:8px 0"><img id="captcha-img" alt="captcha" src="/gst/captcha.svg?t={token}"> <a href="/gst/" style="font-size:12px">↻ refresh</a></div>
<button type="submit">LOGIN</button></form>"""
        return 200, {"Content-Type": "text/html", "Set-Cookie": f"gstpre={token}; Path=/gst; HttpOnly"}, page("Login", body, logged_in=False)

    def _login(self, form: dict, cookies: dict) -> tuple[int, dict, str]:
        code = self.pre.pop(cookies.get("gstpre", ""), None)
        if not code or form.get("captcha", "").strip() != code:
            return self._login_page(cookies, "Enter valid Letters shown.")
        if form.get("username", "").strip() != self.username or form.get("password", "") != self.password:
            return self._login_page(cookies, "Invalid Username or Password. Please try again.")
        sid = secrets.token_hex(12)
        self.sessions[sid] = {"login": dt.datetime.now().isoformat(), "expire_on": "/gst/3b/payment" if self.session_expiry else None}
        return 302, {"Location": "/gst/dashboard", "Set-Cookie": f"gstsid={sid}; Path=/gst; HttpOnly"}, ""

    def _expired(self) -> tuple[int, dict, str]:
        body = '<h2>Session Expired</h2><p class="err">Your session has expired. Please login again.</p><a class="btn" href="/gst/">LOGIN</a>'
        return 200, {"Content-Type": "text/html"}, page("Session expired", body, logged_in=False)

    # ------------------------------------------------------------------ dashboard
    def _dashboard(self) -> tuple[int, dict, str]:
        body = f"""<h2>Welcome to the Taxpayer Dashboard</h2><p>GSTIN: <b>{self.gstin}</b> · Legal name: <b>{html.escape(self.owner)}</b></p>
<p>Use <b>Services → Returns → Returns Dashboard</b> to prepare and file returns.</p>
<div class="tiles"><div class="tile"><h3>Electronic Cash Ledger</h3>Balance: <span class="amt">₹ {self.cash_balance:,.2f}</span></div>
<div class="tile"><h3>Notices &amp; Orders</h3>0 new</div></div>
<div class="modal-bg" id="notice"><div class="modal" style="max-width:520px"><h3>Important Notice</h3>
<p>Taxpayers are advised to file their monthly return before the due date to avoid late fee and interest.
Kindly verify the auto-populated values before filing.</p><button class="alt" onclick="closeM('notice')">REMIND ME LATER</button></div></div>"""
        return 200, {"Content-Type": "text/html"}, page("Dashboard", body, extra_js="setTimeout(()=>openM('notice'),700)")

    def _returns(self) -> tuple[int, dict, str]:
        fy, per = _rid("fy"), _rid("per")
        opts_fy = "".join(f"<option>{y}</option>" for y in ("Select", "2024-25", "2025-26", "2026-27", "2027-28"))
        opts_m = "".join(f"<option>{m}</option>" for m in ["Select"] + MONTHS)
        body = f"""<h2>File Returns</h2><div style="display:flex;gap:24px;flex-wrap:wrap">
<div><label for="{fy}">Financial Year*</label><select id="{fy}" name="fy">{opts_fy}</select></div>
<div><label for="{per}">Return Filing Period*</label><select id="{per}" name="period">{opts_m}</select></div></div>
<button onclick="search()">SEARCH</button><div id="err" class="err"></div><div class="tiles" id="tiles" style="margin-top:16px"></div>"""
        js = f"""async function search(){{const fy=$('#{fy}').value,m=$('#{per}').value;if(fy=='Select'||m=='Select'){{$('#err').textContent='Please select Financial Year and Return Filing Period.';return}}
$('#err').textContent='';await spin(1500);const q='fy='+encodeURIComponent(fy)+'&month='+encodeURIComponent(m);
$('#tiles').innerHTML=`<div class="tile"><h3>Details of outward supplies (GSTR-1)</h3>Status: Not Filed<br><button class="alt">VIEW</button><button class="alt">PREPARE ONLINE</button></div>
<div class="tile" id="t3b"><h3>Monthly Return GSTR-3B</h3>Status: Not Filed<br><a class="btn" href="/gst/3b?${{q}}">PREPARE ONLINE</a><button class="alt">PREPARE OFFLINE</button></div>
<div class="tile"><h3>Auto drafted ITC Statement GSTR-2B</h3><button class="alt">VIEW</button><button class="alt">DOWNLOAD</button></div>`}}"""
        return 200, {"Content-Type": "text/html"}, page("Returns Dashboard", body, extra_js=js)

    # ------------------------------------------------------------------ GSTR-3B
    def _3b(self, q: dict) -> tuple[int, dict, str]:
        fy, month = q.get("fy", ""), q.get("month", "")
        r = self._ret(fy, month)
        if r["arn"]:
            return 302, {"Location": f"/gst/3b/ack?fy={fy}&month={month}"}, ""
        ids = {k: _rid(k) for k in ("ta", "ia", "ca", "sa", "xa", "i5", "c5", "s5")}
        t31, t4 = r["t31"] or {}, r["t4"] or {}
        v = lambda d, k: f'{float(d.get(k, 0) or 0):.2f}'  # noqa: E731
        zero_rows = "".join(f'<tr><td>{lbl}</td>' + "".join('<td><input type="text" value="0.00"></td>' for _ in range(5)) + "</tr>" for lbl in (
            "(b) Outward taxable supplies (zero rated)", "(c) Other outward supplies (Nil rated, exempted)", "(d) Inward supplies (liable to reverse charge)", "(e) Non-GST outward supplies"))
        itc_rows = "".join(f'<tr><td>{lbl}</td>' + "".join('<td><input type="text" value="0.00"></td>' for _ in range(4)) + "</tr>" for lbl in (
            "(1) Import of goods", "(2) Import of services", "(3) Inward supplies liable to reverse charge", "(4) Inward supplies from ISD"))
        body = f"""<h2>GSTR-3B — {html.escape(month)} {html.escape(fy)}</h2><p>GSTIN {self.gstin}</p>
<div id="q" class="tile" style="width:auto"><h3>Please answer the following questions to show the relevant tables</h3>
<p>A) Did you make outward taxable supplies during the tax period? <label style="display:inline;font-weight:400"><input type="radio" name="qa" value="yes"> Yes</label> <label style="display:inline;font-weight:400"><input type="radio" name="qa" value="no" checked> No</label></p>
<p>B) Do you want to claim Input Tax Credit? <label style="display:inline;font-weight:400"><input type="radio" name="qb" value="yes"> Yes</label> <label style="display:inline;font-weight:400"><input type="radio" name="qb" value="no" checked> No</label></p>
<button onclick="nextQ()">NEXT</button></div>
<div id="tilesbox" style="display:none"><div class="tiles">
<div class="tile" id="tile31" onclick="openM('m31')" style="cursor:pointer"><h3>3.1 Tax on outward and reverse charge inward supplies</h3><div id="s31">Not entered</div></div>
<div class="tile" id="tile4" onclick="openM('m4')" style="cursor:pointer"><h3>4. Eligible ITC</h3><div id="s4">Not entered</div></div></div>
<div style="margin-top:16px"><button id="save" onclick="save()">SAVE GSTR-3B</button><button id="topay" disabled onclick="location.href='/gst/3b/payment?fy='+encodeURIComponent('{fy}')+'&month='+encodeURIComponent('{month}')">PROCEED TO PAYMENT</button></div></div>
<div class="modal-bg" id="m31"><div class="modal"><h3>3.1 Details of Outward supplies and inward supplies liable to reverse charge</h3>
<table><tr><th>Nature of Supplies</th><th>Total Taxable value (₹)</th><th>Integrated Tax (₹)</th><th>Central Tax (₹)</th><th>State/UT Tax (₹)</th><th>Cess (₹)</th></tr>
<tr><td>(a) Outward taxable supplies (other than zero rated, nil rated and exempted)</td><td><input type="text" id="{ids['ta']}" value="{v(t31,'taxable')}"></td><td><input type="text" id="{ids['ia']}" value="{v(t31,'igst')}"></td><td><input type="text" id="{ids['ca']}" value="{v(t31,'cgst')}"></td><td><input type="text" id="{ids['sa']}" value="{v(t31,'sgst')}"></td><td><input type="text" id="{ids['xa']}" value="0.00"></td></tr>
{zero_rows}</table><button onclick="c31()">CONFIRM</button><button class="alt" onclick="closeM('m31')">CANCEL</button></div></div>
<div class="modal-bg" id="m4"><div class="modal"><h3>4. Eligible ITC</h3>
<table><tr><th>Details</th><th>Integrated Tax (₹)</th><th>Central Tax (₹)</th><th>State/UT Tax (₹)</th><th>Cess (₹)</th></tr>
<tr><th colspan="5">(A) ITC Available (whether in full or part)</th></tr>{itc_rows}
<tr><td>(5) All other ITC</td><td><input type="text" id="{ids['i5']}" value="{v(t4,'igst')}"></td><td><input type="text" id="{ids['c5']}" value="{v(t4,'cgst')}"></td><td><input type="text" id="{ids['s5']}" value="{v(t4,'sgst')}"></td><td><input type="text" value="0.00"></td></tr>
</table><button onclick="c4()">CONFIRM</button><button class="alt" onclick="closeM('m4')">CANCEL</button></div></div>
<div class="modal-bg" id="mexp"><div class="modal" style="max-width:460px"><h3>Session about to expire</h3><p>Your session will expire in 2 minutes due to inactivity.</p><button onclick="closeM('mexp')">CONTINUE</button></div></div>"""
        expire = "true" if self.rand.random() < 0.6 else "false"
        js = f"""function nextQ(){{if(document.querySelector('input[name=qa]:checked').value!='yes'||document.querySelector('input[name=qb]:checked').value!='yes'){{alert('Select Yes for both questions to report outward supplies and ITC.');return}}$('#q').style.display='none';$('#tilesbox').style.display='block'}}
function n(id){{return parseFloat((document.getElementById(id).value||'0').replace(/,/g,''))||0}}
function c31(){{if(n('{ids['ta']}')<=0){{alert('Taxable value is mandatory');return}}window.t31={{taxable:n('{ids['ta']}'),igst:n('{ids['ia']}'),cgst:n('{ids['ca']}'),sgst:n('{ids['sa']}')}};$('#s31').innerHTML='Taxable ₹'+t31.taxable.toFixed(2)+' · IGST ₹'+t31.igst.toFixed(2)+' · CGST ₹'+t31.cgst.toFixed(2)+' · SGST ₹'+t31.sgst.toFixed(2);closeM('m31')}}
function c4(){{window.t4={{igst:n('{ids['i5']}'),cgst:n('{ids['c5']}'),sgst:n('{ids['s5']}')}};$('#s4').innerHTML='ITC IGST ₹'+t4.igst.toFixed(2)+' · CGST ₹'+t4.cgst.toFixed(2)+' · SGST ₹'+t4.sgst.toFixed(2);closeM('m4')}}
async function save(){{if(!window.t31||!window.t4){{alert('Please enter details in Table 3.1 and Table 4 before saving.');return}}await spin(2200);
if({expire}&&!window.warned){{window.warned=1;openM('mexp');return}}
const r=await fetch('/gst/api/3b/save',{{method:'POST',headers:{{'Content-Type':'application/x-www-form-urlencoded'}},body:new URLSearchParams({{fy:'{fy}',month:'{month}',data:JSON.stringify({{t31:window.t31,t4:window.t4}})}})}});
if(r.ok){{toast('Save request is accepted successfully.');$('#topay').disabled=false}}else toast('Save failed, try again')}}"""
        return 200, {"Content-Type": "text/html"}, page("GSTR-3B", body, extra_js=js)

    def _save(self, form: dict) -> tuple[int, dict, str]:
        r = self._ret(form.get("fy", ""), form.get("month", ""))
        data = json.loads(form.get("data") or "{}")
        r["t31"], r["t4"], r["saved"] = data.get("t31"), data.get("t4"), True
        return 200, {"Content-Type": "application/json"}, '{"status":"accepted"}'

    def _payment(self, q: dict) -> tuple[int, dict, str]:
        fy, month = q.get("fy", ""), q.get("month", "")
        r = self._ret(fy, month)
        if not r["saved"]:
            return 200, {"Content-Type": "text/html"}, page("Payment", '<p class="err">Please save GSTR-3B before proceeding to payment.</p>')
        heads = self._liability(r)
        total = sum(h["cash"] for h in heads.values())
        rows = "".join(f"<tr><td>{h}</td><td>{x['liability']:,.2f}</td><td>{x['itc']:,.2f}</td><td class='amt'>{x['cash']:,.2f}</td></tr>" for h, x in heads.items())
        paid = r["paid"]
        body = f"""<h2>6.1 Payment of tax — {html.escape(month)} {html.escape(fy)}</h2>
<table><tr><th>Description</th><th>Tax payable (₹)</th><th>Paid through ITC (₹)</th><th>Tax to be paid in cash (₹)</th></tr>{rows}
<tr><th>Total</th><th></th><th></th><th id="cash-total" class="amt">{total:,.2f}</th></tr></table>
<p>Electronic Cash Ledger balance: <b>₹ {self.cash_balance:,.2f}</b></p>
<div id="paybox" style="{'display:none' if paid else ''}"><button id="pay" onclick="openM('mconf')">MAKE PAYMENT/POST CREDIT TO LEDGER</button></div>
<div id="filebox" style="{'' if paid else 'display:none'}"><p class="ok">✔ Payment successful. Ledgers updated.</p>
<label style="font-weight:400"><input type="checkbox" id="decl"> I/We hereby solemnly affirm and declare that the information given herein above is true and correct to the best of my/our knowledge and belief and nothing has been concealed therefrom.</label>
<label for="sig">Name of Authorised Signatory*</label><select id="sig"><option>Select</option><option>{html.escape(self.owner)}</option></select>
<div style="margin-top:10px"><button class="alt" onclick="alert('DSC not registered for this user.')">FILE GSTR-3B WITH DSC</button><button id="evc" onclick="evc()">FILE GSTR-3B WITH EVC</button></div></div>
<div class="modal-bg" id="mconf"><div class="modal" style="max-width:520px"><h3>Confirmation</h3><p>Cash ledger will be debited by <b>₹ {total:,.2f}</b> to offset the liability. Are you sure you want to proceed?</p>
<button onclick="pay()">YES</button><button class="alt" onclick="closeM('mconf')">NO</button></div></div>
<div class="modal-bg" id="motp"><div class="modal" style="max-width:480px"><h3>Verify EVC</h3><p>An OTP has been sent to the registered mobile number {self.mobile} and e-mail.</p>
<label for="otp">Enter OTP*</label><input type="text" id="otp" maxlength="6"><div id="otperr" class="err"></div><button onclick="verify()">VERIFY</button></div></div>"""
        js = f"""async function pay(){{closeM('mconf');await spin(2000);const r=await fetch('/gst/api/3b/pay',{{method:'POST',headers:{{'Content-Type':'application/x-www-form-urlencoded'}},body:new URLSearchParams({{fy:'{fy}',month:'{month}'}})}});
if(r.ok){{$('#paybox').style.display='none';$('#filebox').style.display='block';toast('Payment successful')}}}}
async function evc(){{if(!$('#decl').checked){{alert('Please select the declaration checkbox.');return}}if($('#sig').value=='Select'){{alert('Please select Authorised Signatory.');return}}
await spin(1200);await fetch('/gst/api/3b/otp',{{method:'POST',headers:{{'Content-Type':'application/x-www-form-urlencoded'}},body:new URLSearchParams({{fy:'{fy}',month:'{month}'}})}});openM('motp')}}
async function verify(){{await spin(1500);const r=await fetch('/gst/api/3b/file',{{method:'POST',headers:{{'Content-Type':'application/x-www-form-urlencoded'}},body:new URLSearchParams({{fy:'{fy}',month:'{month}',otp:$('#otp').value}})}});
const j=await r.json();if(j.arn){{location.href='/gst/3b/ack?fy='+encodeURIComponent('{fy}')+'&month='+encodeURIComponent('{month}')}}else{{$('#otperr').textContent=j.error||'Invalid OTP'}}}}"""
        return 200, {"Content-Type": "text/html"}, page("Payment", body, extra_js=js)

    def _pay(self, form: dict) -> tuple[int, dict, str]:
        r = self._ret(form.get("fy", ""), form.get("month", ""))
        if not r["paid"]:
            total = sum(h["cash"] for h in self._liability(r).values())
            self.cash_balance -= total
            r["paid"] = True
            r["paid_amount"] = total
        return 200, {"Content-Type": "application/json"}, '{"status":"paid"}'

    def _send_otp(self, form: dict) -> tuple[int, dict, str]:
        r = self._ret(form.get("fy", ""), form.get("month", ""))
        r["otp"] = "".join(self.rand.choice(string.digits) for _ in range(6))
        self.sms.append({"to": self.mobile, "at": dt.datetime.now().isoformat(timespec="seconds"), "text": f"{r['otp']} is the OTP for filing GSTR-3B for {form.get('month')} {form.get('fy')}. Do not share it with anyone. -GSTN (demo)"})
        return 200, {"Content-Type": "application/json"}, '{"status":"sent"}'

    def _file(self, form: dict) -> tuple[int, dict, str]:
        fy, month = form.get("fy", ""), form.get("month", "")
        r = self._ret(fy, month)
        if not r["otp"] or form.get("otp", "").strip() != r["otp"]:
            return 200, {"Content-Type": "application/json"}, '{"error":"Invalid OTP. Please enter the correct OTP."}'
        if not r["arn"]:
            m = MONTHS.index(month) if month in MONTHS else 0
            r["arn"] = f"AA27{(m + 4) % 12 or 12:02d}{fy[2:4]}{self.rand.randint(1000000, 9999999)}"
            self.filings.append({"fy": fy, "month": month, "arn": r["arn"], "paid": r.get("paid_amount"), "t31": r["t31"], "t4": r["t4"], "filed_at": dt.datetime.now().isoformat(timespec="seconds")})
        return 200, {"Content-Type": "application/json"}, json.dumps({"arn": r["arn"]})

    def _ack(self, q: dict) -> tuple[int, dict, str]:
        fy, month = q.get("fy", ""), q.get("month", "")
        r = self._ret(fy, month)
        if not r["arn"]:
            return 302, {"Location": "/gst/returns"}, ""
        body = f"""<h2>Acknowledgement</h2><p class="ok" style="font-size:16px">✔ GSTR-3B for {html.escape(month)} {html.escape(fy)} has been filed successfully.</p>
<table><tr><th>GSTIN</th><td>{self.gstin}</td></tr><tr><th>Return period</th><td>{html.escape(month)} {html.escape(fy)}</td></tr>
<tr><th>ARN</th><td id="arn"><b>{r['arn']}</b></td></tr><tr><th>Tax paid in cash</th><td>₹ {float(r.get('paid_amount') or 0):,.2f}</td></tr>
<tr><th>Filed on</th><td>{dt.datetime.now():%d/%m/%Y %H:%M}</td></tr></table><a class="btn" href="/gst/dashboard">BACK TO DASHBOARD</a>"""
        return 200, {"Content-Type": "text/html"}, page("Acknowledgement", body)
