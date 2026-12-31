/** The rules of the registration form (docs/126). The server has the same ones: backend/app/schemas/registration.py. */
import type { Course, RegistrationDetails, RegistrationField } from "../services/registration";
import { cleanPhone } from "./phone.ts";

export type FormErrors = Partial<Record<RegistrationField, string>>;

/** In the order of the form: the first one gets the focus. */
export const FIELD_ERRORS: Record<RegistrationField, string> = {
  course: "Choose your programme.",
  name: "Enter your full name in English letters.",
  mobile: "Enter a 10-digit Indian mobile number.",
  email: "Enter a valid e-mail address.",
  state_code: "Choose your state.",
  city: "Enter your city or town, or leave it empty.",
  consent: "Please tick this box to go on.",
};

export function formErrors(d: RegistrationDetails): FormErrors {
  const valid: Record<RegistrationField, boolean> = {
    course: Boolean(d.course),
    name: /^[a-z][a-z .'’-]{0,98}[a-z.]$/i.test(d.name.trim()),
    mobile: Boolean(cleanPhone(d.mobile)),
    email: /^[^\s@]+@[^\s@]+\.[^\s@.]{2,}$/.test(d.email.trim()),
    state_code: Boolean(d.state_code),
    city: d.city.length <= 100,
    consent: d.consent,
  };
  return errorsFor((Object.keys(FIELD_ERRORS) as RegistrationField[]).filter((field) => !valid[field]));
}

export function errorsFor(fields: RegistrationField[]): FormErrors {
  return Object.fromEntries(fields.filter((f) => f in FIELD_ERRORS).map((f) => [f, FIELD_ERRORS[f]]));
}

/** The CRM's course for a fee card's programme. None when it has several for it: the student chooses. */
export function courseFor(courses: Course[], program?: string | null): string {
  const matching = courses.filter((c) => program && c.programs.includes(program));
  return matching.length === 1 ? matching[0].name : "";
}

const MAIL_HOMES = ["gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "icloud.com", "rediffmail.com"];
const REAL_TOO = ["ymail.com", "mail.com", "email.com", "gmx.com"];

/** "asha@gamil.con" -> "asha@gmail.com". The way back to an application is a password sent to this address. */
export function mailSuggestion(email: string): string | null {
  const [, name, home] = /^([^\s@]+)@([^\s@]+)$/.exec(email.trim().toLowerCase()) || [];
  if (!home || MAIL_HOMES.includes(home) || REAL_TOO.includes(home)) return null;
  const meant = MAIL_HOMES.find((known) => edits(home, known) <= 2);
  return meant ? `${name}@${meant}` : null;
}

/** How many letters to add, drop, change or swap to get from one word to the other. */
function edits(a: string, b: string): number {
  const d = Array.from({ length: a.length + 1 }, (_, i) => [i, ...Array(b.length).fill(0)]);
  for (let j = 1; j <= b.length; j++) d[0][j] = j;
  for (let i = 1; i <= a.length; i++) {
    for (let j = 1; j <= b.length; j++) {
      d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) d[i][j] = Math.min(d[i][j], d[i - 2][j - 2] + 1);
    }
  }
  return d[a.length][b.length];
}
