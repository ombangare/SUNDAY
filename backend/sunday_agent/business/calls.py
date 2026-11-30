"""Outbound collections call in Hindi (or English): a short, polite, human conversation.

The call adapts to what the customer says and returns a structured outcome the workflow acts on:
promise to pay (date), already paid (UTR → re-check the bank), goods returned / dispute (quantity →
credit note, needs the owner's OK), call back later.

Audio: in "softphone" mode the call runs on the laptop's speaker and microphone (the customer —
or the person playing the customer in a demo — talks to the laptop). The owner can also type the
customer's replies in the console. A telephony provider can be plugged into CallIO later.
"""
from __future__ import annotations

import datetime as dt
from typing import Any, Protocol

from .intents import understand

# Hindi spellings so the Hindi voice pronounces names naturally (extend as you add customers)
HI_NAMES = {
    "Ramesh": "रमेश", "Sunil": "सुनील", "Nikhil": "निखिल", "Ajay": "अजय", "Vijay": "विजय", "Om": "ओम",
    "Sharma Steel & Hardware": "शर्मा स्टील एंड हार्डवेयर", "Sharma Steel": "शर्मा स्टील",
}
HI_LETTERS = {"A": "ए", "B": "बी", "C": "सी", "D": "डी", "E": "ई", "F": "एफ", "G": "जी", "H": "एच", "I": "आई", "J": "जे", "K": "के",
              "L": "एल", "M": "एम", "N": "एन", "O": "ओ", "P": "पी", "Q": "क्यू", "R": "आर", "S": "एस", "T": "टी", "U": "यू",
              "V": "वी", "W": "डब्ल्यू", "X": "एक्स", "Y": "वाई", "Z": "ज़ेड"}


def hi_name(name: str) -> str:
    return HI_NAMES.get(name, name)


HI_DAYS = ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"]
HI_MONTHS = ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"]


class CallIO(Protocol):
    async def ring(self) -> None: ...
    async def say(self, text: str, lang: str) -> None: ...
    async def listen(self, timeout: float) -> str: ...
    async def update(self, transcript: list[dict], status: str) -> None: ...


def spoken_number(x: float) -> str:
    return str(int(round(x)))


def spoken_invoice(num: str, lang: str = "en") -> str:
    """SI-1043 → 'S I 1043' (Hindi: 'एस आई 1043') so the voice reads it clearly."""
    letters = "".join(ch for ch in num.split("-")[0] if ch.isalpha())
    digits = "".join(ch for ch in num if ch.isdigit())
    if lang == "hi":
        letters_spoken = " ".join(HI_LETTERS.get(ch.upper(), ch) for ch in letters)
    else:
        letters_spoken = " ".join(letters)
    return f"{letters_spoken} {digits}" if letters else digits


def spoken_date(d: dt.date, lang: str) -> str:
    if lang == "hi":
        return f"{d.day} {HI_MONTHS[d.month - 1]}"
    return d.strftime("%d %B").lstrip("0")


LINES = {
    "hi": {
        "greet": "नमस्ते {contact} जी, मैं संडे बोल रहा हूँ, {business} की तरफ़ से। क्या आपसे दो मिनट बात हो सकती है?",
        "ask": "आपका बिल नंबर {invoice}, {amount} रुपये का, {days} दिन से बकाया है। आप भुगतान कब तक कर पाएंगे?",
        "ask_utr": "अच्छा जी, धन्यवाद। क्या आप उसका यू टी आर या रेफ़रेंस नंबर बता सकते हैं? मैं बैंक में मिला लूँगा।",
        "got_utr": "धन्यवाद! यू टी आर नंबर नोट कर लिया है, मैं अभी बैंक में चेक करता हूँ।",
        "dispute": "समझ गया जी, {qty} पीस वापस आए हैं। मैं मालिक से बात करके उनका क्रेडिट नोट भेजवा दूँगा।",
        "dispute_noqty": "समझ गया जी, मैं ये बात मालिक को बता देता हूँ, वो आपसे बात कर लेंगे।",
        "ask_date": "और बाकी रकम आप कब तक दे पाएंगे?",
        "promise": "ठीक है जी, तो {date} तक। मैंने नोट कर लिया है।",
        "callback": "कोई बात नहीं जी, मैं बाद में फ़ोन करता हूँ।",
        "unclear": "माफ़ कीजिए, ठीक से सुनाई नहीं दिया। आप भुगतान कब तक कर पाएंगे?",
        "bye": "धन्यवाद जी, आपका दिन शुभ हो। नमस्ते!",
        "noanswer": "लगता है अभी बात नहीं हो पा रही। मैं बाद में फ़ोन करूँगा।",
    },
    "en": {
        "greet": "Hello {contact} ji, this is Sunday calling from {business}. Do you have two minutes?",
        "ask": "Your invoice {invoice} for {amount} rupees has been pending for {days} days. When will you be able to pay?",
        "ask_utr": "Thank you. Could you tell me the UTR or reference number? I'll match it in the bank.",
        "got_utr": "Thank you! I've noted the UTR and will check the bank right away.",
        "dispute": "Understood, {qty} pieces came back. I'll speak to the owner and send you a credit note.",
        "dispute_noqty": "Understood, I'll tell the owner and he'll speak with you.",
        "ask_date": "And by when can you pay the balance?",
        "promise": "Okay, by {date} then. I've noted it.",
        "callback": "No problem, I'll call you later.",
        "unclear": "Sorry, I didn't catch that. When will you be able to pay?",
        "bye": "Thank you, have a good day!",
        "noanswer": "Seems we can't talk right now. I'll call back later.",
    },
}


