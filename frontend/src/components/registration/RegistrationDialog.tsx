/**
 * Register with SR University from the chat (docs/126): the student's details, a look over them, and then the way to
 * their own application, where the rest is filled in and the application fee is paid on the university's page.
 *
 * Full height on phones, so the fields stay above the keyboard. A card on wider screens.
 */
import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { UNIVERSITY_CONFIG } from "../../config/university";
import {
  continueRegistration,
  fetchCities,
  keepDraft,
  openApplication,
  readDraft,
  readRegistered,
  register,
  RegistrationRefused,
  type Registration,
  type RegistrationDetails,
  type RegistrationField,
  type RegistrationOptions,
} from "../../services/registration";
import { cleanPhone } from "../../utils/phone";
import { courseFor, errorsFor, formErrors, mailSuggestion, type FormErrors } from "../../utils/registrationForm";
import { readStudentDetails } from "../../utils/studentProfile";
import "./Registration.css";

interface Props {
  options: RegistrationOptions;
  /** the programme of the latest fee in the chat, to start with */
  program?: string;
  /** false: that fee was for a son, a sister or a friend, so the form does not start with the name in the chat */
  forSelf: boolean;
  sessionId: string;
  conversationId: string | null;
  onRegistered: () => void;
  onClose: () => void;
}

const LEVELS = { ug: "Undergraduate", pg: "Postgraduate" } as const;
const EMPTY: RegistrationDetails = { course: "", name: "", mobile: "", email: "", state_code: "", city: "", consent: false };

/** What was typed before the form was closed, or what the chat knows already. A newer fee brings its own programme. */
function firstDetails({ options, program, forSelf }: Props): RegistrationDetails {
  const course = courseFor(options.courses, program);
  const typed = readDraft();
  if (typed) return typed.program === program ? typed.details : { ...typed.details, course };
  const known = readStudentDetails();
  return { ...EMPTY, course, name: (forSelf && known?.name) || "", mobile: cleanPhone(known?.phone || "") || "" };
}

const shownMobile = (mobile: string) => `+91 ${(cleanPhone(mobile) || mobile).replace(/^(\d{5})(\d{5})$/, "$1 $2")}`;

