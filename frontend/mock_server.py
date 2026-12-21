"""שרת דמה לפיתוח ה-Frontend עד שה-Backend מוכן. ספריות מובנות בלבד.

הרצה מתיקיית ה-repo:  python3 frontend/mock_server.py
ואז לפתוח:           http://localhost:8000

התשובות קבועות מראש לפי חוזה ה-API (plan.md, סעיף 6). אין כאן RAG, MCP או מודל.
"""
import json
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
MEETINGS_FILE = HERE.parent / "mcp_server" / "meetings.json"
DEFAULT_MEETINGS = {
    "A-101": {"start": "2030-05-12T10:00:00", "tz": "Asia/Jerusalem"},
    "B-202": None,
}
NOTICE = {
    "A-101": {"days": 45, "doc": "נספח תיקון להסכם השירותים", "section": "2", "page": 1},
    "B-202": {"days": 90, "doc": "הסכם שירותים נפרד", "section": "4", "page": 1},
}


def get_meeting(case_id):
    # נקרא מחדש בכל שאלה, כמו הכלי האמיתי
    meetings = DEFAULT_MEETINGS
    if MEETINGS_FILE.exists():
        meetings = json.loads(MEETINGS_FILE.read_text(encoding="utf-8"))
    meeting = meetings.get(case_id)
    return {"status": "scheduled", **meeting} if meeting else {"status": "no_meeting_planned"}


def not_found(text):
    return {"answer": text, "found": False, "sources": [], "meeting": None, "retrieved": []}


def answer(case_id, scope, question):
    if scope == "public":
        if "יסודית" not in question:
            return not_found("אין מספיק מידע.")
        section = "הפרה יסודית"
        text = ("הפרה יסודית היא הפרה שאדם סביר לא היה מתקשר בחוזה אילו צפה אותה מראש, "
                "או הפרה שהוגדרה כיסודית בחוזה.")
        name = "כל-זכות – חוק החוזים (תרופות בשל הפרת חוזה)"
        url = ("https://www.kolzchut.org.il/he/%D7%97%D7%95%D7%A7_%D7%94%D7%97%D7%95%D7%96%D7%99%D7%9D_"
               "(%D7%AA%D7%A8%D7%95%D7%A4%D7%95%D7%AA_%D7%91%D7%A9%D7%9C_%D7%94%D7%A4%D7%A8%D7%AA_"
               "%D7%97%D7%95%D7%96%D7%94)")
        return {
            "answer": text, "found": True, "meeting": None,
            "sources": [{"type": "public", "name": name, "publisher": "כל-זכות",
                         "url": url, "section": section}],
            "retrieved": [{"case_id": "A-101", "doc": name, "section": section, "text": text}],
        }

    if "הודעה" not in question:
        return not_found("לא נמצא מידע מספיק.")

    notice, meeting = NOTICE[case_id], get_meeting(case_id)
    where = {key: notice[key] for key in ("doc", "section", "page")}
    text = (f"תקופת ההודעה המוקדמת היא {notice['days']} יום "
            f"({notice['doc']}, סעיף {notice['section']}, עמוד {notice['page']}).")
    sources = [{"type": "case_doc", **where}]
    if "פגישה" in question:
        sources.append({"type": "meeting_tool", "tool": "get_next_meeting"})
        if meeting["status"] == "scheduled":
            date, time = meeting["start"].split("T")
            day = ".".join(reversed(date.split("-")))
            text += f" הפגישה הבאה נקבעה ל-{day} בשעה {time[:5]}, שעון ישראל."
        else:
            text += " אין פגישה מתוכננת בתיק."
    return {
        "answer": text, "found": True, "sources": sources, "meeting": meeting,
        "retrieved": [{"case_id": case_id, **where, "signed": True,
                       "text": f"תקופת ההודעה המוקדמת היא {notice['days']} יום."}],
    }


class Handler(SimpleHTTPRequestHandler):
    def send_json(self, status, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Mock", "1")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/cases":
            self.send_json(200, list(NOTICE))
        else:
            super().do_GET()

    def do_POST(self):
        if self.path != "/api/ask":
            return self.send_json(404, {"detail": "not found"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            case_id, scope, question = body["case_id"], body["scope"], body["question"]
        except (ValueError, KeyError, TypeError):
            return self.send_json(422, {"detail": "bad request"})
        if case_id not in NOTICE or scope not in ("case", "public"):
            return self.send_json(404, {"detail": "unknown case or scope"})
        self.send_json(200, answer(case_id, scope, question))


if __name__ == "__main__":
    print("שרת דמה: http://localhost:8000  (עצירה: Ctrl+C)")
    try:
        ThreadingHTTPServer(("127.0.0.1", 8000), partial(Handler, directory=str(HERE))).serve_forever()
    except KeyboardInterrupt:
        pass
