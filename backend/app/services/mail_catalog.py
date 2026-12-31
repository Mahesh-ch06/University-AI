"""One local renderer for the CRM, downloadable designs and Resend messages."""

import base64
import json
import re
from html import escape
from pathlib import Path
from string import Template

from fastapi import HTTPException

from app.config import settings
from app.schemas.staff import MailCopy, MailDesign, MailLibrary

ROOT = Path(__file__).with_name("mail")
LAYOUT = Template((ROOT / "layout.html").read_text(encoding="utf-8"))
ROW = Template((ROOT / "row.html").read_text(encoding="utf-8"))
STAFF = json.loads((ROOT / "staff.json").read_text(encoding="utf-8"))
ADMISSIONS = {
    f"admission-{i}": item
    for i, item in enumerate(
        json.loads((ROOT / "admissions.json").read_text(encoding="utf-8")), 1
    )
}
OPTIONAL = {"activated", "edit", "transfer"}
VARIABLE = re.compile(r"\{\{([A-Za-z][A-Za-z0-9_]*)\}\}")
IMAGES = {
    p.name: base64.b64encode(p.read_bytes()).decode("ascii")
    for p in sorted((ROOT / "assets").glob("*.png"))
}
SAMPLE = {
    "Name": "Aarav",
    "AccountEmail": "staff@example.org",
    "Role": "Counsellor",
    "Update": "Please review your assigned students before your next shift.",
}


def design(key):
    item = STAFF.get(key) or ADMISSIONS.get(key)
    if not item:
        raise HTTPException(404, "Unknown email template.")
    return item


def defaults(key):
    d = design(key)
    if key in STAFF:
        return MailCopy(
            subject=d["subject"],
            heading=d["heading"],
            message=d["message"],
            note=d["note"],
            button=d["button"],
        )
    return MailCopy(
        subject=d["subject"],
        heading=d["title"].replace("<br>", "\n"),
        message=d["lead"],
        note=d["note"],
        button=d["action"],
    )


def check(key, content):
    d = design(key)
    if not content.enabled and key not in OPTIONAL:
        raise HTTPException(422, "This message cannot be disabled.")
    allowed = (
        {"Name", "Role", "AccountEmail"}
        if key in STAFF
        else set(d["fields"]) - {d["link"]}
    )
    if key == "notice":
        allowed.add("Update")
        if "{{Update}}" not in content.message:
            raise HTTPException(
                422, "Keep {{Update}} in the message for the staff update."
            )
    for field, value in content.model_dump(exclude={"enabled"}).items():
        plain = VARIABLE.sub("", value)
        if (
            not value.strip()
            or re.search(
                r"[<>@{}\x00-\x09\x0b-\x1f\x7f]|://|www[.]|\b[\w-]+[.][a-z]{2,}\b",
                plain,
                re.IGNORECASE,
            )
            or ("\n" in value and field not in ("heading", "message", "note"))
        ):
            raise HTTPException(
                422,
                f"Use plain text without links, markup or control characters in {field}.",
            )
        tokens = set(VARIABLE.findall(value))
        if (
            not tokens <= allowed
            or (field == "subject" and key in STAFF and tokens)
            or ("Update" in tokens and field != "message")
        ):
            raise HTTPException(
                422,
                f"Check the placeholders in {field}. Staff subjects must be plain text.",
            )


def fill(value, fields, html=False):
    def replace(match):
        v = fields[match[1]]
        return escape(v) if html else v

    return VARIABLE.sub(replace, value)


def rows_of(key, known=None):
    """(label, field) of the table. known: the facts there are; a row without one is left out."""
    if key in STAFF:
        return [("Sign-in email", "AccountEmail"), ("Staff role", "Role")]
    rows = [tuple(pair.split("|")) for pair in design(key)["rows"].split(";")]
    return [row for row in rows if known is None or row[1] in known]


