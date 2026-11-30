"""Understanding what a customer says on a collections call (Hindi, Hinglish or English).

Rules first (fast, predictable), so the outcome of a call is reliable:
  paid (+ UTR / reference number), promise to pay (+ date), dispute / goods returned (+ quantity),
  call back later, wrong person.
"""
from __future__ import annotations

import datetime as dt
import re

DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

NUMBER_WORDS = {
    # English
    "zero": 0, "oh": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30,
    # Hinglish
    "shunya": 0, "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "chhah": 6, "che": 6,
    "saat": 7, "sat": 7, "aath": 8, "ath": 8, "nau": 9, "das": 10, "gyarah": 11, "barah": 12, "terah": 13, "chaudah": 14,
    "pandrah": 15, "solah": 16, "satrah": 17, "atharah": 18, "unnis": 19, "bees": 20, "pachchis": 25, "tees": 30,
    # Devanagari
    "शून्य": 0, "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "छः": 6, "छे": 6, "सात": 7, "आठ": 8,
    "नौ": 9, "दस": 10, "ग्यारह": 11, "बारह": 12, "तेरह": 13, "चौदह": 14, "पंद्रह": 15, "पन्द्रह": 15, "सोलह": 16, "सत्रह": 17,
    "अठारह": 18, "उन्नीस": 19, "बीस": 20, "पच्चीस": 25, "तीस": 30,
}
# words that are also ordinary words in sentences: only treated as digits inside digit runs
_AMBIGUOUS = {"do", "sat", "che", "oh", "ek"}


def normalize(text: str) -> str:
    t = (text or "").translate(DEVANAGARI_DIGITS).lower()
    t = t.replace("ँ", "ं")
    return re.sub(r"\s+", " ", t).strip()


def digits_from_speech(text: str) -> str:
    """'4 3 2 1 9 8', 'four three two', 'चार तीन दो', '432-198' → '432198'. Longest run wins."""
    t = normalize(text)
    tokens = re.findall(r"\d+|[a-z]+|[ऀ-ॿ]+", t)
    runs, cur = [], ""
    for tok in tokens:
        if tok.isdigit():
            cur += tok
        elif tok in NUMBER_WORDS and NUMBER_WORDS[tok] < 10 and (tok not in _AMBIGUOUS or cur):
            cur += str(NUMBER_WORDS[tok])
        elif tok in ("double", "डबल") :
            cur += "D"
        else:
            if cur:
                runs.append(cur)
            cur = ""
    if cur:
        runs.append(cur)
    out = []
    for r in runs:
        r = re.sub(r"D(\d)", lambda m: m.group(1) * 2, r).replace("D", "")
        out.append(r)
    return max(out, key=len) if out else ""


PAID = re.compile(r"(bhej\s*(diya|di|diye)|kar\s*(diya|di|diye)|de\s*(diya|di)|transfer|already paid|\bpaid\b|payment (ho|kar) (gaya|gayi|chuka|diya)|jama kar|"
                  r"भेज\s*(दिया|दी|दिए)|कर\s*(दिया|दी|दिए)|दे\s*(दिया|दी)|ट्रांसफर|पेमेंट\s*(हो|कर)\s*(गया|गई|चुका|दिया)|जमा\s*कर|भुगतान\s*(कर|हो)\s*(दिया|गया|चुका))", re.I)
FUTURE_PAY = re.compile(r"(de\s*dunga|de\s*denge|kar\s*dunga|kar\s*denge|bhej\s*dunga|bhej\s*denge|will pay|i'?ll pay|pay (by|on|before)|"
                        r"दे\s*दूंगा|दे\s*दूँगा|दे\s*देंगे|कर\s*दूंगा|कर\s*दूँगा|कर\s*देंगे|भेज\s*दूंगा|भेज\s*देंगे|दे\s*दूगा)", re.I)
DISPUTE = re.compile(r"(wapas|vapas|return|kharab|defect|damage|toot|tut|galat|wrong|short|kam aaya|"
                     r"वापस|लौटा|ख़राब|खराब|टूट|गलत|ग़लत|कम\s*आया|डैमेज|डिफेक्ट)", re.I)
QTY = re.compile(r"(\d+)\s*(piece|pieces|pcs|pc|pis|nag|pipe|pipes|item|items|पीस|नग|पाइप)", re.I)
CALLBACK = re.compile(r"(baad me|baad mein|busy|meeting|call back|abhi nahi|shaam ko|thodi der|बाद में|अभी नहीं|शाम को|मीटिंग|बिज़ी|बिजी|थोड़ी देर)", re.I)
WRONG = re.compile(r"(wrong number|galat number|koi .* nahi|गलत नंबर|यहाँ कोई)", re.I)

