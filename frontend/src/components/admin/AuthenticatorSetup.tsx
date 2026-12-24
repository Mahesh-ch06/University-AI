import { useMemo, useState } from "react";
import { encode } from "uqr";

/** Drawn in the page: the private key never goes to a QR code website. */
function QrCode({ value }: { value: string }) {
  const { size, path } = useMemo(() => {
    const code = encode(value, { ecc: "M", border: 4 });
    const path = code.data
      .flatMap((row, y) => row.map((dark, x) => (dark ? `M${x} ${y}h1v1h-1z` : "")))
      .join("");
    return { size: code.size, path };
  }, [value]);
  return (
    <svg
      className="staff-qr"
      role="img"
      aria-label="QR code for your authenticator app"
      viewBox={`0 0 ${size} ${size}`}
      shapeRendering="crispEdges"
    >
      <rect width={size} height={size} fill="#fff" />
      <path d={path} fill="#000" />
    </svg>
  );
}

export default function AuthenticatorSetup({ secret, uri }: { secret: string; uri?: string | null }) {
  const [copied, setCopied] = useState(false);
  const copy = () =>
    navigator.clipboard
      ?.writeText(secret)
      .then(() => setCopied(true))
      .catch(() => undefined);
  return (
    <div className="staff-inset">
      <b>Set up your authenticator</b>
      {uri && (
        <>
          <ol className="staff-steps">
            <li>
              Open Google Authenticator, Microsoft Authenticator or a similar app
              on your phone.
            </li>
            <li>Tap + and scan this QR code.</li>
            <li>
              Type the 6 digits it shows into <b>Authenticator code</b> below.
            </li>
          </ol>
          <QrCode value={uri} />
          <a className="staff-otp" href={uri}>
            Open the app on this phone
          </a>
        </>
      )}
      <details open={!uri}>
        <summary>{uri ? "Can’t scan? Type the key instead" : "Setup key"}</summary>
        <p>
          Add a time-based account in your authenticator app and enter this key.
        </p>
        <div className="staff-key">
          <code>{secret}</code>
          <button type="button" className="staff-link" onClick={copy}>
            {copied ? "Copied" : "Copy key"}
          </button>
        </div>
      </details>
      <p>Keep the QR code and the key private.</p>
    </div>
  );
}
