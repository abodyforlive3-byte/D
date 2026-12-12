"""مخ البوت: يتعلم أزواج (كلام -> رد) ويختار أقرب رد. بدون أي API خارجي."""
import json
import random
import re
import sqlite3
from pathlib import Path

# إهانات خفيفة: إذا انقالت للبوت يرد عليها
INSULTS = {
    "غبي", "حمار", "كلب", "تبن", "انقلع", "سخيف", "اهبل", "دلخ", "ثور",
    "معفن", "خايس", "فاشل", "تافه", "ورع", "بثر", "نشبه", "مزعج", "اسكت",
    "انطم", "زق", "خبل", "مهبول",
}

# خطوط حمراء: ما يقولها البوت ولا يتعلمها أبد (أهل، دين، أصل، قذف)
# بحدود الكلمة، عشان ما تنمسك كلمات عادية مثل "السلامه" و "روبلوكس"
FORBIDDEN = re.compile(
    r"(?<!\S)(?:و|يا|ل|ب)?(?:(?:امك|امه|اختك|اخته|ابوك|ابوه|اهلك|عرضك|دينك|ربك)(?:م)?"
    r"|(?:يلعن|لعن|قحب|شرموط|منيوك|نيك)\S*"
    r"|(?:ال)?(?:زنا|كس|زب|عبد|بدوي|حضري|قبيلتك|رافضي))(?!\S)"
)

ROASTS = [
    "انطم بس، آخر واحد يتكلم أنت",
    "تخسي وتعقب",
    "كل تبن وأنت ساكت",
    "وش ذا الوجه اللي يتكلم",
    "روح العب بعيد يا ورع",
    "لا تخليني أفتح فمي عليك",
    "عقلك لسا يحمّل، اصبر عليه",
    "ما ألومك، النت عندك ضعيف ومخك أضعف",
    "احترم نفسك قبل لا أمسح فيك الشات",
    "كلامك مثل وجهك، ما له داعي",
]

# رد أقوى إذا أحد سب الأهل: يرد على الشخص نفسه، بدون ما يجيب طاري أهل أحد
HEAVY_ROASTS = [
    "يا قليل التربية، إذا خلص كلامك رحت للأهل؟ أنت المفلس الوحيد هنا",
    "واضح ما عندك رد فقمت تخبص، انقلع يا تافه",
    "هذا مستواك؟ كل تبن، حتى البوت أرجل منك",
    "لسانك وصخ وعقلك فاضي، روح تعلم الأدب وارجع",
]

OWNER_SOFT = [
    "سم طال عمرك، أنت تمون",
    "أفا، حقك علي يا معزبي",
    "على راسي يا كبير، اللي تقوله ماشي",
    "منك مقبولة يا راعي المحل",
]

# إذا ما عنده رد محفوظ: يرد على حسب نوع الكلام بدون ما يهبد معلومة
FALLBACKS = [
    (r"(^| )(ليش|ليه)( |$)", ["مدري والله، أنت وش رايك ليش؟", "سؤال قوي، ما عندي له سبب"]),
    (r"(^| )(وين|فين)( |$)", ["مدري وينه، دور عدل", "ما شفته والله"]),
    (r"(^| )متي( |$)", ["علمي علمك، ما عندي موعد", "الله أعلم متى"]),
    (r"(^| )(مين|منو)( |$)", ["مدري مين، أنت تعرفه؟", "ما أعرفه والله"]),
    (r"(^| )(كيف|شلون)( |$)", ["والله ما أعرف طريقتها، اسأل مجرب", "ما جربتها صراحة"]),
    (r"(^| )(كم|بكم)( |$)", ["ما عديتها والله", "ما عندي رقم أكيد"]),
    (r"(^| )(وش رايك|رايك)( |$)", ["صراحة؟ على كيفك", "أشوفها تمشي الحال، وأنت؟"]),
    (r"^(تبي|تبغي|تعرف|تقدر|ودك|هل)( |$)", ["على حسب، وش السالفة؟", "يمكن، قل وش عندك"]),
    (r"(^| )(ابي|ابغي|ودي|نبي)( |$)", ["الله يرزقك، وبعدين؟", "حلو، ووش مانعك؟"]),
    (r"^(وش|ايش)( |$)", ["ما عندي علم بهالشي", "مدري عنها، علمني أنت"]),
    (r"", ["إي، وبعدين؟", "كمل، أسمعك", "طيب وش صار؟", "جد؟ سولف أكثر"]),
]


def normalize(text: str) -> str:
    text = text.lower()
    text = re.sub(r"<[@#:a-z!&]*\d+>", " ", text)          # منشن وإيموجي
    text = re.sub(r"[\u064b-\u065f\u0640]", "", text)     # تشكيل وتطويل
    text = re.sub("[أإآ]", "ا", text).replace("ة", "ه").replace("ى", "ي")
    text = re.sub(r"(.)\1{2,}", r"\1", text)               # هههههه -> ه
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())


def is_forbidden(text: str) -> bool:
    return bool(FORBIDDEN.search(normalize(text) + " "))