class CallSession:
    def __init__(self, io: CallIO, party: dict, invoice: dict, business: str, today: dt.date, listen_seconds: float = 14.0):
        self.io = io
        self.party = party
        self.inv = invoice
        self.business = business
        self.today = today
        self.lang = "hi" if (party.get("language") or "hi").startswith("hi") else "en"
        self.listen_seconds = listen_seconds
        self.transcript: list[dict] = []
        self.outcome: dict[str, Any] = {"paid": False, "utr": "", "promise_date": None, "return_qty": None, "dispute": False, "callback": False, "answered": False}

    def _l(self, key: str, **kw: Any) -> str:
        return LINES[self.lang][key].format(**kw)

    async def _say(self, text: str) -> None:
        self.transcript.append({"who": "sunday", "text": text, "at": dt.datetime.now().isoformat(timespec="seconds")})
        await self.io.update(self.transcript, "talking")
        await self.io.say(text, self.lang)

    async def _hear(self) -> str:
        await self.io.update(self.transcript, "listening")
        text = (await self.io.listen(self.listen_seconds) or "").strip()
        if text:
            self.transcript.append({"who": "customer", "text": text, "at": dt.datetime.now().isoformat(timespec="seconds")})
            self.outcome["answered"] = True
            await self.io.update(self.transcript, "thinking")
        return text

    def _absorb(self, u: dict) -> None:
        o = self.outcome
        o["paid"] = o["paid"] or u["paid"]
        o["utr"] = o["utr"] or u["utr"]
        o["promise_date"] = o["promise_date"] or u["promise_date"]
        o["dispute"] = o["dispute"] or u["dispute"]
        o["return_qty"] = o["return_qty"] or u["return_qty"]
        o["callback"] = o["callback"] or u["callback"]

    async def run(self) -> dict:
        await self.io.update(self.transcript, "ringing")
        await self.io.ring()
        contact = (self.party.get("contact") or self.party.get("name") or "").split()[0]
        business = self.business
        if self.lang == "hi":
            contact, business = hi_name(contact), hi_name(business)
        await self._say(self._l("greet", contact=contact, business=business))
        first = await self._hear()
        if not first:
            # no answer at all
            await self._say(self._l("noanswer"))
            self.outcome["callback"] = True
            return await self._done("no answer")
        due = dt.date.fromisoformat(self.inv["due_date"]) if self.inv.get("due_date") else self.today
        await self._say(self._l("ask", invoice=spoken_invoice(self.inv["number"], self.lang), amount=spoken_number(self.inv["outstanding"]), days=max(1, (self.today - due).days)))
        # the first answer might already contain everything ("yes, but I already paid…")
        u = understand(first, self.today)
        if u["understood"] and not u["callback"]:
            self._absorb(u)
        for turn in range(4):
            if not (self.outcome["paid"] or self.outcome["promise_date"] or self.outcome["dispute"] or self.outcome["callback"]) or turn > 0:
                reply = await self._hear()
                if not reply:
                    if turn == 0:
                        await self._say(self._l("unclear"))
                        continue
                    break
                u = understand(reply, self.today)
                if not u["understood"] and turn == 0:
                    await self._say(self._l("unclear"))
                    continue
                self._absorb(u)
            o = self.outcome
            if o["paid"] and not o["utr"]:
                await self._say(self._l("ask_utr"))
                reply = await self._hear()
                if reply:
                    self._absorb(understand(reply, self.today))
                if o["utr"]:
                    await self._say(self._l("got_utr"))
                break
            if o["paid"] and o["utr"]:
                await self._say(self._l("got_utr"))
                break
            if o["dispute"]:
                await self._say(self._l("dispute", qty=o["return_qty"]) if o["return_qty"] else self._l("dispute_noqty"))
                if not o["promise_date"]:
                    await self._say(self._l("ask_date"))
                    reply = await self._hear()
                    if reply:
                        self._absorb(understand(reply, self.today))
                if o["promise_date"]:
                    await self._say(self._l("promise", date=spoken_date(dt.date.fromisoformat(o["promise_date"]), self.lang)))
                break
            if o["promise_date"]:
                await self._say(self._l("promise", date=spoken_date(dt.date.fromisoformat(o["promise_date"]), self.lang)))
                break
            if o["callback"]:
                await self._say(self._l("callback"))
                break
        return await self._done("completed")

    async def _done(self, status: str) -> dict:
        await self._say(self._l("bye"))
        await self.io.update(self.transcript, "ended")
        self.outcome["status"] = status
        return self.outcome
