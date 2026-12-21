// Legal Desk – ממשק. עובד לפי חוזה ה-API בסעיף 6 של plan.md.
"use strict";

const $ = (id) => document.getElementById(id);

// יוצר אלמנט עם טקסט. textContent ולא innerHTML, כדי שטקסט מהמודל לא ירוץ כ-HTML.
function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

// ---------- תקשורת עם השרת ----------

async function callApi(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("אין חיבור לשרת. בדקו שהוא רץ ונסו שוב.");
  }
  // רק שרת הדמה שולח את הכותרת הזו
  if (response.headers.get("X-Mock")) $("mock-banner").hidden = false;
  if (!response.ok) throw new Error(`השרת החזיר שגיאה (${response.status}). נסו שוב.`);
  try {
    return await response.json();
  } catch {
    throw new Error("השרת החזיר תשובה בפורמט לא תקין.");
  }
}

async function loadCases() {
  const cases = await callApi("/api/cases"); // ["A-101", "B-202"]
  for (const id of cases) $("case").append(new Option(id, id));
}

function ask(body) {
  return callApi("/api/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// ---------- תצוגה ----------

// "2030-05-12T10:00:00" -> "12.05.2030, 10:00 (שעון ישראל)"
// קוראים את השעה ישר מהמחרוזת, כדי שאזור הזמן של הדפדפן לא יזיז אותה.
function formatMeeting(meeting) {
  if (meeting.status === "no_meeting_planned") return "אין פגישה מתוכננת";
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}:\d{2})/.exec(meeting.start || "");
  if (!m) return "המועד התקבל בפורמט לא מוכר";
  const zone = meeting.tz === "Asia/Jerusalem" ? "שעון ישראל" : meeting.tz;
  return `${m[3]}.${m[2]}.${m[1]}, ${m[4]} (${zone})`;
}

function whereIn(item) {
  const parts = [];
  if (item.section) parts.push(`סעיף ${item.section}`);
  if (item.page) parts.push(`עמוד ${item.page}`);
  return parts.length ? `, ${parts.join(", ")}` : "";
}

function renderSource(source) {
  const li = el("li");
  if (source.type === "public") {
    if (/^https?:\/\//.test(source.url || "")) {
      const a = el("a", source.name);
      a.href = source.url;
      a.target = "_blank";
      a.rel = "noopener";
      li.append(a);
    } else {
      li.append(source.name);
    }
    if (source.publisher) li.append(` (${source.publisher})`);
    if (source.section) li.append(`, קטע: ${source.section}`);
  } else if (source.type === "meeting_tool") {
    li.append(`מערכת הפגישות, כלי MCP: ${source.tool}`);
  } else {
    li.append(source.doc + whereIn(source));
  }
  return li;
}

function renderRetrieved(chunks) {
  const box = el("details");
  box.append(el("summary", `קטעים שנשלפו ונשלחו למודל (${chunks.length})`));
  const list = el("ul");
  for (const chunk of chunks) {
    const signed = chunk.signed === false ? " · לא חתום" : "";
    const li = el("li", `תיק ${chunk.case_id} · ${chunk.doc}${whereIn(chunk)}${signed}`);
    if (chunk.text) li.append(el("span", chunk.text, "chunk-text"));
    list.append(li);
  }
  box.append(list);
  return box;
}

function renderAnswer(request, data) {
  const card = el("article", "", data.found ? "answer" : "answer not-found");
  const scope = request.scope === "public" ? "מידע ציבורי" : "מסמכי התיק";
  const time = new Date().toLocaleTimeString("he-IL");
  card.append(el("h2", request.question));
  card.append(el("p", `תיק ${request.case_id} · ${scope} · נשאל ב-${time}`, "context"));

  if (!data.found) card.append(el("p", "אין מספיק מידע: לא נמצא מקור לתשובה", "notice"));
  card.append(el("p", data.answer, "text"));

  if (data.found && data.meeting) {
    card.append(el("h3", "הפגישה הבאה"), el("p", formatMeeting(data.meeting), "text"));
  }
  if (data.sources?.length) {
    const list = el("ul");
    for (const source of data.sources) list.append(renderSource(source));
    card.append(el("h3", "מקורות"), list);
  }
  // שדה אופציונלי: מוצג רק אם ה-Backend מחזיר retrieved (בדיקה 5)
  if (Array.isArray(data.retrieved)) card.append(renderRetrieved(data.retrieved));

  $("answers").prepend(card);
}

function showError(message) {
  $("error").textContent = message;
  $("error").hidden = !message;
}

// ---------- הפעלה ----------

$("ask-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const question = $("question").value.trim();
  if (!question) return showError("כתבו שאלה לפני השליחה.");

  const request = {
    case_id: $("case").value,
    scope: document.querySelector('input[name="scope"]:checked').value,
    question,
  };

  showError("");
  $("send").disabled = true;
  $("send").textContent = "מחפש תשובה…";
  try {
    renderAnswer(request, await ask(request));
  } catch (error) {
    showError(error.message);
  } finally {
    $("send").disabled = false;
    $("send").textContent = "שליחת שאלה";
  }
});

// Enter שולח, Shift+Enter יורד שורה
$("question").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    if (!$("send").disabled) $("ask-form").requestSubmit();
  }
});

loadCases().catch((error) => showError(error.message));