def is_insult(text: str) -> bool:
    if FORBIDDEN.search(normalize(text) + " "):
        return True
    for word in normalize(text).split():
        if word.startswith("يا") and len(word) > 4:
            word = word[2:]
        if word in INSULTS:
            return True
    return False


# كلمات ما تغير معنى السؤال
FILLERS = {"يا", "هو", "هي", "الحين", "طيب", "بس", "والله", "انت", "يخوي", "اخوي",
           "بوت", "دردوف", "وش", "ايش", "و"}
SAME = {"كيفك": "شلونك", "اخبارك": "علومك", "هلو": "هلا", "مرحبا": "هلا", "ابغي": "ابي", "ابغا": "ابي"}


def _words(text: str) -> list[str]:
    words = []
    for w in text.split():
        if w in FILLERS:
            continue
        if w.startswith("ال") and len(w) > 4:
            w = w[2:]
        words.append(SAME.get(w, w))
    return words


def _grams(word: str) -> set:
    padded = f" {word} "
    return {padded[i:i + 3] for i in range(len(padded) - 2)}


def _same_word(a: str, b: str) -> bool:
    if a == b:
        return True
    if min(len(a), len(b)) < 4:
        return False
    x, y = _grams(a), _grams(b)
    return 2 * len(x & y) / (len(x) + len(y)) >= 0.7


def _similarity(a: list, b: list) -> float:
    """كل كلمات الجملة الأقصر لازم تكون موجودة في الثانية."""
    short, long = sorted((list(a), list(b)), key=len)
    if not short:
        return 0.0
    for word in short:
        match = next((w for w in long if _same_word(word, w)), None)
        if match is None:
            return 0.0
        long.remove(match)
    return len(short) / (len(short) + len(long))


