import { useState, type FormEvent } from "react";
import { cleanPhone } from "../utils/studentProfile";
import { safeSession } from "../utils/safeStorage";
import { FOLLOWUP_DISMISSED_KEY, isFollowupSuppressed, startFollowupCooldown } from "../utils/followupCooldown";
import { useI18n } from "../i18n";
import { PhoneIcon } from "./Icons";
import "./CounsellorUpdate.css";

type Offer = {
  offer_id: string;
  callback_only?: boolean;
  requested?: boolean;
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
  const { t } = useI18n();
  const [dismissed, setDismissed] = useState(() => isFollowupSuppressed(card.offer_id, card.callback_only || card.requested, safeSession));
  const [error, setError] = useState("");
  const [enteredName, setEnteredName] = useState("");
  if (dismissed || !card.offer_id || !Array.isArray(card.missing)) return null;
  const needName = card.missing.includes("name");
  const needPhone = card.missing.includes("phone");

  function request(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!onSelect) return;
    const fields = new FormData(event.currentTarget);
    const name = enteredName || String(fields.get("name") || "").trim();
    const phone = cleanPhone(String(fields.get("phone") || ""));
    if (needName && (name.length < 2 || /[0-9<>@]/.test(name))) {
      setError("followup.invalidName");
      return;
    }
    if (needName && needPhone && !enteredName) {
      setEnteredName(name);
      setError("");
      return;
    }
    if (needPhone && !phone) {
      setError("followup.invalidPhone");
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
    <form className="buddy-update" aria-label={t("followup.form")} onSubmit={request}>
      <div className="buddy-update-title"><PhoneIcon size={17} />
        {t(card.callback_only ? "followup.call" : "followup.title")}</div>
      <p>{card.phone_last4
        ? t(card.callback_only ? "followup.directSaved" : "followup.offerSaved", { last4: card.phone_last4 })
        : t(card.callback_only ? "followup.direct" : "followup.offer")}</p>
      {needName && !enteredName && <label>{t("followup.name")}
        <input name="name" autoComplete="name" required maxLength={80} placeholder={t("followup.fullName")} />
      </label>}
      {needPhone && (!needName || enteredName) && <label>{t("followup.mobile")}
        <input name="phone" type="tel" inputMode="numeric" autoComplete="tel" required maxLength={18}
          placeholder={t("followup.digits")} />
      </label>}
      {error && <div role="alert">{t(error)}</div>}
      <div className="buddy-update-actions">
        <button type="submit" disabled={!onSelect}>
          {t(needName && needPhone && !enteredName ? "home_state_form.continue" : "followup.request")}
        </button>
        <button type="button" onClick={() => {
          safeSession.setItem(FOLLOWUP_DISMISSED_KEY, card.offer_id);
          startFollowupCooldown(undefined, safeSession);
          setDismissed(true);
        }}>{t("followup.dismiss")}</button>
      </div>
    </form>
  );
}
