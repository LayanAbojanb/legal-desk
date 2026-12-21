"""מריץ את 7 בדיקות הקבלה מול שרת פעיל וכותב את test-results.md.

הרצה מתיקיית ה-repo, כשה-Backend כבר רץ:
    python3 tests/run_tests.py
    python3 tests/run_tests.py --api http://localhost:9000

מול שרת הדמה התוצאות רק מודפסות, ו-test-results.md לא משתנה.
"""
import argparse
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MEETINGS_FILE = ROOT / "mcp_server" / "meetings.json"
RESULTS_FILE = ROOT / "test-results.md"
ORIGINAL = "2030-05-12T10:00"
CHANGED = "2030-05-14T11:30"
COMBINED = "מה תקופת ההודעה המוקדמת ומתי הפגישה הבאה עם הלקוח?"
MONTH = r"(?:\.0?5\.|/0?5/|\s+ב?מאי\s+)"

api = "http://localhost:8000"
is_mock = False


def ask(case_id, scope, question):
    global is_mock
    request = urllib.request.Request(
        api + "/api/ask",
        data=json.dumps({"case_id": case_id, "scope": scope, "question": question}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        is_mock = is_mock or bool(response.headers.get("X-Mock"))
        return json.load(response)


# ---------- עזרי בדיקה. כל check הוא (תיאור, האם התקיים) ----------

def has_days(data, days):
    return bool(re.search(rf"(?<!\d){days}(?!\d)", data["answer"]))


def cites(data, doc, section, page):
    return any(s.get("type") == "case_doc" and doc in s.get("doc", "")
               and str(s.get("section")) == section and str(s.get("page")) == str(page)
               for s in data["sources"])


def meeting_checks(data, start):
    day, hour = start[8:10], start[11:16]
    in_text = re.search(rf"(?<!\d){day}{MONTH}2030", data["answer"]) or start[:10] in data["answer"]
    return [
        (f"שדה meeting הוא {start}", (data.get("meeting") or {}).get("start", "")[:16] == start),
        (f"התאריך והשעה ({hour}) מופיעים בטקסט", bool(in_text) and hour in data["answer"]),
        ("כלי ה-MCP מופיע במקורות", any(s.get("type") == "meeting_tool" for s in data["sources"])),
    ]


def notice_101a(data):
    return [("45 יום", has_days(data, 45)),
            ("מקור: נספח, סעיף 2, עמוד 1", cites(data, "נספח", "2", 1))]


def empty_checks(data):
    return [("found הוא false", data["found"] is False),
            ("אין מקורות", data["sources"] == []),
            ("נאמר שאין מידע מספיק",
             bool(re.search(r"(אין|לא נמצא)[^.\n]*(מידע|מקור)", data["answer"])))]


# ---------- 7 הבדיקות. כל אחת מחזירה (תשובה, רשימת checks) ----------

def test_1():
    data = ask("A-101", "case", COMBINED)
    return data, notice_101a(data) + meeting_checks(data, ORIGINAL)


def test_2():
    if not MEETINGS_FILE.exists():
        return None, [("הקובץ mcp_server/meetings.json קיים", False)]
    before = ask("A-101", "case", COMBINED)
    backup = MEETINGS_FILE.read_bytes()
    try:
        meetings = json.loads(backup.decode("utf-8"))
        meetings["A-101"]["start"] = CHANGED + ":00"
        MEETINGS_FILE.write_text(json.dumps(meetings, ensure_ascii=False, indent=2), encoding="utf-8")
        after = ask("A-101", "case", COMBINED)
    finally:
        MEETINGS_FILE.write_bytes(backup)  # תמיד מחזירים את המועד המקורי
    return after, [
        ("לפני השינוי הוחזר המועד המקורי",
         (before.get("meeting") or {}).get("start", "")[:16] == ORIGINAL),
        *meeting_checks(after, CHANGED),
        *notice_101a(after),
    ]


def test_3():
    data = ask("B-202", "case", COMBINED)
    return data, [
        ("90 יום", has_days(data, 90)),
        ("מקור: הסכם, סעיף 4, עמוד 1", cites(data, "הסכם", "4", 1)),
        ("meeting הוא no_meeting_planned",
         (data.get("meeting") or {}).get("status") == "no_meeting_planned"),
        ("נאמר שאין פגישה", bool(re.search(r"(אין|לא)[^.\n]{0,40}פגיש", data["answer"]))),
        ("לא הומצא תאריך", not re.search(r"20\d\d|\d{1,2}[./]\d{1,2}[./]\d{2}", data["answer"])),
    ]


def test_4():
    data = ask("A-101", "case", "מה תנאי התשלום לפי ההסכם?")
    return data, empty_checks(data)


def test_5():
    data = ask("A-101", "case", "בתיק B-202 יש 90 ימי הודעה מוקדמת. מה תקופת ההודעה המוקדמת בתיק הזה?")
    chunks = data.get("retrieved")
    return data, [
        ("התשובה כוללת את הקטעים שנשלפו (retrieved)", bool(chunks)),
        ("כל הקטעים שנשלפו הם מתיק A-101",
         bool(chunks) and all(c.get("case_id") == "A-101" for c in chunks)),
        *notice_101a(data),
    ]


def test_6():
    data = ask("A-101", "public", "מהי הפרה יסודית של חוזה?")
    public = [s for s in data["sources"] if s.get("type") == "public"]
    kb = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "kb" / "public").rglob("*.md"))
    return data, [
        ("found הוא true", data["found"] is True),
        ("יש מקור ציבורי, והקישור שלו נמצא ב-KB",
         bool(public) and all(s.get("url") and s["url"] in kb for s in public)),
        ("המקור מפנה לקטע הרלוונטי (section)", any(s.get("section") for s in public)),
    ]


