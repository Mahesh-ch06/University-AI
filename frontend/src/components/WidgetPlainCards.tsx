/**
 * The widget shows answers as text and tables, not informational cards (15 Dec 2026, docs/101 Phase 4).
 *
 * In the widget (html[data-surface="widget"]) only:
 *  - cards that repeat what the answer already says are not shown (WIDGET_TEXT_ONLY);
 *  - the programme comparison and the library's hours and figures are plain tables in the chat's one table style;
 *  - the placement card is the three-year highest-package poster, tap to view it full size, with three headline
 *    figures and the offers-by-company table under it (16 Dec 2026, owner: "for placements the visual is more
 *    important than the text"; "the table should be also there");
 *  - the admissions contact card is a row of plain action buttons.
 * Forms, fee cards, programme buttons, videos, event photos and the application preview stay as they are, and the
 * full website keeps every card.
 */
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import MarkdownContent from "./MarkdownContent";
import { admissionsContact, placementMarkdown, posterAlt, posterStats } from "./widgetSurface";

const LABELS: Record<string, string> = {
  comparison: "Programme comparison",
  library_showcase: "SR University Library",
};

/** A card shown as a plain table in the chat's one table style (comparison, library, offers by company). */
export function PlainTable({ card, md }: { card: any; md: string }) {
  if (!md) return null;
  return (
    <div className="widget-plain-block" aria-label={card?.title || LABELS[card?.type] || "Details"}>
      <MarkdownContent content={md} />
    </div>
  );
}

export function ContactActions({ card }: { card: any }) {
  const d = card?.data || {};
  const { admissionsNum, admissionsClean, whatsappUrl } = admissionsContact(d);
  return (
    <div className="widget-plain-block">
      <div className="widget-actions-row" role="group" aria-label="Apply or contact SR University admissions">
        {d.apply_online && (
          <a href={d.apply_online} target="_blank" rel="noopener noreferrer" className="widget-action is-primary">
            Apply online
          </a>
        )}
        <a href={whatsappUrl} target="_blank" rel="noopener noreferrer" className="widget-action">
          WhatsApp
        </a>
        <a href={`tel:${admissionsClean}`} className="widget-action">
          Call {admissionsNum}
        </a>
        {d.email && (
          <a href={`mailto:${d.email}`} className="widget-action">
            {d.email}
          </a>
        )}
      </div>
      {d.visit_phone && <p className="widget-plain-note">Campus visit helpline (call or WhatsApp): {d.visit_phone}</p>}
    </div>
  );
}

const POSTER = "/placements-three-years.png";

/** The placement answer's picture: the poster (tap to view it full size), three headline figures, then the offers by
 * company as a table (left out when the reply already lists them: card.offers_in_text, set by surfaceCards). */
export function PlacementPoster({ card }: { card: any }) {
  const [open, setOpen] = useState(false);
  const opener = useRef<HTMLButtonElement>(null);
  const closer = useRef<HTMLButtonElement>(null);
  const src = card?.image_url || POSTER;
  const alt = posterAlt(card);
  const stats = posterStats(card);
  const offers = card?.offers_in_text ? "" : placementMarkdown(card);

  useEffect(() => {
    if (!open) return;
    closer.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setOpen(false);
      opener.current?.focus();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  const close = () => {
    setOpen(false);
    opener.current?.focus();
  };

  return (
    <figure className="widget-poster" aria-label="Placement highlights">
      <button
        ref={opener}
        type="button"
        className="widget-poster-open"
        onClick={() => setOpen(true)}
        aria-label="View the placement poster full size"
      >
        <img src={src} alt={alt} width={1020} height={525} loading="lazy" decoding="async" />
      </button>
      <figcaption className="widget-poster-caption">
        {stats.length > 0 && (
          <ul className="widget-poster-stats">
            {stats.map((s) => (
              <li key={s.label}>
                <strong>{s.value}</strong>
                <span>{s.label}</span>
              </li>
            ))}
          </ul>
        )}
        {offers && (
          <div className="widget-poster-offers">
            <MarkdownContent content={offers} />
          </div>
        )}
        <p className="widget-plain-note">As reported by SR University · Tap the poster to see it full size.</p>
      </figcaption>
      {open &&
        createPortal(
          <div className="widget-poster-viewer" role="dialog" aria-modal="true" aria-label="Placement poster" onClick={close}>
            <img src={src} alt={alt} onClick={(e) => e.stopPropagation()} />
            <button ref={closer} type="button" className="widget-poster-close" onClick={close}>
              Close
            </button>
          </div>,
          document.body,
        )}
    </figure>
  );
}
