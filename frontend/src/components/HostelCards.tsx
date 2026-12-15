import { useId, useMemo, useRef, useState } from "react";
import "./HostelCards.css";
import { getUiLocale, loadCatalog, translate, useI18n, type Locale } from "../i18n";

/** docs/75: a card's words in the language and script of the reply it came with (else the chat's UI language).
 * English keeps the card's own text; other languages use the reviewed catalogue, English when a text is missing. */
function useCardText(card: any) {
  useI18n();
  const locale: Locale =
    card && card.language ? { language: card.language, script: card.script || "Latn" } : getUiLocale();
  if (locale.language !== "en") void loadCatalog(locale);
  return (key: string, fallback?: string) =>
    locale.language === "en" ? fallback || translate(key, locale) : translate(key, locale);
}

/** The home state form's answer, sent as structured data (`home_state` on /api/v1/agent/stream, docs/74). */
export type HomeStatePayload = {
  home_state: { choice: "select" | "later" | "change"; state_code?: string | null };
};

type StateOption = { code: string; name: string; kind: string };

function LocationIcon({ size = 18 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d="M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 0 1 13 0c0 5.4-6.5 11-6.5 11z" />
      <circle cx="12" cy="10" r="2.4" />
    </svg>
  );
}

function ChevronIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d="m6 9 6 6 6-6" />
    </svg>
  );
}

/**
 * "Let's get to know you better": one searchable list (combobox) of the 28 states, 8 union territories and
 * Outside India. Continue stays disabled until a state from the list is chosen; "Maybe later" is respected.
 */
export function HomeStateFormCard({
  card,
  onSelect,
}: {
  card: any;
  onSelect?: (text: string, payload?: HomeStatePayload) => void;
}) {
  const tx = useCardText(card);
  const options: StateOption[] = useMemo(() => (Array.isArray(card.options) ? card.options : []), [card.options]);
  const initial = options.find((o) => o.name === card.selected) || null;
  const [query, setQuery] = useState<string>(initial ? initial.name : "");
  const [chosen, setChosen] = useState<StateOption | null>(initial);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [status, setStatus] = useState<"idle" | "sent" | "later">("idle");
  const inputRef = useRef<HTMLInputElement>(null);
  const uid = useId().replace(/:/g, "");
  const listId = `hs-list-${uid}`;
  const labelId = `hs-label-${uid}`;

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q || (chosen && chosen.name === query)) return options;
    return options.filter((o) => o.name.toLowerCase().includes(q) || o.code.toLowerCase() === q);
  }, [query, chosen, options]);

  const pick = (o: StateOption) => {
    setChosen(o);
    setQuery(o.name);
    setOpen(false);
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (!open) setOpen(true);
      setActive((a) => Math.min(a + 1, Math.max(filtered.length - 1, 0)));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => Math.max(a - 1, 0));
    } else if (e.key === "Enter") {
      if (open && filtered[active]) {
        e.preventDefault();
        pick(filtered[active]);
      } else if (chosen && status === "idle") {
        e.preventDefault();
        submit();
      }
    } else if (e.key === "Escape") {
      setOpen(false);
    }
  };

  const disabled = !onSelect || status !== "idle";
  const valid = Boolean(chosen && chosen.name === query);

  const submit = () => {
    if (!valid || !chosen || disabled) return;
    setStatus("sent");
    onSelect?.(`My home state: ${chosen.name}`, { home_state: { choice: "select", state_code: chosen.code } });
  };

  const later = () => {
    if (disabled) return;
    setStatus("later");
    onSelect?.("Maybe later", { home_state: { choice: "later" } });
  };

  if (status === "sent" && chosen) {
    return (
      <div className="rich-card hs-card hs-done" aria-live="polite">
        <span className="hs-done-tick" aria-hidden="true">✓</span>
        <span className="hs-done-text">
          Home state: <strong>{chosen.name}</strong>
        </span>
        <button type="button" className="hs-link" onClick={() => setStatus("idle")}>
          Edit
        </button>
      </div>
    );
  }
  if (status === "later") {
    return (
      <div className="rich-card hs-card hs-done" aria-live="polite">
        <span className="hs-done-text">No problem. You can share your home state any time.</span>
      </div>
    );
  }

  return (
    <form
      className="rich-card hs-card"
      aria-labelledby={`${labelId}-title`}
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <div className="hs-head">
        <span className="hs-icon" aria-hidden="true">
          <LocationIcon />
        </span>
        <div>
          <h4 className="hs-title" id={`${labelId}-title`}>
            {tx("home_state_form.title", card.title)}
          </h4>
          <p className="hs-subtitle">{tx("home_state_form.subtitle", card.subtitle)}</p>
        </div>
      </div>
      {card.description && <p className="hs-desc">{tx("home_state_form.description", card.description)}</p>}

      <label className="hs-label" id={labelId} htmlFor={`hs-input-${uid}`}>
        {tx("home_state_form.label", card.label)}
      </label>
      <div className={`hs-combo ${open ? "is-open" : ""}`}>
        <input
          ref={inputRef}
          id={`hs-input-${uid}`}
          className="hs-input"
          type="text"
          role="combobox"
          aria-autocomplete="list"
          aria-expanded={open}
          aria-controls={listId}
          aria-activedescendant={open && filtered[active] ? `${listId}-${filtered[active].code}` : undefined}
          aria-invalid={Boolean(query && !valid && !open)}
          placeholder={tx("home_state_form.placeholder", card.placeholder)}
          autoComplete="off"
          value={query}
          disabled={disabled}
          onChange={(e) => {
            setQuery(e.target.value);
            setChosen(null);
            setActive(0);
            setOpen(true);
          }}
          onFocus={() => setOpen(true)}
          onClick={() => setOpen(true)}
          onBlur={() => window.setTimeout(() => setOpen(false), 120)}
          onKeyDown={onKeyDown}
        />
        <button
          type="button"
          className="hs-toggle"
          tabIndex={-1}
          aria-label={open ? "Close the list" : "Open the list"}
          disabled={disabled}
          onClick={() => {
            setOpen((o) => !o);
            inputRef.current?.focus();
          }}
        >
          <ChevronIcon />
        </button>
        {open && (
          <ul className="hs-list" id={listId} role="listbox" aria-labelledby={labelId}>
            {filtered.length === 0 ? (
              <li className="hs-empty" role="option" aria-disabled="true" aria-selected="false">
                No match. Try another spelling, or choose Outside India.
              </li>
            ) : (
              filtered.map((o, i) => (
                <li
                  key={o.code}
                  id={`${listId}-${o.code}`}
                  role="option"
                  aria-selected={chosen?.code === o.code}
                  className={`hs-option ${i === active ? "is-active" : ""} ${o.kind === "outside_india" ? "is-outside" : ""}`}
                  onMouseDown={(e) => e.preventDefault()}
                  onMouseEnter={() => setActive(i)}
                  onClick={() => pick(o)}
                >
                  {o.name}
                </li>
              ))
            )}
          </ul>
        )}
      </div>
      {card.problem && <p className="hs-problem" role="alert">{card.problem}</p>}

      <div className="hs-actions">
        <button type="submit" className="hs-continue" disabled={!valid || disabled}>
          {tx("home_state_form.continue", card.continue_label)}
        </button>
        <button type="button" className="hs-link" disabled={disabled} onClick={later}>
          {tx("home_state_form.later", card.later_label)}
        </button>
      </div>
      <p className="hs-privacy">{tx("home_state_form.privacy", card.privacy_note)}</p>
    </form>
  );
}

