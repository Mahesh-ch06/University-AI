/** Under the newest answer that leads to admission: register, or go on with the application (docs/126). */
import type { Registered } from "../../services/registration";
import "./RegisterButton.css";

export default function RegisterButton({ registered, onClick }: { registered: Registered | null; onClick: () => void }) {
  return (
    <button type="button" className="register-button" data-engage="apply" onClick={onClick}>
      <span>
        <strong>{registered ? "Continue my application" : "Register with SR University"}</strong>
        <small>{registered ? registered.system_id || registered.course : "Start your application and pay online"}</small>
      </span>
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true">
        <path d="M9 6l6 6-6 6" />
      </svg>
    </button>
  );
}
