import { useEffect, useRef, useState, type FormEvent } from "react";
import { cleanPhone, readStudentDetails } from "../utils/studentProfile";
import { safeSession } from "../utils/safeStorage";
import { isOfferDismissed, rememberDismissedOffer } from "../utils/dismissedOffer";
import { declineCallbackOffer } from "../services/api";
import { getSessionId } from "../hooks/useSession";
import { useI18n } from "../i18n";
import { PhoneIcon } from "./Icons";
import "./CounsellorUpdate.css";

type Offer = {
  offer_id: string;
  /** The exact question staff will get. A plain "call me" has none. */
  question?: string;
  callback_only?: boolean;
  requested?: boolean;
  /** The student already said yes (or asked for the call): open on the review, not on the question. */
  review?: boolean;
  missing: ("name" | "phone")[];
  phone_last4?: string | null;
};

export type UpdatePayload = {
  counsellor_update: {
    offer_id: string;
    consent: true;
    name?: string;
    phone?: string;
    phone_last4?: string | null;
  };
};

// The open request, kept while the page is open: a request that could not be saved comes back as a new card, and the
// student must not have to open the review or type everything again. Never written to storage.
let draft = { offer: "", name: "", phone: "" };

/**
 * A call is offered first and nothing is asked for. "Request a call" opens the review: the exact question, the saved
 * number (masked) and only the details that are missing. Only "Confirm request" on that review sends anything.
 */
export function CounsellorUpdate({ card, onSelect }: {
  card: Offer;
  onSelect?: (text: string, form: UpdatePayload) => void;
}) {
  const { t } = useI18n();
  const kept = draft.offer === card.offer_id ? draft : null;
  // A number that was typed here and has been saved since is shown as the saved one.
  const typedPhone = kept?.phone && !(card.phone_last4 && cleanPhone(kept.phone)?.endsWith(card.phone_last4)) ? kept.phone : "";
  const [dismissed, setDismissed] = useState(() => isOfferDismissed(card.offer_id, safeSession) ? "before" : "");
  const [reviewing, setReviewing] = useState(Boolean(card.review || card.requested || kept));
  const [opened, setOpened] = useState(false);
  const [changeNumber, setChangeNumber] = useState(Boolean(typedPhone));
  const [name, setName] = useState(kept?.name || "");
  const [phone, setPhone] = useState(typedPhone);
  const [error, setError] = useState<{ field: "name" | "phone"; text: string } | null>(null);
  const formRef = useRef<HTMLFormElement>(null);
  const doneRef = useRef<HTMLParagraphElement>(null);

  // The student's own tap opened the review, so focus moves with it (never when the card arrives with a reply).
  useEffect(() => {
    if (opened) (formRef.current?.querySelector("input") || formRef.current?.querySelector("h3"))?.focus();
  }, [opened]);
  useEffect(() => {
    if (dismissed === "now") doneRef.current?.focus();
  }, [dismissed]);

  if (!card.offer_id || !Array.isArray(card.missing) || dismissed === "before") return null;
  if (dismissed) return <p className="buddy-update-done" role="status" tabIndex={-1} ref={doneRef}>{t("followup.none")}</p>;

  const needName = card.missing.includes("name");
  const needPhone = card.missing.includes("phone") || changeNumber;
  const savedName = needName ? "" : readStudentDetails()?.name || "";

  const edit = (field: "name" | "phone", value: string) => {
    if (field === "name") setName(value);
    else setPhone(value);
    draft = { offer: card.offer_id, name, phone, [field]: value };
    setError(null);
  };

  function open() {
    draft = { offer: card.offer_id, name, phone };
    setReviewing(true);
    setOpened(true);
  }

  function dismiss() {
    rememberDismissedOffer(card.offer_id, safeSession);
    draft = { offer: "", name: "", phone: "" };
    void declineCallbackOffer(getSessionId(), safeSession.getItem("sru_active_conv_id"), card.offer_id);
    setDismissed("now");
  }

  function confirm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!onSelect) return;
    const typedName = name.trim();
    const number = cleanPhone(phone);
    if (needName && (typedName.length < 2 || /[0-9<>@]/.test(typedName))) {
      setError({ field: "name", text: "followup.invalidName" });
      return;
    }
    if (needPhone && !number) {
      setError({ field: "phone", text: "followup.invalidPhone" });
      return;
    }
    setError(null);
    // Only this generic message appears in the chat. The details go with the offer they were reviewed for.
    onSelect("Request a counsellor update", { counsellor_update: {
      offer_id: card.offer_id, consent: true, phone_last4: card.phone_last4,
      ...(needName && { name: typedName }), ...(needPhone && number && { phone: number }),
    } });
  }

  const title = `followup-title-${card.offer_id}`;
  const problem = (field: "name" | "phone") => error?.field === field
    ? <span className="buddy-update-error" role="alert" id={`${title}-${field}`}>{t(error.text)}</span> : null;

  if (!reviewing) {
    return (
      <section className="buddy-update" aria-labelledby={title}>
        <h3 id={title}><PhoneIcon size={17} /><span>{t("followup.ask")}</span></h3>
        {card.question && <p className="buddy-update-question">{card.question}</p>}
        <div className="buddy-update-actions">
          <button type="button" className="primary" onClick={open}>
            {t("followup.request")}
          </button>
          <button type="button" onClick={dismiss}>{t("followup.dismiss")}</button>
        </div>
      </section>
    );
  }

  return (
    <form className="buddy-update" aria-labelledby={title} onSubmit={confirm} ref={formRef} noValidate>
      <h3 id={title} tabIndex={-1}><PhoneIcon size={17} />
        <span>{t(card.callback_only ? "followup.call" : "followup.review")}</span></h3>
      {card.question && (
        <div>
          <span className="buddy-update-label">{t("followup.question")}</span>
          <p className="buddy-update-question">{card.question}</p>
        </div>
      )}
      {card.phone_last4 && !changeNumber && (
        <div className="buddy-update-saved">
          <span>{savedName && <strong>{savedName}</strong>}{t("followup.callOn", { last4: card.phone_last4 })}</span>
          <button type="button" onClick={() => setChangeNumber(true)}>{t("followup.change")}</button>
        </div>
      )}
      {needName && (
        <label>{t("followup.name")}
          <input name="name" autoComplete="name" maxLength={80} placeholder={t("followup.fullName")} value={name}
            aria-invalid={error?.field === "name"} aria-describedby={error?.field === "name" ? `${title}-name` : undefined}
            onChange={(e) => edit("name", e.target.value)} />
          {problem("name")}
        </label>
      )}
      {needPhone && (
        <label>{t("followup.mobile")}
          <input name="phone" type="tel" inputMode="tel" autoComplete="tel" maxLength={40} placeholder={t("followup.digits")}
            value={phone} autoFocus={changeNumber && !typedPhone}
            aria-invalid={error?.field === "phone"} aria-describedby={error?.field === "phone" ? `${title}-phone` : undefined}
            onChange={(e) => edit("phone", e.target.value)}
            onBlur={() => { const number = cleanPhone(phone); if (number && number !== phone) edit("phone", number); }} />
          {problem("phone")}
        </label>
      )}
      <div className="buddy-update-actions">
        <button type="submit" className="primary" disabled={!onSelect}>{t("followup.confirm")}</button>
        <button type="button" onClick={dismiss}>{t("followup.dismiss")}</button>
      </div>
    </form>
  );
}