const ACTION_ICONS: Record<string, React.ReactNode> = {
  new_home: <path d="M3 10.5 12 4l9 6.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z" />,
  comfort_food: (
    <>
      <path d="M7 3v8a2 2 0 0 0 2 2v8" />
      <path d="M11 3v8a2 2 0 0 1-2 2" />
      <path d="M17 21V3c-2 1.5-3 4-3 7h3" />
    </>
  ),
  community: (
    <>
      <circle cx="9" cy="8" r="3" />
      <path d="M3 20a6 6 0 0 1 12 0" />
      <circle cx="17" cy="9" r="2.4" />
      <path d="M15.5 14.2A5 5 0 0 1 21 19" />
    </>
  ),
  journey: (
    <>
      <circle cx="6" cy="18" r="2" />
      <circle cx="18" cy="6" r="2" />
      <path d="M8 18h6a3 3 0 0 0 0-6h-4a3 3 0 0 1 0-6h6" />
    </>
  ),
};

/**
 * "Your Home Away From Home": a symbolic journey from the student's home state to SR University (not a map
 * route), a short welcome, and four sections that each ask the agent about that part of hostel life.
 */
export function HomeAwayCard({
  card,
  onSelect,
  plain = false,
}: {
  card: any;
  onSelect?: (text: string, payload?: HomeStatePayload) => void;
  /** The widget (docs/101 Phase 4): the message and the choices as plain text and buttons, no card. */
  plain?: boolean;
}) {
  const [picked, setPicked] = useState<string | null>(null);
  const tx = useCardText(card);
  const from = card.from || {};
  const to = card.to || { name: "SR University", place: "Warangal, Telangana" };
  const actions: { key: string; title: string; description: string; prompt: string }[] = card.actions || [];
  const sameState = card.category === "home";

  if (plain) {
    return (
      <div className="widget-plain-block ha-plain" role="region" aria-label={card.title || "Your Home Away From Home"}>
        {(card.greeting || card.message) && (
          <p className="widget-plain-text">
            {card.greeting && <strong>{/[.!?,]$/.test(card.greeting) ? card.greeting : `${card.greeting}!`} </strong>}
            {card.message && tx(`home_away.message.${card.category || "out_of_state"}`, card.message)}
          </p>
        )}
        <div className="widget-actions-row" role="group" aria-label="Plan your hostel life">
          {actions.map((a) => (
            <button
              key={a.key}
              type="button"
              className={`widget-action ${picked === a.key ? "is-picked" : ""}`}
              disabled={!onSelect}
              onClick={() => {
                setPicked(a.key);
                onSelect?.(a.prompt);
              }}
            >
              {tx(`home_away.action.${a.key}.title`, a.title)}
            </button>
          ))}
          <button
            type="button"
            className="widget-action is-quiet"
            disabled={!onSelect}
            onClick={() => onSelect?.(card.change_prompt || "Change my home state", { home_state: { choice: "change" } })}
          >
            {tx("home_away.change_state", card.change_label)}
          </button>
        </div>
      </div>
    );
  }

  return (
    <section className="rich-card ha-card" aria-label={tx("home_away.title", card.title)}>
      <header className="ha-head">
        <h4 className="ha-title">{tx("home_away.title", card.title)}</h4>
        <p className="ha-subtitle">{tx("home_away.subtitle", card.subtitle)}</p>
      </header>

      <div className="ha-journey" role="img"
        aria-label={`A journey from ${from.name || "your home"} to ${to.name}, ${to.place}`}>
        <div className="ha-stop">
          <span className="ha-pin ha-pin-start" aria-hidden="true">
            <LocationIcon size={16} />
          </span>
          <span className="ha-stop-name">{from.name}</span>
          <span className="ha-stop-note">
            {card.category === "international"
              ? tx("home_away.your_home_country", from.label)
              : tx("home_away.your_home", from.label)}
          </span>
        </div>
        <svg className={`ha-path ${sameState ? "is-short" : ""}`} viewBox="0 0 200 40" preserveAspectRatio="none"
          aria-hidden="true" focusable="false">
          <path className="ha-path-base" d="M4 30 C 60 4, 140 4, 196 30" />
          <path className="ha-path-flow" d="M4 30 C 60 4, 140 4, 196 30" />
        </svg>
        <div className="ha-stop">
          <span className="ha-pin ha-pin-end" aria-hidden="true">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
              strokeLinecap="round" strokeLinejoin="round">
              <path d="M3 21h18M5 21V9l7-5 7 5v12M9 21v-6h6v6" />
            </svg>
          </span>
          <span className="ha-stop-name">{to.name}</span>
          <span className="ha-stop-note">{to.place}</span>
        </div>
      </div>

      {card.greeting && <p className="ha-greeting">{card.greeting}</p>}
      {/* docs/75: the greeting is localised by the server (lingo.localize); the fixed texts by the catalogue */}
      {card.message && (
        <p className="ha-message">{tx(`home_away.message.${card.category || "out_of_state"}`, card.message)}</p>
      )}

      <div className="ha-actions" role="group" aria-label="Plan your hostel life">
        {actions.map((a) => (
          <button
            key={a.key}
            type="button"
            className={`ha-action ${picked === a.key ? "is-picked" : ""}`}
            disabled={!onSelect}
            onClick={() => {
              setPicked(a.key);
              onSelect?.(a.prompt);
            }}
          >
            <span className="ha-action-icon" aria-hidden="true">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
                strokeLinecap="round" strokeLinejoin="round">
                {ACTION_ICONS[a.key] || <circle cx="12" cy="12" r="8" />}
              </svg>
            </span>
            <span className="ha-action-text">
              <span className="ha-action-title">{tx(`home_away.action.${a.key}.title`, a.title)}</span>
              <span className="ha-action-desc">{tx(`home_away.action.${a.key}.description`, a.description)}</span>
            </span>
          </button>
        ))}
      </div>

      <button
        type="button"
        className="hs-link ha-change"
        disabled={!onSelect}
        onClick={() => onSelect?.(card.change_prompt || "Change my home state", { home_state: { choice: "change" } })}
      >
        {tx("home_away.change_state", card.change_label)}
      </button>
    </section>
  );
}