def source(key, copy, known=None):
    """Keep URLs, markup, account identity rows and branding outside editable text."""
    staff = key in STAFF
    d = design(key)
    return LAYOUT.substitute(
        subject=escape(copy.subject),
        badge="STAFF ACCESS" if staff else "ADMISSIONS {{Intake}}",
        table="account" if staff else "estimate",
        heading=escape(copy.heading).replace("\n", "<br>"),
        greeting="Dear {{Name}},",
        preheader=escape(copy.message),
        message=escape(copy.message).replace("\n", "<br>"),
        rows="".join(
            ROW.substitute(label=escape(label), value="{{" + field + "}}")
            for label, field in rows_of(key, known)
        ),
        note=escape(copy.note).replace("\n", "<br>"),
        url="{{ActionURL}}" if staff else "{{" + d["link"] + "}}",
        action=escape(copy.button),
        team="SRU Buddy Team" if staff else "Admissions Team",
    )


def preview(key, copy):
    sample = (
        {**SAMPLE, "ActionURL": "#"}
        if key in STAFF
        else {**ADMISSIONS[key]["example"], ADMISSIONS[key]["link"]: "#"}
    )
    return re.sub(
        r'<a href="[^"]*"',
        '<a aria-disabled="true"',
        fill(source(key, copy), sample, True),
    )


def catalog(versions=None, editable=False):
    items = []
    for key, d in {**STAFF, **ADMISSIONS}.items():
        revision, changes = (versions or {}).get(key, (0, {}))
        base = defaults(key)
        copy = base.model_copy(update=changes)
        template = source(key, copy)
        items.append(
            MailDesign(
                key=key,
                group=d.get("group", "Staff access"),
                label=d["label"],
                subject=copy.subject,
                trigger=d["trigger"],
                fields=sorted(set(VARIABLE.findall(template))),
                preview=preview(key, copy),
                source=template,
                file=d.get("file", f"staff-{key}.html"),
                content=copy,
                defaults=base,
                revision=revision,
                optional=key in OPTIONAL,
            )
        )
    return MailLibrary(
        items=items,
        images={"cid:" + k: "data:image/png;base64," + v for k, v in IMAGES.items()},
        editable=editable,
    )


def compose(key, email, name, role, token=None, message="", test=False, changes=None):
    """Build the full outgoing request. No provider template or public image host."""
    if (
        key not in STAFF
        or (not test and (key in ("invite", "reset")) != bool(token))
        or (test and token)
    ):
        raise ValueError("Unexpected account message type")
    copy = defaults(key).model_copy(update=changes or {})
    url = "https://sru.edu.in/" if key == "suspend" else settings.CRM_LOGIN_URL
    if token:
        url += "?ticket=" + token
    fields = {
        "Name": name or "team member",
        "AccountEmail": email,
        "Role": role,
        "ActionURL": url,
        "Update": SAMPLE["Update"] if test else message,
    }
    if test:
        copy = copy.model_copy(
            update={
                "message": "This is a test email. No account change was made.\n\n"
                + copy.message
            }
        )
    return _outgoing(
        key, copy, fields, url, "SRU Buddy Team", ("[Test] " if test else "") + copy.subject
    )


def to_student(key, url, facts, changes=None):
    """A message to a student: the staff's own wording, unless it needs a fact that is not there."""
    copy = defaults(key).model_copy(update=changes or {})
    words = " ".join((copy.subject, copy.heading, copy.message, copy.note, copy.button))
    if not set(VARIABLE.findall(words)) <= set(facts):
        copy = defaults(key)
    fields = {**facts, design(key)["link"]: url}
    return _outgoing(key, copy, fields, url, "Admissions Team", fill(copy.subject, facts))


def _outgoing(key, copy, fields, url, team, subject):
    """What the provider needs: the design and the same as plain text, with the pictures inside."""
    html = fill(source(key, copy, fields), fields, True)
    plain = "\n\n".join(
        [
            fill(copy.heading, fields),
            "Dear " + fields["Name"] + ",",
            fill(copy.message, fields),
            "\n".join(f"{label}: {fields[field]}" for label, field in rows_of(key, fields)),
            fill(copy.note, fields),
            fill(copy.button, fields) + "\n" + url,
            team + "\nSR University",
        ]
    )
    return {
        "subject": subject,
        "html": html,
        "text": plain,
        "attachments": [
            {
                "filename": filename,
                "content_type": "image/png",
                "content_id": filename,
                "content": png,
            }
            for filename, png in IMAGES.items()
            if f'src="cid:{filename}"' in html
        ],
    }
