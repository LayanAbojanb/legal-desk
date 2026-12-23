"""Light Hebrew text processing for lexical search. No external models."""
import re
import unicodedata

FINAL_LETTERS = str.maketrans("ךםןףץ", "כמנפצ")
PREFIXES = "ושהבלמכ"
SUFFIXES = ("יות", "יים", "ית", "ים", "ות", "ה", "ת", "י")
TOKEN = re.compile(r"[א-ת]+|[a-z]+|\d+")

STOPWORDS = frozenset("""
    מה מהו מהי מהם מהן מי מתי איפה היכן איך כיצד כמה למה מדוע האם איזה איזו אילו אלו אלה אלא
    של את על עם אל עד כי אם או גם רק לא כן אין יש זה זו זאת הוא היא הם הן אני אתה את אתם אנחנו
    לי לו לה לך לנו להם שלי שלו שלה שלנו שלהם בין לפי לפני אחרי תוך בתוך תחת כל כלל מאוד יותר פחות
    היה הייתה היו יהיה תהיה יהיו להיות הנה כאן שם כבר עוד אז כך ככה כאשר כש אשר בגין לגבי בנוגע
    בקשה בבקשה תודה שלום אפשר ניתן יכול יכולה צריך צריכה רוצה להגיד תגיד לומר לדעת להסביר תסביר
    אומר אומרת כתוב כתובה נכתב מופיע קובע קובעת נקבע נקבעה מוגדר מוגדרת קבוע קבועה מידע שאלה
    תיק בתיק התיק לתיק מהתיק בו בה מן אותו אותה הזה הזאת הזו נכון חל חלה חלים חלות
""".split())

# Related words that a stem alone does not connect. General vocabulary, not test questions.
SYNONYM_GROUPS = (
    ("הסכם", "חוזה", "התקשרות"),
    ("סיום", "לסיים", "סיומו", "הפסקה", "להפסיק", "הופסק", "ביטול", "לבטל"),
    ("הודעה", "להודיע", "מודיעים", "התראה"),
    ("מוקדמת", "מראש"),
    ("תקופה", "זמן", "משך"),
    ("יום", "ימים", "ימי"),
    ("סודיות", "סודי", "חיסיון"),
    ("דין", "חוק"),
    ("סמכות", "שיפוט"),
    ("סעד", "תרופות", "סעדים"),
    ("פיצויים", "פיצוי"),
    ("השבה", "להשיב", "להחזיר", "מחזיר"),
)


def normalize(text: str) -> str:
    """Removes niqqud and quotes inside words, and collapses whitespace."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = re.sub(r"(?<=[א-ת])[\"'׳״’”](?=[א-ת])", "", text)
    return re.sub(r"\s+", " ", text).strip()


def stem(word: str) -> str:
    """Strips common suffixes and prefixes, always keeping at least three letters.

    Crude on purpose: documents and questions go through the same function, so what matters
    is that word forms meet each other, not that the result is a dictionary root.
    """
    if not ("א" <= word[0] <= "ת"):
        return word
    for suffix in SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[:-len(suffix)]
            break
    word = word.translate(FINAL_LETTERS)
    while len(word) > 3 and word[0] in PREFIXES:
        word = word[1:]
    return word


def words(text: str) -> list[str]:
    # A single letter is a detached prefix ("ש-90") or an initial, never a topic
    return [w for w in TOKEN.findall(normalize(text))
            if w not in STOPWORDS and (len(w) > 1 or w.isdigit())]


def tokenize(text: str) -> list[str]:
    return [stem(w) for w in words(text)]


SYNONYMS: dict[str, frozenset[str]] = {}
for _group in SYNONYM_GROUPS:
    _stems = frozenset(stem(w) for w in _group)
    for _s in _stems:
        SYNONYMS[_s] = SYNONYMS.get(_s, frozenset()) | _stems


def expand(term: str) -> frozenset[str]:
    return SYNONYMS.get(term, frozenset()) | {term}