WEEKDAYS = {
    "monday": 0, "somvar": 0, "सोमवार": 0, "tuesday": 1, "mangalvar": 1, "मंगलवार": 1, "wednesday": 2, "budhvar": 2, "बुधवार": 2,
    "thursday": 3, "guruvar": 3, "गुरुवार": 3, "friday": 4, "shukravar": 4, "शुक्रवार": 4, "saturday": 5, "shanivar": 5, "शनिवार": 5,
    "sunday": 6, "ravivar": 6, "रविवार": 6, "itvar": 6, "इतवार": 6,
}
MONTH_WORDS = {"november": 11, "नवंबर": 11, "nov": 11, "december": 12, "दिसंबर": 12, "dec": 12, "october": 10, "अक्टूबर": 10, "january": 1, "जनवरी": 1}


def _replace_number_words(t: str) -> str:
    def rep(m: re.Match) -> str:
        w = m.group(0)
        return str(NUMBER_WORDS[w]) if w in NUMBER_WORDS and w not in _AMBIGUOUS else w

    return re.sub(r"[a-z]+|[ऀ-ॿ]+", rep, t)


def _w(*words: str) -> str:
    """Whole-word pattern that also works for Devanagari (\b doesn't)."""
    alts = "|".join(words)
    return rf"(?<![a-z\u0900-\u097F])(?:{alts})(?![a-z\u0900-\u097F])"


def parse_date(text: str, today: dt.date, past: bool = False) -> dt.date | None:
    """Dates people say on the phone: kal, parso, 3 tarikh, 15 November, agle hafte, Monday, 2 din mein."""
    t = _replace_number_words(normalize(text))
    explicit = re.search(r"\d{1,2}\s*(tarikh|tareekh|tarik|date|th|st|nd|rd|तारीख|तारीख़)|(" + "|".join(MONTH_WORDS) + r")", t)
    if not explicit:
        if re.search(_w("aaj", "today", "आज"), t):
            return today
        if re.search(_w("parso", "parson", "परसों"), t):
            return today + dt.timedelta(days=-2 if past else 2)
        if re.search(_w("kal", "tomorrow", "कल"), t):
            return today + dt.timedelta(days=-1 if past else 1)
    m = re.search(r"(\d+)\s*(din|days?|दिन)", t)
    if m:
        return today + dt.timedelta(days=int(m.group(1)) * (-1 if past else 1))
    if re.search(r"agle hafte|next week|अगले हफ्ते|अगले हफ़्ते|अगले सप्ताह", t):
        return today + dt.timedelta(days=7)
    m = re.search(r"\b(\d{1,2})\s*(tarikh|tareekh|tarik|date|th|st|nd|rd|तारीख|तारीख़)?\s*(?:ko\s*|को\s*)?(" + "|".join(MONTH_WORDS) + r")?", t)
    while m:
        day = int(m.group(1))
        if (m.group(2) or m.group(3)) and 1 <= day <= 31:
            month = MONTH_WORDS.get(m.group(3) or "", 0)
            y, mo = today.year, month or today.month
            try:
                d = dt.date(y, mo, day)
            except ValueError:
                return None
            if not month and not past and d < today:  # "5 tarikh" after the 5th → next month
                mo = mo % 12 + 1
                y = y + (1 if mo == 1 else 0)
                d = dt.date(y, mo, min(day, 28))
            return d
        m = re.search(r"\b(\d{1,2})\s*(tarikh|tareekh|tarik|date|th|st|nd|rd|तारीख|तारीख़)\s*(?:ko\s*|को\s*)?(" + "|".join(MONTH_WORDS) + r")?", t[m.end():])
        if m is None:
            break
    for w, idx in WEEKDAYS.items():
        if re.search(_w(w), t):
            ahead = (idx - today.weekday()) % 7 or 7
            return today + dt.timedelta(days=ahead)
    return None


def understand(text: str, today: dt.date) -> dict:
    t = normalize(text)
    paid = bool(PAID.search(t)) and not FUTURE_PAY.search(t)
    if paid and re.search(r"(wapas|vapas|return|वापस|लौटा)\W*\w*\W*(bhej|kar|de|भेज|कर|दे)", t) and not re.search(r"(utr|upi|neft|rtgs|यूपीआई|यूटीआर|payment|पेमेंट|paisa|पैसा)", t):
        paid = False  # "maal wapas bhej diya" = goods were sent back, not money
    dispute = bool(DISPUTE.search(t))
    qty_m = QTY.search(_replace_number_words(t))
    digits = digits_from_speech(t)
    utr = digits if len(digits) >= 8 else ""
    date = parse_date(t, today, past=paid and not FUTURE_PAY.search(t))
    promise = bool(FUTURE_PAY.search(t)) or (date is not None and not paid)
    return {
        "text": text,
        "paid": paid,
        "utr": utr,
        "paid_on": date.isoformat() if paid and date else None,
        "promise": promise and not (paid and not dispute),
        "promise_date": date.isoformat() if date and promise else None,
        "dispute": dispute,
        "return_qty": int(qty_m.group(1)) if qty_m and dispute else None,
        "callback": bool(CALLBACK.search(t)) and not (paid or promise or dispute),
        "wrong_person": bool(WRONG.search(t)),
        "understood": paid or promise or dispute or bool(CALLBACK.search(t)) or bool(WRONG.search(t)) or bool(utr),
    }
