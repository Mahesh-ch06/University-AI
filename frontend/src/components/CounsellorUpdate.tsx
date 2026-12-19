import { useState, type FormEvent } from "react";
import { cleanPhone } from "../utils/studentProfile";
import { safeSession } from "../utils/safeStorage";
import { PhoneIcon } from "./Icons";
import "./CounsellorUpdate.css";

type Offer = {
  offer_id: string;
  callback_only?: boolean;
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

export function CounsellorUpdate({ card, onSelect }: {
  card: Offer;
  onSelect?: (text: string, form: UpdatePayload) => void;
}) {
  const dismissKey = "sru_followup_dismissed";
  const [dismissed, setDismissed] = useState(() => safeSession.getItem(dismissKey) === card.offer_id);
  const [error, setError] = useState("");
  if (dismissed || !card.offer_id || !Array.isArray(card.missing)) return null;
  const needName = card.missing.includes("name");
  const needPhone = card.missing.includes("phone");

  function request(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!onSelect) return;
    const fields = new FormData(event.currentTarget);
    const name = String(fields.get("name") || "").trim();
    const phone = cleanPhone(String(fields.get("phone") || ""));
    if (needName && (name.length < 2 || /[0-9<>@]/.test(name))) {
      setError("Please enter your name using letters.");
      return;
    }
    if (needPhone && !phone) {
      setError("Please enter a valid 10-digit mobile number.");
      return;
    }
    setError("");
    // Only the generic message appears in history. Never submit to the standalone CRM endpoint.
    onSelect("Request a counsellor update", { counsellor_update: {
      offer_id: card.offer_id, consent: true, phone_last4: card.phone_last4,
      ...(needName && { name }), ...(needPhone && phone && { phone }),
    } });
  }

  return (
    <form className="buddy-update" aria-label="Counsellor follow-up" onSubmit={request}>
      <div className="buddy-update-title"><PhoneIcon size={17} /> {card.callback_only
        ? "Request a counsellor call" : "Get a counsellor update"}</div>
      <p>{card.callback_only ? "Our admissions team can call you" : "A counsellor can check with SR University and call you"}
        {card.phone_last4 ? " on the number ending in " + card.phone_last4 : ""}
        {card.callback_only ? "." : " as soon as there’s an update."}</p>
      {needName && <label>Your name
        <input name="name" autoComplete="name" required maxLength={80} placeholder="Full name" />
      </label>}
      {needPhone && <label>Mobile number
        <input name="phone" type="tel" inputMode="numeric" autoComplete="tel" required maxLength={18}
          placeholder="10-digit mobile number" />
      </label>}
      {error && <div role="alert">{error}</div>}
      <div className="buddy-update-actions">
        <button type="submit" disabled={!onSelect}>Request a call</button>
        <button type="button" onClick={() => {
          safeSession.setItem(dismissKey, card.offer_id);
          setDismissed(true);
        }}>Not now</button>
      </div>
    </form>
  );
}
