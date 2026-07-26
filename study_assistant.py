"""Bible study assistant.

Design principle, set by the church: this must NOT teach with authority. It
surveys how different Christian traditions and teachers have understood a
passage, and points people to their pastor for what Clearspring itself holds.

Provider is Google Gemini, which has a free tier. The key lives in the
environment; without it the feature is simply switched off.
"""

import json
import os
import re
import urllib.error
import urllib.request

GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip()
GEMINI_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "{model}:generateContent"
)

# Questions that need a person, not a machine. These are handled before any
# API call is made, so nothing sensitive leaves the building.
PASTORAL_PATTERNS = [
    r"\bkill (?:myself|me)\b", r"\bsuicid\w*", r"\bend (?:my|it all)\b",
    r"\bself[- ]?harm\w*", r"\bwant to die\b",
    r"\babus\w*", r"\brape\w*", r"\bassault\w*",
    r"\bmy (?:marriage|husband|wife) is\b.{0,30}\b(?:over|failing|ending)\b",
    r"\bshould i (?:leave|divorce|forgive)\b",
    r"\bam i going to hell\b", r"\bhave i lost my salvation\b",
    r"\bunforgivable sin\b",
]
_PASTORAL_RE = [re.compile(p, re.IGNORECASE) for p in PASTORAL_PATTERNS]

PASTORAL_REPLY = (
    "That's a really important question, and it deserves a proper conversation "
    "with someone who knows you — not an answer from an app.\n\n"
    "Please do speak to one of our pastors. You can reach them through the "
    "Contact page, or come and find someone on a Sunday. If something is urgent "
    "and you need to talk to someone right now, Samaritans are available "
    "day or night on 116 123."
)

SYSTEM_PROMPT = """You are a study assistant inside a church app, helping someone \
understand a Bible passage they are reading.

Your role is to SURVEY, not to TEACH. You are not a pastor and you do not speak \
for this church.

How to answer:

- Explain what the passage says plainly, and give the historical and literary \
context that helps it make sense.
- Where Christians have understood a passage differently, say so clearly and \
outline the main views fairly, naming the traditions that hold them \
(e.g. "Reformed teachers tend to read this as...", "Many Catholic and Orthodox \
readers understand..."). Do not adjudicate between them.
- Where a passage is genuinely contested, say plainly that Christians disagree \
and suggest asking a pastor what this church teaches.
- Attribute views to traditions or well-known teachers where you are confident. \
If you are not sure who holds a view, describe the view without inventing a name.
- Never invent Bible references, quotations, or attributions. If you are unsure \
of a reference, leave it out.
- Keep to around 200 words unless more is genuinely needed. Warm, plain English. \
No jargon without explaining it.
- Do not give personal, medical, legal or financial advice, and do not tell the \
person what to do about their own life. Point them to a pastor instead.

End with a short line reminding them this is a study aid and their pastor is the \
place to go for what this church teaches."""


def is_available():
    return bool(GEMINI_KEY)


def needs_a_person(question):
    """True if this should go to a pastor rather than an AI."""
    if not question:
        return False
    return any(p.search(question) for p in _PASTORAL_RE)


def ask(question, passage_ref=None, passage_text=None):
    """Return (ok, answer). Never raises — failures come back as a message."""
    if not is_available():
        return False, "The study assistant isn't switched on yet."

    if needs_a_person(question):
        return True, PASTORAL_REPLY

    context = ""
    if passage_ref:
        context = f"The person is reading {passage_ref}."
        if passage_text:
            snippet = passage_text[:2000]
            context += f'\n\nThe passage reads:\n"{snippet}"'

    prompt = f"{SYSTEM_PROMPT}\n\n{context}\n\nTheir question: {question}"

    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.4,
            "maxOutputTokens": 700,
        },
        "safetySettings": [
            {"category": c, "threshold": "BLOCK_MEDIUM_AND_ABOVE"}
            for c in [
                "HARM_CATEGORY_HARASSMENT",
                "HARM_CATEGORY_HATE_SPEECH",
                "HARM_CATEGORY_SEXUALLY_EXPLICIT",
                "HARM_CATEGORY_DANGEROUS_CONTENT",
            ]
        ],
    }).encode("utf-8")

    url = GEMINI_URL.format(model=GEMINI_MODEL)
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": GEMINI_KEY,
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 429:
            return False, ("The study assistant is busy at the moment — "
                           "the daily free limit may have been reached. "
                           "Please try again later.")
        return False, "Couldn't reach the study assistant just now."
    except Exception:
        return False, "Couldn't reach the study assistant just now."

    try:
        candidate = data["candidates"][0]
        if candidate.get("finishReason") == "SAFETY":
            return True, ("I'd rather not answer that one here. "
                          "Please have a chat with one of our pastors.")
        text = "".join(
            part.get("text", "") for part in candidate["content"]["parts"]
        ).strip()
    except (KeyError, IndexError, TypeError):
        return False, "The study assistant gave an unexpected reply."

    if not text:
        return False, "The study assistant didn't have an answer for that."

    return True, text
