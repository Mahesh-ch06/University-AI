"""SRU's Resend template library. Rendering is for setup and previews only."""

import json
import re
from dataclasses import dataclass
from html import escape
from pathlib import Path
from string import Template
from urllib.parse import urlsplit

from app.config import settings
from app.schemas.staff import MailDesign, MailLibrary

ROOT = Path(__file__).with_name("mail")
LAYOUT = Template((ROOT / "layout.html").read_text(encoding="utf-8"))
ROW = Template((ROOT / "row.html").read_text(encoding="utf-8"))
ADMISSIONS = json.loads((ROOT / "admissions.json").read_text(encoding="utf-8"))
VARIABLE = re.compile(r"\{\{\{([A-Z0-9_]+)\}\}\}")
FIELDS = [
    "HEADING",
    "STAFF_NAME",
    "MESSAGE",
    "ACCOUNT_EMAIL",
    "ACCESS_ROLE",
    "NOTICE",
    "CTA",
    "ACTION_URL",
]


@dataclass(frozen=True)
class Design:
    label: str
    heading: str
    subject: str
    trigger: str
    message: str
    note: str
    button: str = "Open staff portal"


STAFF = {
    "invite": Design(
        "Account invitation",
        "Your staff invitation",
        "Set up your SRU Buddy staff account",
        "First owner setup, new invitations and resends to pending staff.",
        "Use the email below to sign in to SRU Buddy. Create your password and connect your authenticator app to finish setup.",
        "Your personal link works once and expires in 24 hours. Keep it private. If you did not expect an invitation, ignore this message.",
        "Set up account",
    ),
    "reset": Design(
        "Forgot password",
        "Reset your password",
        "Reset your SRU Buddy password",
        "An active member uses Forgot password or a Super Admin sends a reset.",
        "A password reset was requested for your staff account. Open the secure link and enter a fresh code from your existing authenticator.",
        "This link works once and expires in 15 minutes. If you did not request it, ignore this email. Your password will stay the same.",
        "Reset password",
    ),
    "details": Design(
        "Sign-in details",
        "Your sign-in details",
        "Your SRU Buddy sign-in details",
        "A Super Admin sends the sign-in email and portal link to an active member.",
        "Sign in with the address below, your password and a fresh code from your authenticator app.",
        "If you have forgotten your password, choose Forgot password on the sign-in page. Never share your password or code.",
        "Sign in",
    ),
    "activated": Design(
        "Account activated",
        "Welcome to SRU Buddy",
        "Your SRU Buddy account is active",
        "A staff member finishes password and authenticator setup.",
        "Your account is ready. Wait for your authenticator to show its next six-digit code, then sign in with your email and password.",
        "If you did not activate this account, contact your Super Admin immediately.",
        "Sign in",
    ),
    "password": Design(
        "Password changed",
        "Password changed",
        "Your SRU Buddy password was changed",
        "A staff password reset succeeds.",
        "Your new password is in effect. We signed you out of all staff sessions. Your authenticator is unchanged.",
        "If you did not make this change, contact your Super Admin immediately.",
        "Sign in",
    ),
    "edit": Design(
        "Account updated",
        "Account updated",
        "Your SRU Buddy staff profile was updated",
        "A Super Admin edits an active member’s profile or assigned role.",
        "A Super Admin updated your staff profile. Your current role is shown below. Sign in again to use your updated access.",
        "If the details look incorrect, check with your Super Admin before continuing.",
    ),
    "notice": Design(
        "Staff update",
        "A team update",
        "An update from your SRU Buddy team",
        "A Super Admin writes an update for one active staff member.",
        "The team has updated the follow-up process. Please review your assigned students before your next shift.",
        "For questions, contact your team lead through your usual staff channel.",
    ),
    "suspend": Design(
        "Access suspended",
        "Access suspended",
        "Your SRU Buddy staff access is suspended",
        "A Super Admin suspends an activated account.",
        "A Super Admin suspended your CRM access. Your sessions and outstanding account links have been revoked.",
        "Contact your Super Admin if you need help. A password reset cannot restore suspended access.",
        "Visit SR University",
    ),
    "restore": Design(
        "Access restored",
        "Access restored",
        "Your SRU Buddy staff access is restored",
        "A suspended, previously activated account is restored.",
        "You can sign in again with your existing staff email, password and authenticator app.",
        "Check your role before resuming work. Contact your Super Admin if it needs a correction.",
        "Sign in",
    ),
    "revoke": Design(
        "Sessions revoked",
        "Sessions revoked",
        "Your SRU Buddy sessions were closed",
        "A Super Admin revokes an active member’s sessions and links.",
        "All your CRM sessions and outstanding account links have been closed by a Super Admin. Your account is still active.",
        "Use your existing password and an authenticator code to sign back in. Contact your Super Admin if you have concerns.",
        "Sign in again",
    ),
    "transfer": Design(
        "Students reassigned",
        "New assignments",
        "You have new SRU Buddy assignments",
        "One or more students are transferred to an active staff member.",
        "A Super Admin transferred student follow-ups to you. Sign in to review your assignments and next steps.",
        "For student privacy, names and contact details are available only inside the CRM.",
        "View assignments",
    ),
}


