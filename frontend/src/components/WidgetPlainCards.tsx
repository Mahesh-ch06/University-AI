/**
 * The widget shows answers as text and tables, not informational cards (15 Dec 2026, docs/101 Phase 4).
 *
 * In the widget (html[data-surface="widget"]) only:
 *  - cards that repeat what the answer already says are not shown (WIDGET_TEXT_ONLY);
 *  - the programme comparison, the library's hours and figures and the offers by company are plain tables in the
 *    chat's one table style;
 *  - the admissions contact card is a row of plain action buttons.
 * Forms, fee cards, programme buttons, videos, event photos and the application preview stay as they are, and the
 * full website keeps every card.
 */
import MarkdownContent from "./MarkdownContent";
import { admissionsContact } from "./widgetSurface";

const LABELS: Record<string, string> = {
  comparison: "Programme comparison",
  library_showcase: "SR University Library",
  placement_highlights: "Placement offers by company",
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