class Brain:
    # كل ما كان المصدر أقل ثقة، لازم التشابه يكون أعلى
    THRESHOLD = {"owner": 0.66, "me": 0.75, "seed": 0.66, "auto": 1.0, "groq": 1.0}
    BONUS = {"owner": 0.05, "me": 0.03, "seed": 0.0, "auto": -0.03, "groq": 0.02}
    MAX_AUTO = 20000

    def __init__(self, db_path="brain.db", seed_path=None):
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(db_path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS pairs("
            "id INTEGER PRIMARY KEY, q TEXT, a TEXT, source TEXT, UNIQUE(q, a))"
        )
        self.db.execute("CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS talk(text TEXT PRIMARY KEY)")
        self.db.commit()
        self.chain = {}
        self.sentences = 0
        for (line,) in self.db.execute("SELECT text FROM talk"):
            self._feed(line)
        if seed_path and not self.get("seeded3"):
            for q, answers in json.loads(Path(seed_path).read_text(encoding="utf-8")).items():
                for a in answers:
                    self.learn(q, a, "seed")
            self.set("seeded3", "1")
        self._load()
        basics = Path(__file__).with_name("basics.txt")
        if basics.exists() and not self.get("basics1"):
            self.import_lines(basics.read_text(encoding="utf-8").splitlines(), "seed")
            self.set("basics1", "1")

    def _load(self):
        self.cache = {
            row[0]: (row[1], row[2], row[3], _words(row[1]))
            for row in self.db.execute("SELECT id, q, a, source FROM pairs")
        }

    def get(self, key, default=None):
        row = self.db.execute("SELECT v FROM settings WHERE k=?", (key,)).fetchone()
        return row[0] if row else default

    def set(self, key, value):
        self.db.execute("INSERT OR REPLACE INTO settings VALUES(?, ?)", (key, value))
        self.db.commit()

    def learn(self, question: str, answer: str, source="owner") -> bool:
        q, a = normalize(question), answer.strip()
        if not q or not a or len(q) > 200 or len(a) > 300:
            return False
        if is_forbidden(a) or "@everyone" in a or "@here" in a:
            return False
        if source in ("auto", "me", "groq"):
            if is_forbidden(question) or re.search(r"https?://|<[@#]|\d{6,}", question + a):
                return False
            count = self.db.execute("SELECT COUNT(*) FROM pairs WHERE source=?", (source,)).fetchone()[0]
            if count >= self.MAX_AUTO:
                return False
        if source == "owner":
            # تعليم المالك يلغي أي رد قديم لنفس الكلام
            self.db.execute("DELETE FROM pairs WHERE q=? AND source!='owner'", (q,))
        cur = self.db.execute("INSERT OR IGNORE INTO pairs(q, a, source) VALUES(?,?,?)", (q, a, source))
        self.db.commit()
        if source == "owner":
            self._load()
        elif cur.rowcount and hasattr(self, "cache"):
            self.cache[cur.lastrowid] = (q, a, source, _words(q))
        return True

    def _feed(self, line: str):
        words = ["^", "^", *line.split(), "$"]
        for a, b, c in zip(words, words[1:], words[2:]):
            self.chain.setdefault((a, b), []).append(c)
            self.chain.setdefault(b, []).append(c)
        self.sentences += 1

    def listen(self, line: str) -> bool:
        """يحفظ جملة من كلام المالك عشان يركب على أسلوبه."""
        line = " ".join(line.split())
        if (not 2 <= len(line.split()) <= 40 or is_forbidden(line)
                or re.search(r"https?://|<[@#]|@everyone|@here|\d{6,}", line)):
            return False
        cur = self.db.execute("INSERT OR IGNORE INTO talk VALUES(?)", (line,))
        self.db.commit()
        if cur.rowcount:
            self._feed(line)
        return bool(cur.rowcount)

    def compose(self, prompt: str):
        """يركب جملة جديدة من الكلمات اللي تعلمها."""
        if self.sentences < 10:
            return None
        known = [w for w in prompt.split() if w in self.chain]
        for _ in range(20):
            words = [random.choice(known)] if known and random.random() < 0.6 else []
            prev = ("^", words[-1] if words else "^")
            while len(words) < 20:
                options = self.chain.get(prev) or self.chain.get(prev[1])
                word = random.choice(options) if options else "$"
                if word == "$":
                    break
                words.append(word)
                prev = (prev[1], word)
            sentence = " ".join(words)
            if len(words) >= 3 and not is_forbidden(sentence):
                return sentence
        return None

    def taught(self, text: str):
        """رد علمه المالك (له الأولوية على Groq)."""
        found = self._best(text, ("owner", "me"))
        return (found[1], found[0]) if found else None

    def remember(self, question: str, answer: str):
        """يتعلم من رد Groq، ويرجع رقم المعلومة."""
        if len(normalize(question).split()) < 2 or not self.learn(question, answer, "groq"):
            return None
        row = self.db.execute("SELECT id FROM pairs WHERE q=? AND a=?",
                              (normalize(question), answer.strip())).fetchone()
        return row[0] if row else None

    def import_lines(self, lines, source="owner") -> int:
        """يحفظ سطور "كلام = رد" دفعة وحدة."""
        rows = []
        for line in lines:
            q, sep, a = line.partition("=")
            q, a = normalize(q), a.strip()
            if (sep and q and a and len(q) <= 200 and len(a) <= 300 and not is_forbidden(a)
                    and "@everyone" not in a and "@here" not in a):
                rows.append((q, a, source))
        before = self.db.total_changes
        with self.db:
            self.db.executemany("INSERT OR IGNORE INTO pairs(q, a, source) VALUES(?,?,?)", rows)
        added = self.db.total_changes - before
        self._load()
        return added

    def forget(self, question: str) -> int:
        cur = self.db.execute("DELETE FROM pairs WHERE q=?", (normalize(question),))
        self.db.commit()
        self._load()
        return cur.rowcount

    def forget_id(self, pair_id: int):
        self.db.execute("DELETE FROM pairs WHERE id=?", (pair_id,))
        self.db.commit()
        self.cache.pop(pair_id, None)

    def forget_auto(self) -> int:
        cur = self.db.execute("DELETE FROM pairs WHERE source IN ('auto', 'me', 'groq')")
        self.db.commit()
        self._load()
        return cur.rowcount

    def stats(self) -> dict:
        return dict(self.db.execute("SELECT source, COUNT(*) FROM pairs GROUP BY source"))

    def _best(self, text: str, sources=None):
        q = normalize(text)
        words = _words(q)
        best, best_score = [], 0.0
        for pid, (pq, a, source, pwords) in self.cache.items():
            if sources and source not in sources:
                continue
            score = 1.0 if pq == q else _similarity(words, pwords)
            if score < self.THRESHOLD[source]:
                continue
            score += self.BONUS[source]
            if score > best_score + 1e-9:
                best, best_score = [(pid, a)], score
            elif abs(score - best_score) <= 1e-9:
                best.append((pid, a))
        return random.choice(best) if best else None

    def knows(self, text: str) -> bool:
        return self._best(text) is not None

    def reply(self, text: str, is_owner=False):
        """يرجع (الرد، رقم المعلومة أو None)."""
        q = normalize(text)
        if re.match(r"^(قول|قل) (عمك|عمي|عمنا)$", q) :
            return ("عمك وتاج راسك طال عمرك" if is_owner else "تخسي"), None
        if not is_owner and FORBIDDEN.search(q + " "):
            return random.choice(HEAVY_ROASTS), None
        if is_insult(text):
            return random.choice(OWNER_SOFT if is_owner else ROASTS), None
        found = self._best(text)
        if found:
            return found[1], found[0]
        if re.match(r"^(قول|قل) ", q):
            return ("سم طال عمرك" if is_owner else "تخسي"), None
        composed = self.compose(q) if re.search(r"سالفه|الف|سولف", q) else None
        if composed:
            return composed, None
        answers = next(a for pattern, a in FALLBACKS if re.search(pattern, q))
        answer = random.choice([a for a in answers if a != getattr(self, "last", None)])
        self.last = answer
        return (answer + " طال عمرك" if is_owner and not answer.endswith("؟") else answer), None