def variables(kind, email, name, role, login, token=None, message=""):
    design = STAFF[kind]
    if (kind in ("invite", "reset")) != bool(token):
        raise ValueError("Unexpected account link type")
    url = "https://sru.edu.in/" if kind == "suspend" else login
    return {
        "HEADING": design.heading,
        "STAFF_NAME": escape(name or "team member"),
        "MESSAGE": escape(message) if kind == "notice" and message else design.message,
        "ACCOUNT_EMAIL": escape(email),
        "ACCESS_ROLE": escape(role),
        "NOTICE": design.note,
        "CTA": design.button,
        "ACTION_URL": url + "?ticket=" + token if token else url,
    }


def marker(key):
    return "{{{" + key.upper() + "}}}"


def render(source, example):
    # Even the test preview cannot carry a working account link.
    html = VARIABLE.sub(lambda m: example[m.group(1)], source)
    return re.sub(r'<a href="[^"]*"', '<a aria-disabled="true"', html)


def catalog():
    origin = urlsplit(settings.CRM_LOGIN_URL)
    base = "https://" + (origin.hostname or "srubuddy.in")
    master = LAYOUT.substitute(
        base=base,
        table="account",
        badge="STAFF ACCESS",
        subject=marker("heading"),
        heading=marker("heading"),
        preheader=marker("message"),
        greeting="Dear " + marker("staff_name") + ",",
        message=marker("message"),
        rows=ROW.substitute(label="Sign-in email", value=marker("account_email"))
        + ROW.substitute(label="Staff role", value=marker("access_role")),
        note=marker("notice"),
        url=marker("action_url"),
        action=marker("cta"),
        team="SRU Buddy Team",
    )
    items = []
    for kind, design in STAFF.items():
        values = variables(
            kind,
            "staff@example.org",
            "Aarav",
            "Counsellor",
            "#",
            "demo" if kind in ("invite", "reset") else None,
        )
        items.append(
            MailDesign(
                key=kind,
                group="Staff access",
                label=design.label,
                subject=design.subject,
                trigger=design.trigger,
                fields=FIELDS,
                preview=render(master, values),
                file="SRU-Staff.html",
            )
        )
    for index, data in enumerate(ADMISSIONS, 1):

        def convert(value):
            return re.sub(r"\{\{(\w+)\}\}", lambda m: marker(m[1]), escape(value))

        source = LAYOUT.substitute(
            base=base,
            table="estimate",
            badge="ADMISSIONS " + marker("intake"),
            subject=convert(data["subject"]),
            heading=escape(data["title"]).replace("&lt;br&gt;", "<br>"),
            greeting="Dear " + marker("name") + ",",
            preheader=convert(data["preheader"]),
            message=convert(data["lead"]),
            rows="".join(
                ROW.substitute(label=escape(label), value=marker(field))
                for label, field in (
                    pair.split("|") for pair in data["rows"].split(";")
                )
            ),
            note=convert(data["note"]),
            url=marker(data["link"]),
            action=escape(data["action"]),
            team="Admissions Team",
        )
        sample = {key.upper(): escape(value) for key, value in data["example"].items()}
        sample[data["link"].upper()] = "#"
        items.append(
            MailDesign(
                key=f"admission-{index}",
                group=data["group"],
                label=data["label"],
                subject=convert(data["subject"]),
                trigger=data["trigger"],
                fields=[key.upper() for key in data["fields"]],
                source=source,
                preview=render(source, sample),
                file=data["file"],
            )
        )
    return MailLibrary(master=master, items=items, assets=base + "/email/")
