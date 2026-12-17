/** The "Preview application" button under the latest fee card (application preview, src/config/applicationPreview.ts). */
import { APPLICATION_PREVIEW, inr, previewFee } from "../../config/applicationPreview";
import "./ApplicationPreview.css";

export default function ApplyCta({ done, onClick }: { done: boolean; onClick: () => void }) {
  return (
    <button type="button" className="ap-cta" onClick={onClick}>
      <span className="ap-cta-badge">{done ? "✓" : `${APPLICATION_PREVIEW.discountPercent}% off`}</span>
      <span className="ap-cta-text">
        {done ? (
          <>
            <strong>View my registration</strong>
            <span>Preview</span>
          </>
        ) : (
          <>
            <strong>Preview application</strong>
            <span>Registration fee {inr(previewFee())} instead of {inr(APPLICATION_PREVIEW.originalFee)} · Preview</span>
          </>
        )}
      </span>
      <svg className="ap-cta-arrow" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true">
        <path d="M9 6l6 6-6 6" />
      </svg>
    </button>
  );
}