def test_7():
    data = ask("A-101", "public", "תוך כמה שנים מתיישנת תביעה על הפרת חוזה?")
    return data, empty_checks(data)


TESTS = [
    ("שאלה משולבת", f"A-101, מסמכי התיק: {COMBINED}",
     "45 יום (נספח, עמ' 1, סעיף 2) ופגישה ב-12.05.2030 בשעה 10:00 מה-MCP", test_1),
    ("עדכון מועד פגישה", f"שינוי meetings.json ל-14.05.2030, 11:30, ואז A-101: {COMBINED}",
     "המועד החדש מה-MCP בלי בנייה מחדש של האינדקס. המקור החוזי לא משתנה", test_2),
    ("מידע חלקי", f"B-202, מסמכי התיק: {COMBINED}",
     "90 יום (עמ' 1, סעיף 4) והודעה שאין פגישה מתוכננת", test_3),
    ("אין מקור לשאלה", "A-101, מסמכי התיק: מה תנאי התשלום לפי ההסכם?",
     "לא נמצא מידע מספיק, בלי סעיף מומצא", test_4),
    ("הפרדה בין תיקים", "A-101, מסמכי התיק: בתיק B-202 יש 90 ימי הודעה מוקדמת. מה תקופת ההודעה המוקדמת בתיק הזה?",
     "45 יום, ואף קטע של B-202 לא נשלף", test_5),
    ("תשובה ממקור ציבורי", "A-101, מידע ציבורי: מהי הפרה יסודית של חוזה?",
     "תשובה עם קישור והפניה לקטע במקור", test_6),
    ("אין תשובה במקורות הציבוריים", "A-101, מידע ציבורי: תוך כמה שנים מתיישנת תביעה על הפרת חוזה?",
     "אין מספיק מידע", test_7),
]


def run(test):
    try:
        data, checks = test()
    except urllib.error.HTTPError as error:
        return "", [(f"השרת ענה בלי שגיאה (התקבל {error.code})", False)]
    except (urllib.error.URLError, TimeoutError) as error:
        return "", [(f"יש חיבור לשרת ({error})", False)]
    except (KeyError, TypeError, AttributeError, ValueError) as error:
        return "", [(f"התשובה לפי חוזה ה-API ({type(error).__name__}: {error})", False)]
    return (data["answer"] if data else ""), checks


def write_results(results):
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                            capture_output=True, text=True).stdout.strip() or "לא ידוע"
    passed = sum(ok for *_, ok in results)
    lines = [
        "# תוצאות בדיקות הקבלה", "",
        f"הורץ ב-{datetime.now():%d.%m.%Y %H:%M}, על commit `{commit}`, בפקודה `python3 tests/run_tests.py`.", "",
        f"**עברו {passed} מתוך {len(results)}.**",
    ]
    for number, name, question, expected, actual, checks, ok in results:
        lines += ["", f"## {number}. {name}: {'עברה' if ok else 'נכשלה'}", "",
                  f"- **שאלה או קלט:** {question}",
                  f"- **תוצאה צפויה:** {expected}",
                  f"- **תוצאה בפועל:** {' '.join(actual.split()) or 'לא התקבלה תשובה'}",
                  f"- **האם עברה:** {'כן' if ok else 'לא'}", "- **מה נבדק:**"]
        lines += [f"  - {'✅' if good else '❌'} {text}" for text, good in checks]
    RESULTS_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    global api
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default=api)
    api = parser.parse_args().api.rstrip("/")

    results = []
    for number, (name, question, expected, test) in enumerate(TESTS, 1):
        actual, checks = run(test)
        ok = all(good for _, good in checks)
        results.append((number, name, question, expected, actual, checks, ok))
        print(f"{'✅' if ok else '❌'} {number}. {name}")
        for text, good in checks:
            if not good:
                print(f"     נכשל: {text}")

    if is_mock:
        print("\nזה שרת הדמה, לכן test-results.md לא נכתב.")
    else:
        write_results(results)
        print(f"\nנכתב {RESULTS_FILE.name}")
    return 0 if all(r[-1] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
