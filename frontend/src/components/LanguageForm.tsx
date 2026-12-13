import { useEffect, useId, useMemo, useRef, useState } from "react";
import {
  LANGUAGES,
  ROMAN,
  SCRIPTS,
  exampleFor,
  languageByCode,
  matchesLanguage,
  translate,
  useI18n,
  type LanguageInfo,
  type Locale,
} from "../i18n";
import "./LanguageForm.css";

/* Adaptive Language Intelligence (docs/75): the first-visit language form and the in-chat language settings.
   Both use one searchable list (combobox), never chips; English and native names; popular languages first. */

export const AUTO = "auto";
export const OTHER = "other";

export interface LanguageChoice {
  language: string; // AUTO, OTHER or a language code
  script: string; // ROMAN or a native script code
  custom?: string;
}

export function GlobeIcon({ size = 18 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <circle cx="12" cy="12" r="9" />
      <path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18" />
    </svg>
  );
}

function Chevron() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d="m6 9 6 6 6-6" />
    </svg>
  );
}

type Option = { value: string; label: string; native?: string; group: string; status?: string };

function optionsFor(ui: Locale): Option[] {
  const auto: Option = { value: AUTO, label: translate("lang.form.auto", ui), group: "auto" };
  const popular = LANGUAGES.filter((l) => l.popular <= 12);
  const rest = LANGUAGES.filter((l) => l.popular > 12);
  const toOpt = (l: LanguageInfo, group: string): Option => ({
    value: l.code,
    label: l.name,
    native: l.native !== l.name ? l.native : undefined,
    group,
    status: l.status,
  });
  return [
    auto,
    ...popular.map((l) => toOpt(l, "popular")),
    ...rest.filter((l) => l.group === "scheduled").map((l) => toOpt(l, "all")),
    ...rest.filter((l) => l.group === "regional").map((l) => toOpt(l, "regional")),
    { value: OTHER, label: translate("lang.form.other", ui), group: "other" },
  ];
}