export default function RegistrationDialog(props: Props) {
  const { options, program, sessionId, conversationId, onRegistered, onClose } = props;
  const uid = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const [before] = useState(readRegistered);
  const [step, setStep] = useState<"form" | "check" | "result">(before ? "result" : "form");
  const [result, setResult] = useState<Registration | null>(before && { ...before, status: "registered", url: null });
  const [busy, setBusy] = useState(Boolean(before));
  const [details, setDetails] = useState(() => firstDetails(props));
  const [errors, setErrors] = useState<FormErrors>({});
  const [jump, setJump] = useState<{ to: string } | null>(null);
  const [notice, setNotice] = useState("");
  const [cities, setCities] = useState<string[]>([]);

  const sending = busy && result?.status !== "registered";
  const close = () => { if (!sending) onClose(); };

  // Before the browser paints, and closed before it is taken away: the focus then returns to the button it came from.
  useLayoutEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);

  // The phone keyboard makes the dialog shorter: the field being typed in stays in view.
  useEffect(() => {
    const keepInView = () => {
      const field = document.activeElement;
      if (field?.matches("input, select") && dialog.current?.contains(field)) field.scrollIntoView({ block: "center" });
    };
    window.visualViewport?.addEventListener("resize", keepInView);
    return () => window.visualViewport?.removeEventListener("resize", keepInView);
  }, []);

  // Each step starts at its top and a screen reader hears its heading, unless there is a field to correct.
  useEffect(() => {
    dialog.current?.scrollTo(0, 0);
    heading.current?.focus();
  }, [step, result?.status]);
  useEffect(() => {
    if (jump) document.getElementById(`${uid}-${jump.to}`)?.focus();
  }, [jump, uid]);

  // Opened again after registering: ask for the way back to the application.
  useEffect(() => {
    if (!before) return;
    let current = true;
    void continueRegistration(sessionId).then((found) => {
      if (!current) return;
      if (found) setResult(found);
      setBusy(false);
    });
    return () => { current = false; };
  }, [before, sessionId]);

  useEffect(() => {
    if (!details.state_code) return;
    let current = true;
    void fetchCities(details.state_code).then((names) => { if (current) setCities(names); });
    return () => { current = false; };
  }, [details.state_code]);
  const cityOptions = useMemo(() => cities.map((name) => <option key={name} value={name} />), [cities]);

  const change = (patch: Partial<RegistrationDetails>) => {
    const next = { ...details, ...patch };
    setDetails(next);
    keepDraft(next, program);
    setErrors(Object.fromEntries(Object.entries(errors).filter(([field]) => !(field in patch))));
  };

  const correct = (found: FormErrors) => {
    setErrors(found);
    setStep("form");
    setJump({ to: Object.keys(found)[0] });
  };

  const review = (event: FormEvent) => {
    event.preventDefault();
    const found = formErrors(details);
    if (Object.keys(found).length) return correct(found);
    setNotice("");
    setStep("check");
  };

  const send = async () => {
    setBusy(true);
    setNotice("");
    try {
      const answer = await register(sessionId, conversationId, details);
      if (answer.status === "registered") onRegistered();
      setResult(answer);
      setStep("result");
    } catch (problem) {
      if (!(problem instanceof RegistrationRefused)) throw problem;
      if (problem.fields.length) correct(errorsFor(problem.fields));
      else setNotice(problem.message);
    } finally {
      setBusy(false);
    }
  };

  const field = (name: RegistrationField) => ({
    id: `${uid}-${name}`,
    required: name !== "city",
    "aria-invalid": errors[name] ? true : undefined,
    "aria-describedby": errors[name] ? `${uid}-${name}-error` : undefined,
  });
  const error = (name: RegistrationField) =>
    errors[name] && <span className="reg-error" id={`${uid}-${name}-error`}>{errors[name]}</span>;
  const title = (text: string) => <h2 id={`${uid}-title`} ref={heading} tabIndex={-1}>{text}</h2>;
  const alert = notice && <p className="reg-error" role="alert">{notice}</p>;

  const suggestion = mailSuggestion(details.email);
  const state = options.states.find((s) => s.code === details.state_code)?.name;

  return (
    <dialog
      ref={dialog}
      className="reg-dialog"
      aria-labelledby={`${uid}-title`}
      onCancel={(event) => { event.preventDefault(); close(); }}
      onClose={() => {
        // Pressing Back or Escape twice closes a dialog whatever the page says. Not while the details are on their way.
        if (dialog.current?.open) return;
        if (sending) dialog.current?.showModal();
        else onClose();
      }}
    >
      <div className="reg-top">
        <span>SR University · Admissions</span>
        <button type="button" className="reg-close" onClick={close} disabled={sending} aria-label="Close">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true">
            <path d="M6 6l12 12M18 6L6 18" />
          </svg>
        </button>
      </div>

      {step === "form" && (
        <form className="reg-body" onSubmit={review} noValidate>
          {title("Register with SR University")}
          <p>Fill this in once. Your application then opens on the university's own page, where you complete it and pay the
            application fee.</p>

          <label htmlFor={`${uid}-course`}>Programme</label>
          <select {...field("course")} value={details.course} onChange={(e) => change({ course: e.target.value })}>
            <option value="" disabled>Choose a programme</option>
            {(["ug", "pg"] as const).map((level) => (
              <optgroup key={level} label={LEVELS[level]}>
                {options.courses.filter((c) => c.level === level).map((c) => <option key={c.name}>{c.name}</option>)}
              </optgroup>
            ))}
          </select>
          {error("course")}

          <label htmlFor={`${uid}-name`}>Student's full name</label>
          <input {...field("name")} autoComplete="name" maxLength={100} value={details.name}
            onChange={(e) => change({ name: e.target.value })} />
          {error("name")}

          <label htmlFor={`${uid}-mobile`}>Mobile number</label>
          <div className="reg-phone">
            <span aria-hidden="true">+91</span>
            <input {...field("mobile")} type="tel" autoComplete="tel-national" maxLength={20} value={details.mobile}
              onChange={(e) => change({ mobile: e.target.value })} />
          </div>
          {error("mobile")}

          <label htmlFor={`${uid}-email`}>E-mail address</label>
          <input {...field("email")} type="email" autoComplete="email" maxLength={254} value={details.email}
            onChange={(e) => change({ email: e.target.value })} />
          {error("email")}

          <div className="reg-pair">
            <div>
              <label htmlFor={`${uid}-state_code`}>State</label>
              <select {...field("state_code")} autoComplete="address-level1" value={details.state_code}
                onChange={(e) => { setCities([]); change({ state_code: e.target.value, city: "" }); }}>
                <option value="" disabled>Choose</option>
                {options.states.map((s) => <option key={s.code} value={s.code}>{s.name}</option>)}
              </select>
              {error("state_code")}
            </div>
            <div>
              <label htmlFor={`${uid}-city`}>City or town <small>(optional)</small></label>
              <input {...field("city")} list={`${uid}-cities`} autoComplete="address-level2" maxLength={100}
                value={details.city} onChange={(e) => change({ city: e.target.value })} />
              <datalist id={`${uid}-cities`}>{cityOptions}</datalist>
              {error("city")}
            </div>
          </div>

          <label className="reg-consent">
            <input type="checkbox" {...field("consent")} checked={details.consent}
              onChange={(e) => change({ consent: e.target.checked })} />
            <span>{options.consent}</span>
          </label>
          {error("consent")}

          <button type="submit" className="reg-main">Continue</button>
          <p className="reg-small">
            Already registered? <Page url={options.sign_in_url}>Sign in</Page>
            <br />
            Living outside India? <Page url={options.apply_url}>Use the university's form</Page>
          </p>
        </form>
      )}

      {step === "check" && (
        <div className="reg-body">
          {title("Check your details")}
          <p>A mobile number can be registered only once, and you will sign in with this e-mail address.</p>
          <dl className="reg-facts">
            <Fact name="Programme">{details.course}</Fact>
            <Fact name="Student's full name">{details.name.trim()}</Fact>
            <Fact name="Mobile number">{shownMobile(details.mobile)}</Fact>
            <Fact name="E-mail address">
              {details.email.trim()}
              {suggestion && (
                <button type="button" className="reg-link" onClick={() => change({ email: suggestion })} disabled={busy}>
                  Did you mean {suggestion}?
                </button>
              )}
            </Fact>
            <Fact name="Place">{[details.city.trim(), state].filter(Boolean).join(", ")}</Fact>
          </dl>
          {alert}
          <button type="button" className="reg-main" onClick={send} disabled={busy} aria-busy={busy}>
            {busy ? "Registering…" : "Register"}
          </button>
          <button type="button" className="reg-second" onClick={() => setStep("form")} disabled={busy}>Change details</button>
          <p className="reg-small" role="status">{busy && "This can take up to a minute. Please keep this open."}</p>
        </div>
      )}

      {step === "result" && result?.status === "registered" && (
        <div className="reg-body reg-result">
          <span className="reg-tick" aria-hidden="true">
            <svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6">
              <path d="M5 12.5l4.5 4.5L19 7.5" />
            </svg>
          </span>
          {title("You're registered")}
          <dl className="reg-facts">
            {result.system_id && <Fact name="Application number">{result.system_id}</Fact>}
            <Fact name="Programme">{result.course}</Fact>
          </dl>
          {busy || result.url ? (
            <button type="button" className="reg-main" disabled={busy} aria-busy={busy}
              onClick={() => setNotice(openApplication(result.url!) ? "" :
                "Your browser blocked the new page. Allow pop-ups for this site and tap again, or sign in below.")}>
              {busy ? "Getting your application…" : before ? "Open my application" : "Complete application and pay"}
            </button>
          ) : (
            <Page className="reg-main" url={options.sign_in_url}>Sign in to your application</Page>
          )}
          {alert}
          <p className="reg-small">It opens on the university's own page. You see the application fee there before you pay.</p>
          <p className="reg-small">
            To come back another day, <Page url={options.sign_in_url}>sign in at {new URL(options.sign_in_url).hostname}</Page>
            {" "}with your e-mail address. No password yet? Choose Forgot Password there.
          </p>
          {before && !busy && (
            <button type="button" className="reg-link"
              onClick={() => { setDetails(EMPTY); setResult(null); setStep("form"); }}>
              Register another student
            </button>
          )}
        </div>
      )}

      {step === "result" && result?.status === "already_registered" && (
        <div className="reg-body reg-result">
          {title("This mobile number is already registered")}
          <p>SR University already has a registration for {shownMobile(details.mobile)}. Sign in with its e-mail address to
            go on. No password yet? Choose Forgot Password there.</p>
          <Page className="reg-main" url={options.sign_in_url}>Go to the sign-in page</Page>
          <button type="button" className="reg-second" onClick={() => correct({ mobile: "Enter another mobile number." })}>
            Use another number
          </button>
          <Help />
        </div>
      )}

      {step === "result" && result?.status === "refused" && (
        <div className="reg-body reg-result">
          {title("The university didn't accept these details")}
          <p>Please check them once more, or register on the university's own page.</p>
          <button type="button" className="reg-main" onClick={() => setStep("form")}>Check my details</button>
          <Page className="reg-second" url={options.apply_url}>Open the university's form</Page>
          <Help />
        </div>
      )}

      {step === "result" && result?.status === "unclear" && (
        <div className="reg-body reg-result">
          {title("No answer yet")}
          <p>We don't know yet whether the university received your registration. Please try again. You can't be registered
            twice.</p>
          {alert}
          <button type="button" className="reg-main" onClick={send} disabled={busy} aria-busy={busy}>
            {busy ? "Trying again…" : "Try again"}
          </button>
          <Help />
        </div>
      )}

      {step === "result" && result?.status === "unavailable" && (
        <div className="reg-body reg-result">
          {title("Registering here isn't possible now")}
          <p>Please register on the university's own page instead.</p>
          {alert}
          <Page className="reg-main" url={options.apply_url}>Open the university's form</Page>
          <button type="button" className="reg-second" onClick={send} disabled={busy} aria-busy={busy}>
            {busy ? "Trying again…" : "Try again here"}
          </button>
          <Help />
        </div>
      )}
    </dialog>
  );
}

function Fact({ name, children }: { name: string; children: ReactNode }) {
  return <div><dt>{name}</dt><dd>{children}</dd></div>;
}

/** A page of the university, in a new tab. */
function Page({ url, className, children }: { url: string; className?: string; children: ReactNode }) {
  return <a className={className} href={url} target="_blank" rel="noopener noreferrer">{children}</a>;
}

function Help() {
  const phone = UNIVERSITY_CONFIG.admissionsPhone;
  return <p className="reg-small">Need help? Call admissions on <a href={`tel:${phone.replace(/\D/g, "")}`}>{phone}</a>.</p>;
}
