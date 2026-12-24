import { useId, useState, type Ref } from "react";
import { onPhone, sixDigits } from "../../utils/staffCode";

type Props = {
  value: string;
  onChange: (digits: string) => void;
  box?: Ref<HTMLInputElement>;
  /** Told when the clipboard holds no code. */
  onProblem: (message: string) => void;
};

/** The box for the 6 digits. On a phone a tap on the code in the app copies it, so here one tap pastes it. */
export default function StaffCode({ value, onChange, box, onProblem }: Props) {
  const id = useId();
  const [canPaste] = useState(() => onPhone() && !!navigator.clipboard?.readText);
  const paste = async () => {
    const digits = sixDigits(await navigator.clipboard.readText().catch(() => ""));
    if (digits.length === 6) onChange(digits);
    onProblem(digits.length === 6 ? "" : "No code to paste yet. In the app, tap the 6 digits to copy them.");
  };
  return (
    <div className="staff-field">
      <label htmlFor={id}>Authenticator code</label>
      <span className="staff-reveal">
        <input
          id={id}
          ref={box}
          required
          pattern="[0-9]{6}"
          className="staff-code"
          inputMode="numeric"
          autoComplete="one-time-code"
          enterKeyHint="done"
          placeholder="000000"
          value={value}
          onChange={(e) => onChange(sixDigits(e.target.value))}
        />
        {canPaste && (
          <button type="button" aria-label="Paste code" onClick={paste}>
            Paste
          </button>
        )}
      </span>
    </div>
  );
}