/** Searchable language list: type "tel", "తెలుగు" or "bangla"; arrows + Enter; Escape closes. */
export function LanguageCombobox({
  value,
  onChange,
  id,
  labelledBy,
}: {
  value: string;
  onChange: (code: string) => void;
  id?: string;
  labelledBy?: string;
}) {
  const { locale } = useI18n();
  const all = useMemo(() => optionsFor(locale), [locale]);
  const current = all.find((o) => o.value === value) || all[0];
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const uid = useId().replace(/:/g, "");
  const listId = `lf-list-${uid}`;

  const filtered = useMemo(() => {
    const q = query.trim();
    if (!q) return all;
    return all.filter((o) => {
      if (o.value === AUTO || o.value === OTHER) return o.label.toLowerCase().includes(q.toLowerCase());
      const lang = languageByCode(o.value);
      return lang ? matchesLanguage(lang, q) : false;
    }).concat(all.filter((o) => o.value === OTHER && !o.label.toLowerCase().includes(q.toLowerCase())));
  }, [query, all]);

  const pick = (o: Option) => {
    onChange(o.value);
    setQuery("");
    setOpen(false);
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setOpen(true);
      setActive((a) => Math.min(a + 1, filtered.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => Math.max(a - 1, 0));
    } else if (e.key === "Enter" && open && filtered[active]) {
      e.preventDefault();
      pick(filtered[active]);
    } else if (e.key === "Escape") {
      setOpen(false);
      setQuery("");
    }
  };

  const groupLabel: Record<string, string> = {
    popular: translate("lang.form.popular", locale),
    all: translate("lang.form.all_languages", locale),
    regional: translate("lang.form.regional", locale),
  };

  return (
    <div className={`lf-combo ${open ? "is-open" : ""}`}>
      <input
        ref={inputRef}
        id={id}
        className="lf-input"
        type="text"
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={open}
        aria-controls={listId}
        aria-labelledby={labelledBy}
        aria-activedescendant={open && filtered[active] ? `${listId}-${filtered[active].value}` : undefined}
        autoComplete="off"
        placeholder={open ? translate("lang.form.search", locale) : undefined}
        value={open ? query : current.native ? `${current.label} · ${current.native}` : current.label}
        onChange={(e) => {
          setQuery(e.target.value);
          setActive(0);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onClick={() => setOpen(true)}
        onBlur={() => window.setTimeout(() => { setOpen(false); setQuery(""); }, 120)}
        onKeyDown={onKeyDown}
      />
      <button type="button" className="lf-toggle" tabIndex={-1} aria-label={translate("lang.form.search", locale)}
        onClick={() => { setOpen((o) => !o); inputRef.current?.focus(); }}>
        <Chevron />
      </button>
      {open && (
        <ul className="lf-list" id={listId} role="listbox" aria-labelledby={labelledBy}>
          {filtered.length === 0 && (
            <li className="lf-empty" role="option" aria-disabled="true" aria-selected="false">
              {translate("lang.form.no_match", locale)}
            </li>
          )}
          {filtered.map((o, i) => {
            const head = !query && (i === 0 || filtered[i - 1].group !== o.group) && groupLabel[o.group]
              ? groupLabel[o.group] : null;
            return (
              <li key={o.value} role="presentation">
                {head && <div className="lf-group" aria-hidden="true">{head}</div>}
                <div
                  id={`${listId}-${o.value}`}
                  role="option"
                  aria-selected={o.value === value}
                  className={`lf-option ${i === active ? "is-active" : ""} ${o.value === value ? "is-selected" : ""}`}
                  onMouseDown={(e) => e.preventDefault()}
                  onMouseEnter={() => setActive(i)}
                  onClick={() => pick(o)}
                >
                  <span className="lf-option-name">{o.label}</span>
                  {o.native && <span className="lf-option-native" lang={o.value}>{o.native}</span>}
                  {o.status && o.status !== "supported" && (
                    <span className={`lf-badge is-${o.status}`}>{translate("lang.form.beta", locale)}</span>
                  )}
                  {o.value === AUTO && <span className="lf-option-hint">{translate("lang.form.auto_hint", locale)}</span>}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

/** Roman (default) or the language's own script(s), each with "How are you?" written that way. Hidden for English
 * and Auto-detect. */
export function ScriptChoice({ language, value, onChange }: { language: string; value: string; onChange: (s: string) => void }) {
  const { locale } = useI18n();
  const lang = languageByCode(language);
  if (!lang || lang.code === "en") return null;
  const options = [ROMAN, ...lang.scripts];
  const name = (s: string) =>
    s === ROMAN ? translate("lang.form.script_roman", locale)
      : lang.scripts.length > 1 ? `${SCRIPTS[s]?.native || s}` : translate("lang.form.script_native", locale);
  return (
    <fieldset className="lf-scripts">
      <legend className="lf-label">{translate("lang.form.script_label", locale)}</legend>
      <div className="lf-script-row">
        {options.map((s) => {
          const example = exampleFor(lang.code, s);
          return (
            <label key={s} className={`lf-script ${value === s ? "is-selected" : ""}`}>
              <input type="radio" name={`script-${lang.code}`} value={s} checked={value === s} onChange={() => onChange(s)} />
              <span className="lf-script-name">
                {name(s)}
                {s === ROMAN && <span className="lf-default">{translate("lang.form.default", locale)}</span>}
              </span>
              <span className="lf-script-example" lang={`${lang.code}-${s}`}>{example || " "}</span>
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}

/** "Let's speak your language": shown once to a new student, inside the chat, never blocking it. */
export function LanguageOnboardingCard({
  initial,
  onSubmit,
  onSkip,
}: {
  initial?: LanguageChoice;
  onSubmit: (choice: LanguageChoice) => void | Promise<void>;
  onSkip: () => void;
}) {
  const { locale } = useI18n();
  const [language, setLanguage] = useState(initial?.language || AUTO);
  const [script, setScript] = useState(initial?.script || ROMAN);
  const [custom, setCustom] = useState("");
  const [busy, setBusy] = useState(false);
  const uid = useId().replace(/:/g, "");
  const lang = languageByCode(language);
  const T = (k: string) => translate(k, locale);
  const formRef = useRef<HTMLFormElement>(null);

  // shown once, at the end of the chat: bring it into view inside the chat (never scrolls the host page)
  useEffect(() => {
    const el = formRef.current;
    const body = el?.closest(".sru-widget-body") as HTMLElement | null;
    if (!el || !body) return;
    const delta = el.getBoundingClientRect().bottom - body.getBoundingClientRect().bottom + 12;
    if (delta > 0) {
      const calm = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
      body.scrollBy({ top: delta, behavior: calm ? "auto" : "smooth" });
    }
  }, []);

  const chooseLanguage = (code: string) => {
    setLanguage(code);
    const next = languageByCode(code);
    if (!next || !next.scripts.includes(script)) setScript(ROMAN);
  };

  return (
    <form
      ref={formRef}
      className="rich-card lf-card lf-onboarding"
      aria-labelledby={`lf-title-${uid}`}
      onSubmit={async (e) => {
        e.preventDefault();
        if (busy) return;
        setBusy(true);
        try {
          await onSubmit({ language, script, custom: language === OTHER ? custom.trim() : undefined });
        } finally {
          setBusy(false);
        }
      }}
    >
      <div className="lf-head">
        <span className="lf-icon"><GlobeIcon /></span>
        <div>
          <h4 className="lf-title" id={`lf-title-${uid}`}>{T("lang.form.title")}</h4>
          <p className="lf-subtitle">{T("lang.form.subtitle")}</p>
        </div>
      </div>
      <p className="lf-desc">{T("lang.form.description")}</p>

      <label className="lf-label" id={`lf-label-${uid}`} htmlFor={`lf-input-${uid}`}>{T("lang.form.language_label")}</label>
      <LanguageCombobox id={`lf-input-${uid}`} labelledBy={`lf-label-${uid}`} value={language} onChange={chooseLanguage} />
      {language === OTHER && (
        <input className="lf-input lf-other" type="text" maxLength={60} value={custom}
          placeholder={T("lang.form.other_placeholder")} aria-label={T("lang.form.other_placeholder")}
          onChange={(e) => setCustom(e.target.value)} />
      )}
      {(lang?.status === "limited" || language === OTHER) && <p className="lf-note" role="note">{T("lang.form.limited")}</p>}
      {lang && <ScriptChoice language={language} value={script} onChange={setScript} />}

      <div className="lf-actions">
        <button type="submit" className="lf-primary" disabled={busy || (language === OTHER && custom.trim().length < 2)}>
          {T("lang.form.start")}
        </button>
        <button type="button" className="lf-link" onClick={onSkip} disabled={busy}>{T("lang.form.skip")}</button>
      </div>
      <p className="lf-foot">{T("lang.form.change_anytime")}</p>
    </form>
  );
}

/** In-chat settings: language and script. A selected language holds for the whole chat (owner's rule, 13 Dec 2026);
    Auto-detect follows each message, and a request typed in the chat ("Explain in English") still switches it. */
export function LanguageSettingsPanel({
  initial,
  currentLabel,
  onSave,
  onClose,
}: {
  initial: LanguageChoice;
  currentLabel?: string | null;
  onSave: (choice: LanguageChoice) => Promise<void>;
  onClose: () => void;
}) {
  const { locale } = useI18n();
  const T = (k: string, v?: Record<string, string>) => translate(k, locale, v);
  const [language, setLanguage] = useState(initial.language || AUTO);
  const [script, setScript] = useState(initial.script || ROMAN);
  const [custom, setCustom] = useState(initial.custom || "");
  const [state, setState] = useState<"idle" | "busy" | "saved" | "error">("idle");
  const uid = useId().replace(/:/g, "");
  const lang = languageByCode(language);
  const panelRef = useRef<HTMLDivElement>(null);

  const chooseLanguage = (code: string) => {
    setLanguage(code);
    setState("idle");
    const next = languageByCode(code);
    if (!next || !next.scripts.includes(script)) setScript(ROMAN);
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    panelRef.current?.querySelector<HTMLInputElement>("input")?.focus();
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="lf-popover" role="dialog" aria-modal="false" aria-labelledby={`lf-st-${uid}`} ref={panelRef}>
      <div className="lf-card lf-settings">
        <div className="lf-head">
          <span className="lf-icon"><GlobeIcon /></span>
          <div>
            <h4 className="lf-title" id={`lf-st-${uid}`}>{T("lang.settings.title")}</h4>
            {currentLabel && <p className="lf-subtitle">{T("lang.settings.current", { language: currentLabel })}</p>}
          </div>
          <button type="button" className="lf-close" aria-label="Close" onClick={onClose}>×</button>
        </div>
        <label className="lf-label" id={`lf-sl-${uid}`} htmlFor={`lf-si-${uid}`}>{T("lang.form.language_label")}</label>
        <LanguageCombobox id={`lf-si-${uid}`} labelledBy={`lf-sl-${uid}`} value={language} onChange={chooseLanguage} />
        {language === OTHER && (
          <input className="lf-input lf-other" type="text" maxLength={60} value={custom}
            placeholder={T("lang.form.other_placeholder")} aria-label={T("lang.form.other_placeholder")}
            onChange={(e) => setCustom(e.target.value)} />
        )}
        {(lang?.status === "limited" || language === OTHER) && <p className="lf-note" role="note">{T("lang.form.limited")}</p>}
        {lang && <ScriptChoice language={language} value={script} onChange={(s) => { setScript(s); setState("idle"); }} />}

        <p className="lf-foot">{T("lang.settings.tip")}</p>
        <div className="lf-actions">
          <button
            type="button"
            className="lf-primary"
            disabled={state === "busy" || (language === OTHER && custom.trim().length < 2)}
            onClick={async () => {
              setState("busy");
              try {
                await onSave({ language, script, custom: language === OTHER ? custom.trim() : undefined });
                setState("saved");
              } catch {
                setState("error");
              }
            }}
          >
            {T("lang.settings.save")}
          </button>
          <span className={`lf-status is-${state}`} aria-live="polite">
            {state === "saved" ? T("lang.settings.saved") : state === "error" ? T("lang.settings.error") : ""}
          </span>
        </div>
      </div>
    </div>
  );
}

