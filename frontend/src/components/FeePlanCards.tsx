import { useEffect, useMemo, useRef, useState } from "react";
import { AwardIcon, CheckIcon, RupeeIcon, ShareIcon, ShieldCheckIcon } from "./Icons";
import "./FeePlanCards.css";
import { useI18n } from "../i18n";
import { SemesterFeeTable } from "./SemesterFeeTable";
import {
  canCopyImage,
  copyCaption,
  copyImage,
  downloadBlob,
  renderFeeCardPng,
  shareFeeCardImage,
  type FeeImageModel,
} from "../utils/feeCardImage";

/**
 * Fee-plan cards, all filled by the ONE fee engine (app/sru_agent/fees.py, the 2027-28 fee circular) via the backend
 * (app/sru_agent/fee_plan.py and fees.special_concessions):
 *  * ConcessionsTableCard: the circular's special concessions as a table; pick one and apply it to your fee;
 *  * ConcessionFeeCard: one card with the tuition after the chosen concession and the proof note;
 *  * FeePlanCard: the complete first-year fee chart with a Share button (older chats);
 *  * FeeSummaryCard (v4.11.0): the fee evaluation agent's final card. Confirmed amounts and pending
 *    evaluations are kept apart: a special consideration is never shown as approved.
 *  * Fee stages (docs/99, 14 Dec 2026): the same calculator snapshot shown step by step. FeeTuitionCard (stage 1)
 *    shows the tuition per semester; FeeScheduleCard (stage 2) Semester 1, Semester 2 and the first-year total;
 *    FeeSummaryCard is stage 3, the complete breakdown. Nothing here is recalculated: every figure is the card's.
 */

type Select = (text: string) => void;

function amountValue(text: string): number {
  return Number(String(text || "").replace(/[^0-9]/g, "")) || 0;
}

/** The special concessions card: grouped (default) or the full table, as chosen in the admin panel. */
export function ConcessionsCard({ card, onSelect }: { card: any; onSelect?: Select }) {
  const data = card.data || card;
  if (data.mode === "grouped" && Array.isArray(data.groups) && data.groups.length > 0) {
    return <GroupedConcessionsCard card={card} onSelect={onSelect} />;
  }
  return <ConcessionsTableCard card={card} onSelect={onSelect} />;
}

function formatInr(amount: number): string {
  return `₹${amount.toLocaleString("en-IN")}`;
}

function buildConcessionSelectionMessage(picked: string[]): string {
  if (picked.length === 1) return `Apply the "${picked[0]}" concession to my fee`;
  return `Apply the ${picked.map((p) => `"${p}"`).join(" and ")} concessions to my fee`;
}

/** The engine tests a second concession against this programme's band. It never clips the first. */
function selectionPolicy(data: any) {
  const maxAllowed = Math.max(1, Number(data.max_concessions ?? 2));
  const band = Number(data.band_limit) || null;
  const hint = maxAllowed === 1
    ? "One special concession can apply to this programme."
    : band
      ? `A second concession applies only if the scholarship and both concessions together are at most ${formatInr(band)} a year. Otherwise, only the larger concession counts.`
      : "Select the applicable categories to check the programme’s concession rules.";
  return { maxAllowed, band, hint };
}

/**
 * Grouped picker (v4.12.0): five folded groups, one open at a time, so a student reads only the group that
 * may apply. "None of these apply" (during a fee evaluation) is one tap.
 */
export function GroupedConcessionsCard({ card, onSelect }: { card: any; onSelect?: Select }) {
  const data = card.data || card;
  const groups: { key: string; title: string; hint: string; private?: boolean; items: { category: string; per_year: string }[] }[] =
    useMemo(() => data.groups || [], [data.groups]);
  const scholarshipAmt = Number(data.scholarship_amount || 0);
  const { maxAllowed, band, hint } = selectionPolicy(data);

  const { t } = useI18n();
  const [open, setOpen] = useState<string | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [done, setDone] = useState<"" | "picked" | "none">("");
  const locked = done !== "";

  const amountByCategory = useMemo(() => {
    const map = new Map<string, number>();
    for (const g of groups) {
      for (const it of g.items) map.set(it.category, amountValue(it.per_year));
    }
    return map;
  }, [groups]);

  const selectedTotal = picked.reduce((sum, cat) => sum + (amountByCategory.get(cat) || 0), 0);
  const overCap = picked.length > 1 && band !== null && scholarshipAmt + selectedTotal > band;

  const toggle = (category: string) => {
    if (locked) return;
    setPicked((prev) => {
      if (prev.includes(category)) return prev.filter((c) => c !== category);
      if (prev.length >= maxAllowed) {
        return maxAllowed === 1 ? [category] : prev;
      }
      return [...prev, category];
    });
  };

  const apply = () => {
    if (picked.length === 0 || locked || !onSelect) return;
    setDone("picked");
    onSelect(buildConcessionSelectionMessage(picked));
  };
  const none = () => {
    if (locked || !onSelect) return;
    setDone("none");
    onSelect("None of these apply");
  };

  return (
    <div className="rich-card fp-card fp-concessions fp-grouped">
      <div className="card-header">
        <span className="card-badge">
          <AwardIcon size={14} /> Special concessions
        </span>
        <h4 className="card-title">{t("admissions.categories")}</h4>
      </div>
      <p className="fp-hint">
        Open a group to see its categories ({data.academic_year || "2027-28"}, per year). Each one is approved only
        after your proof is verified.{" "}
        {hint}
      </p>
      <div className="fp-groups">
        {groups.map((g) => {
          const isOpen = open === g.key;
          // "₹15,000" or "₹15,000–₹50,000": the group's range, lowest first (never an unordered list).
          const values = g.items.map((i) => amountValue(i.per_year)).filter((v) => v > 0);
          const lo = Math.min(...values);
          const hi = Math.max(...values);
          const byText = (v: number) => g.items.find((i) => amountValue(i.per_year) === v)?.per_year || "";
          const range = values.length === 0 ? "" : lo === hi ? byText(lo) : `${byText(lo)}–${byText(hi)}`;
          return (
            <div key={g.key} className={`fp-group${isOpen ? " is-open" : ""}`}>
              <button
                type="button"
                className="fp-group-head"
                aria-expanded={isOpen}
                onClick={() => setOpen(isOpen ? null : g.key)}
                disabled={locked && !g.items.some((i) => picked.includes(i.category))}
              >
                <span className="fp-group-title">
                  {data.labels?.[g.title] || g.title}
                  <span className="fp-group-hint">{data.labels?.[g.hint] || g.hint}</span>
                </span>
                <span className="fp-group-meta">
                  {range}
                  <svg className="fp-chevron" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <polyline points="6 9 12 15 18 9" />
                  </svg>
                </span>
              </button>
              {isOpen && (
                <div className="fp-group-body" role="group" aria-label={data.labels?.[g.title] || g.title}>
                  {g.private && (
                    <p className="fp-private-note">Private: pick only if it applies. You won't be asked about it.</p>
                  )}
                  {g.items.map((it) => {
                    const on = picked.includes(it.category);
                    const limitReached = !on && maxAllowed > 1 && picked.length >= maxAllowed;
                    return (
                      <button
                        type="button"
                        key={it.category}
                        role="checkbox"
                        aria-checked={on}
                        className={`fp-option${on ? " is-on" : ""}`}
                        onClick={() => toggle(it.category)}
                        disabled={(locked && !on) || limitReached}
                      >
                        <span className="fp-pick">
                          <span className="fp-radio" aria-hidden="true">
                            {on && <CheckIcon size={11} strokeWidth={3} />}
                          </span>
                          <span className="fp-cat">{data.labels?.[it.category] || it.category}</span>
                        </span>
                        <span className="fp-num">{it.per_year}</span>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })}
      </div>
      {picked.length > 0 && (
        <p className="fp-hint" style={{ marginTop: "8px" }}>
          {t("admissions.selected")} ({picked.length}/{maxAllowed}): {picked.map((c) => data.labels?.[c] || c).join(", ")}
          {overCap ? " — only the larger concession can apply." : ""}
        </p>
      )}
      {(data.all_categories || []).some((r: any) => r.selectable === false) && (
        <p className="fp-hint fp-hint-muted">
          Also on the circular, by recommendation only:{" "}
          {(data.all_categories || [])
            .filter((r: any) => r.selectable === false)
            .map((r: any) => `${data.labels?.[r.category] || r.category} (${r.per_year})`)
            .join("; ")}
          .
        </p>
      )}
      <div className="agent-card-footer fp-footer">
        {picked.length > 0 && (
          <button type="button" className="agent-card-map-btn fp-apply" onClick={apply} disabled={locked || !onSelect}>
            {done === "picked" ? (
              <>
                <CheckIcon size={14} /> {t("admissions.selected")}
              </>
            ) : (
              t(picked.length === 1 ? "admissions.applyOne" : "admissions.applyMany", { n: String(picked.length) })
            )}
          </button>
        )}
        {data.allow_none && (
          <button type="button" className="card-more-btn fp-none" onClick={none} disabled={locked || !onSelect}>
            {done === "none" ? (
              <>
                <CheckIcon size={14} /> None apply
              </>
            ) : (
              t("contact.none")
            )}
          </button>
        )}
      </div>
    </div>
  );
}

export function ConcessionsTableCard({ card, onSelect }: { card: any; onSelect?: Select }) {
  const data = card.data || card;
  const { t } = useI18n();
  // Categories granted only on a recommendation (not claimable by a student) are listed under the table.
  const rows: { category: string; per_year: string }[] = useMemo(
    () =>
      [...(data.all_categories || [])]
        .filter((r: any) => r.selectable !== false)
        .sort((a: any, b: any) => amountValue(b.per_year) - amountValue(a.per_year)),
    [data.all_categories]
  );
  const byRecommendation: { category: string; per_year: string }[] = (data.all_categories || []).filter(
    (r: any) => r.selectable === false
  );
  const { maxAllowed, hint } = selectionPolicy(data);
  const [picked, setPicked] = useState<string[]>([]);
  const [applied, setApplied] = useState(false);

  const toggle = (category: string) => {
    if (applied) return;
    setPicked((prev) => {
      if (prev.includes(category)) return prev.filter((c) => c !== category);
      if (prev.length >= maxAllowed) {
        return maxAllowed === 1 ? [category] : prev;
      }
      return [...prev, category];
    });
  };

  const apply = () => {
    if (picked.length === 0 || applied || !onSelect) return;
    setApplied(true);
    onSelect(buildConcessionSelectionMessage(picked));
  };

  return (
    <div className="rich-card fp-card fp-concessions">
      <div className="card-header">
        <span className="card-badge">
          <AwardIcon size={14} /> Special concessions
        </span>
        <h4 className="card-title">
          {rows.length} categories · per year · {data.academic_year || "2027-28"}
        </h4>
      </div>
      <p className="fp-hint">
        {hint}
      </p>
      <div className="fp-table-wrap">
        <table className="fp-table fp-select-table">
          <thead>
            <tr>
              <th scope="col">Category</th>
              <th scope="col" className="fp-num">Per year</th>
            </tr>
          </thead>
          <tbody role="group" aria-label="Special concession categories">
            {rows.map((r) => {
              const on = picked.includes(r.category);
              const limitReached = !on && maxAllowed > 1 && picked.length >= maxAllowed;
              return (
                <tr
                  key={r.category}
                  role="checkbox"
                  aria-checked={on}
                  tabIndex={applied || limitReached ? -1 : 0}
                  className={`fp-select-row${on ? " is-on" : ""}${applied || limitReached ? " is-locked" : ""}`}
                  onClick={() => !limitReached && toggle(r.category)}
                  onKeyDown={(e) => {
                    if (applied || limitReached) return;
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      toggle(r.category);
                    }
                  }}
                >
                  <td>
                    <span className="fp-pick">
                      <span className="fp-radio" aria-hidden="true">
                        {on && <CheckIcon size={11} strokeWidth={3} />}
                      </span>
                      <span className="fp-cat">{data.labels?.[r.category] || r.category}</span>
                    </span>
                  </td>
                  <td className="fp-num">{r.per_year}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {byRecommendation.length > 0 && (
        <p className="fp-hint fp-hint-muted">
          Also on the circular, by recommendation only:{" "}
          {byRecommendation.map((r) => `${data.labels?.[r.category] || r.category} (${r.per_year})`).join("; ")}.
        </p>
      )}
      <div className="agent-card-footer fp-footer">
        <button
          type="button"
          className="agent-card-map-btn fp-apply"
          onClick={apply}
          disabled={picked.length === 0 || applied || !onSelect}
        >
          {applied ? (
            <>
              <CheckIcon size={14} /> {t("admissions.selected")}
            </>
          ) : picked.length > 0 ? (
            t(picked.length === 1 ? "admissions.applyOne" : "admissions.applyMany", { n: String(picked.length) })
          ) : (
            "Select a category"
          )}
        </button>
        <span className="agent-card-source-tag">
          Each concession needs valid proof, verified by the Admissions Office.
        </span>
      </div>
    </div>
  );
}

export function ConcessionFeeCard({ card }: { card: any }) {
  const d = card.data || {};
  return (
    <div className="rich-card fp-card fp-concession-fee">
      <div className="card-header">
        <span className="card-badge fp-badge-green">
          <ShieldCheckIcon size={14} /> Fee with concession
        </span>
        <h4 className="card-title">
          {d.program} · {d.academic_year}
        </h4>
      </div>
      <div className="fp-hero">
        <span className="fp-hero-label">First year with this concession</span>
        <span className="fp-hero-amount">{d.first_year_total || d.tuition_after_concession}</span>
        {d.sem1_payable && (
          <span className="fp-hero-sub">
            Semester 1 {d.sem1_payable} · Semester 2 {d.sem2_payable}
          </span>
        )}
      </div>
      <dl className="fp-lines">
        <div>
          <dt>Tuition (first year)</dt>
          <dd>{d.tuition}</dd>
        </div>
        <div className="is-discount">
          <dt>{d.concession}</dt>
          <dd>− {d.concession_amount}</dd>
        </div>
        <div className="is-total">
          <dt>Tuition for the year</dt>
          <dd>{d.tuition_after_concession}</dd>
        </div>
      </dl>
      {d.semester_note && <p className="fp-hint">{d.semester_note}</p>}
      {d.merit_percent ? (
        <p className="fp-merit">
          Your <strong>{d.merit_percent}% merit scholarship</strong> brings tuition to{" "}
          <strong>{d.tuition_after_merit}</strong>. {d.combine_note}
        </p>
      ) : null}
      <div className="fp-proof" role="note">
        <ShieldCheckIcon size={16} />
        <span>{d.proof_note}</span>
      </div>
    </div>
  );
}

export function FeePlanCard({ card }: { card: any }) {
  const d = useMemo(() => card.data || {}, [card.data]);
  const rows: any[] = useMemo(() => d.rows || [], [d.rows]);
  const imageModel = useMemo<FeeImageModel>(() => {
    const merit = rows.find((r) => r.kind === "discount" && /scholarship/i.test(r.item || ""));
    return {
      heading: "Fee estimate",
      program: d.program || "",
      specialization: d.specialization || undefined,
      academicYear: d.academic_year,
      scholarship: merit ? `${merit.item} (${merit.amount})` : undefined,
      semesters: semestersOf(d),
      confirmed: d.first_year_total ? { label: "First-year payable", value: d.first_year_total } : undefined,
      pendingTotal: d.concession?.total_if_approved
        ? { label: `With ${d.concession.label} concession, if approved`, value: d.concession.total_if_approved }
        : undefined,
      notes: [d.course_total && d.duration_years ? `Full course (${d.duration_years} years): ${d.course_total}` : ""]
        .filter(Boolean),
    };
  }, [d, rows]);

  return (
    <div className="rich-card fp-card fp-plan">
      <div className="card-header">
        <span className="card-badge">
          <RupeeIcon size={14} /> Fee chart
        </span>
        <h4 className="card-title">
          {d.program} · {d.academic_year} · first year
        </h4>
      </div>
      <div className="fp-table-wrap">
        <table className="fp-table">
          <thead>
            <tr>
              <th scope="col">Item</th>
              <th scope="col" className="fp-num">Amount</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.item} className={r.kind === "discount" ? "is-discount" : undefined}>
                <td>
                  <span className="fp-cat">{r.item}</span>
                  {r.note && <span className="fp-note">{r.note}</span>}
                </td>
                <td className="fp-num">{r.amount}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="is-total">
              <th scope="row">First-year total</th>
              <td className="fp-num">{d.first_year_total}</td>
            </tr>
            {d.concession && (
              <tr className="is-concession">
                <th scope="row">
                  With {d.concession.label} concession <span className="fp-note">if approved</span>
                </th>
                <td className="fp-num">{d.concession.total_if_approved}</td>
              </tr>
            )}
          </tfoot>
        </table>
      </div>
      {Array.isArray(d.semesters) && d.semesters.length > 0 && (
        <div className="fp-sem-block">
          <SemesterFeeTable semesters={d.semesters} caption="Semester by semester" compact />
        </div>
      )}
      <ul className="fp-foot-notes">
        {d.course_total && d.duration_years && (
          <li>
            Full course ({d.duration_years} years): {d.course_total}
          </li>
        )}
        {d.not_included?.length > 0 && <li>Not included: {d.not_included.join(", ")}.</li>}
        {d.concession?.note && <li>{d.concession.note}</li>}
      </ul>
      <div className="agent-card-footer fp-footer">
        <FeeCardShare model={imageModel} fileName="sru-fee-estimate.png" title={`SR University fee estimate: ${d.program}`} />
        <span className="agent-card-source-tag">Source: SR University fee circular, {d.academic_year}.</span>
      </div>
    </div>
  );
}

/**
 * "Share fee card" (v4.17.1): shares the card as a PNG image (exact card data) with a short caption through the
 * phone's share sheet. Where a browser or embedded frame cannot share files, it offers Download / Copy caption /
 * Copy image instead, and says exactly what happened (an image is never reported as shared when it was not).
 */
function FeeCardShare({ model, fileName, title }: { model: FeeImageModel; fileName: string; title: string }) {
  const blobRef = useRef<Blob | null>(null);
  const [panel, setPanel] = useState(false);
  const [status, setStatus] = useState("");
  const key = JSON.stringify(model);
  useEffect(() => {
    // Rendered ahead, so a tap can open the share sheet at once (the browser allows it only right after a tap).
    let alive = true;
    blobRef.current = null;
    const t = window.setTimeout(() => {
      renderFeeCardPng(model)
        .then((b) => {
          if (alive) blobRef.current = b;
        })
        .catch(() => {});
    }, 250);
    return () => {
      alive = false;
      window.clearTimeout(t);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const blob = async (): Promise<Blob | null> => {
    if (blobRef.current) return blobRef.current;
    try {
      blobRef.current = await renderFeeCardPng(model);
      return blobRef.current;
    } catch {
      return null;
    }
  };
  const flash = (text: string) => {
    setStatus(text);
    window.setTimeout(() => setStatus(""), 3200);
  };
  const onShare = async () => {
    setStatus("");
    const b = await blob();
    if (!b) {
      setPanel(true);
      flash("Couldn't create the image on this device.");
      return;
    }
    const outcome = await shareFeeCardImage(b, fileName, title);
    if (outcome === "shared") flash("Fee card shared.");
    else if (outcome === "cancelled") return; // closed the share sheet: nothing to say
    else setPanel(true);
  };
  const onDownload = async () => {
    const b = await blob();
    flash(b && downloadBlob(b, fileName) ? "Fee card downloaded." : "Couldn't download the image.");
  };
  const onCopyCaption = async () => flash((await copyCaption()) ? "Caption copied." : "Couldn't copy the caption.");
  const onCopyImage = async () => {
    const b = await blob();
    flash(b && (await copyImage(b)) ? "Image copied. Paste it into WhatsApp." : "Couldn't copy the image.");
  };

  return (
    <>
      <button type="button" className="agent-card-map-btn" onClick={onShare} aria-label="Share this fee card as an image">
        <ShareIcon size={14} /> Share fee card
      </button>
      {panel && (
        <div className="fp-share-panel" role="group" aria-label="Fee card sharing options">
          <span className="fp-share-panel-note">Sharing the image directly isn't available here. You can:</span>
          <button type="button" className="fp-share-option" onClick={onDownload}>
            Download fee card
          </button>
          <button type="button" className="fp-share-option" onClick={onCopyCaption}>
            Copy caption
          </button>
          {canCopyImage() && (
            <button type="button" className="fp-share-option" onClick={onCopyImage}>
              Copy image
            </button>
          )}
        </div>
      )}
      {status && (
        <span className="agent-card-source-tag" role="status">
          {status}
        </span>
      )}
    </>
  );
}

function semestersOf(d: any) {
  return Array.isArray(d.semesters) ? d.semesters : undefined;
}

const STATUS_TEXT: Record<string, string> = {
  pending: "Pending verification",
  estimated: "Estimate",
};

export function FeeSummaryCard({ card }: { card: any }) {
  const { t } = useI18n();
  const d = useMemo(() => card.data || {}, [card.data]);
  const rows: any[] = useMemo(() => d.rows || [], [d.rows]);
  const sems: any[] = semestersOf(d) || [];
  const sch = useMemo(() => d.scholarship || {}, [d.scholarship]);
  const cons = d.special_consideration || {};
  const pending: string[] = useMemo(() => d.pending || [], [d.pending]);
  const imageModel = useMemo<FeeImageModel>(
    () => ({
      heading: "Fee summary",
      program: d.course || d.program || "",
      specialization: d.specialization || undefined,
      academicYear: d.academic_year,
      scholarship: sch.label || undefined,
      semesters: semestersOf(d),
      confirmed: d.payable_confirmed ? { label: "First-year total (Semester 1 + Semester 2)", value: d.payable_confirmed } : undefined,
      pendingTotal: d.payable_after_approval
        ? { label: "If pending concessions are approved", value: d.payable_after_approval }
        : undefined,
      pending,
      notes: [d.course_total && d.duration_years
        ? `Full course (${d.duration_years} years, as things stand): ${d.course_total}` : ""].filter(Boolean),
    }),
    [d, sch, pending]
  );

  return (
    <div className="rich-card fp-card fp-summary">
      <div className="card-header">
        <span className="card-badge">
          <RupeeIcon size={14} /> Your fee summary
        </span>
        <h4 className="card-title">{d.course || d.program}</h4>
      </div>
      <p className="fp-meta">
        {d.academic_year} · first year · <strong>{d.category}</strong>
      </p>

      {/* 15 Dec 2026 (owner): the fee is paid semester by semester, so the headline is Semester 1 and Semester 2,
          never the two semesters added up as "payable now". The first-year total is shown under them. */}
      {sems.length > 0 ? (
        <div className="fp-sem-tiles fp-sem-tiles--summary">
          {sems.map((sem: any) => (
            <div className="fp-sem-tile" key={sem.semester}>
              <span className="fp-sem-tile-label">Semester {sem.semester}</span>
              <span className="fp-sem-tile-amount">{sem.total}</span>
            </div>
          ))}
        </div>
      ) : null}
      <div className="fp-year-total">
        <span>{t(sems.length > 1 ? "admissions.totalSem" : "admissions.total")}</span>
        <strong>{d.payable_confirmed}</strong>
      </div>
      {d.payable_after_approval && (
        <p className="fp-stage-muted">
          {t("admissions.afterApproval")} <strong>{d.payable_after_approval}</strong>
        </p>
      )}

      {d.semesters_after_approval?.length > 0 && (
        <details className="fp-sem-block">
          <summary>{t("admissions.estimate")}</summary>
          <SemesterFeeTable semesters={d.semesters_after_approval} caption="Subject to university approval" compact />
        </details>
      )}
      {sems.length > 0 && (
        <div className="fp-sem-block">
          <SemesterFeeTable semesters={sems} caption="What each semester includes" compact />
        </div>
      )}

      <div className="fp-table-wrap">
        <table className="fp-table">
          <thead>
            <tr>
              <th scope="col">Item</th>
              <th scope="col" className="fp-num">Amount</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr
                key={`${r.item}-${i}`}
                className={r.kind === "discount" ? "is-discount" : r.kind === "pending" ? "is-pending" : undefined}
              >
                <td>
                  <span className="fp-cat">{r.item}</span>
                  {r.kind === "pending" && (
                    <span className="fp-pill fp-pill--pending">{STATUS_TEXT[r.status] || "Pending"}</span>
                  )}
                  {r.kind === "discount" && <span className="fp-pill fp-pill--ok">Applied</span>}
                  {r.note && <span className="fp-note">{r.note}</span>}
                </td>
                <td className="fp-num">{r.amount}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row">Applied discounts</th>
              <td className="fp-num">{d.total_approved_concessions}</td>
            </tr>
            <tr className="is-total">
              <th scope="row">First-year total</th>
              <td className="fp-num">{d.payable_confirmed}</td>
            </tr>
          </tfoot>
        </table>
      </div>

      <dl className="fp-status-list">
        {d.tuition_after_merit && (
          <div>
            <dt>{sch.status === "applied" ? "Tuition after merit scholarship" : "Tuition before pending approvals"}</dt>
            <dd>{d.tuition_after_merit}</dd>
          </div>
        )}
        {d.transport_notice && <div><dt>University bus</dt><dd>{d.transport_notice} Excluded from totals.</dd></div>}
        <div>
          <dt>Academic scholarship</dt>
          <dd>{sch.label}</dd>
        </div>
        <div>
          <dt>Special consideration</dt>
          <dd>{cons.category ? `${cons.category}: ${cons.label}` : cons.label}</dd>
        </div>
      </dl>

      {pending.length > 0 && (
        <div className="fp-proof" role="note">
          <ShieldCheckIcon size={16} />
          <div>
            <strong>Still open</strong>
            <ul className="fp-pending-list">
              {pending.map((p) => (
                <li key={p}>{p}</li>
              ))}
            </ul>
          </div>
        </div>
      )}
      {d.combine_note && <p className="fp-merit">{d.combine_note}</p>}
      <ul className="fp-foot-notes">
        {d.course_total && d.duration_years && (
          <li>
            Full course ({d.duration_years} years, as things stand): {d.course_total}
          </li>
        )}
        {Array.isArray(d.flags) && d.flags.map((f: string) => <li key={f}>{f}</li>)}
        <li>Books and personal expenses are not included.</li>
      </ul>

      <div className="agent-card-footer fp-footer">
        <FeeCardShare model={imageModel} fileName="sru-fee-summary.png" title={`SR University fee summary: ${d.program}`} />
        <span className="agent-card-source-tag">Source: SR University fee circular, {d.academic_year}.</span>
      </div>
    </div>
  );
}

/* ---------- fee stages (docs/99, 14 Dec 2026) ---------- */

/** Notes shared by stages 1 and 2: what is still pending is never shown as deducted. */
function pendingNotes(d: any): string[] {
  const notes: string[] = [];
  if (d.scholarship?.status === "estimated") {
    notes.push("Your scholarship is an estimate until your final marksheet, so it isn't deducted yet.");
  }
  if (d.special_consideration?.status === "pending") {
    notes.push("Your special concession is pending verification, so it isn't deducted yet.");
  }
  return notes;
}

function StageNotes({ notes }: { notes: string[] }) {
  if (!notes.length) return null;
  return (
    <div className="fp-stage-pending" role="note">
      {notes.map((n) => (
        <p key={n}>{n}</p>
      ))}
    </div>
  );
}

function StageFooter({ d }: { d: any }) {
  return (
    <div className="agent-card-footer fp-footer">
      <span className="agent-card-source-tag">Source: SR University fee circular, {d.academic_year}.</span>
    </div>
  );
}

/** Stage 1 uses only the confirmed semester tuition from the shared snapshot. */
export function FeeTuitionCard({ card }: { card: any }) {
  const d = card.data || {};
  const tuition = d.semester_tuition || {};
  const status = d.scholarship?.status;
  const hero = (Array.isArray(tuition.confirmed) && tuition.confirmed[0]) || tuition.standard;
  const struck = status === "applied" && tuition.standard && tuition.standard !== hero ? tuition.standard : null;
  const included =
    status === "applied"
      ? "Merit scholarship included"
      : status === "not_evaluated"
        ? "Scholarship not checked yet: share your marks to check it"
        : null;
  return (
    <div className="rich-card fp-card fp-stage fp-stage--tuition">
      <div className="card-header">
        <span className="card-badge">
          <RupeeIcon size={14} /> {d.scenario ? "What-if estimate" : "Your tuition fee"}
        </span>
        <h4 className="card-title">{d.course || d.program}</h4>
      </div>
      <p className="fp-meta">Academic year {d.academic_year}</p>

      <div className="fp-stage-hero">
        {struck && (
          <span className="fp-stage-was">
            <span className="sr-only">Standard tuition: </span>
            <s>{struck}</s>
          </span>
        )}
        {struck && <span className="sr-only">Your tuition: </span>}
        <span className="fp-stage-amount">{hero}</span>
        <span className="fp-stage-unit">Semester 1 · Tuition only</span>
      </div>

      {included && (
        <p className={status === "applied" ? "fp-stage-ok" : "fp-stage-muted"}>
          {status === "applied" && <CheckIcon size={14} />}
          {included}
        </p>
      )}
      <StageNotes notes={pendingNotes(d)} />
      <ul className="fp-stage-lines">
        <li>Other mandatory charges are additional.</li>
        <li>Subject to university verification.</li>
      </ul>
      <StageFooter d={d} />
    </div>
  );
}

/** Stage 2: what is paid each semester in the first year, and the first-year total. */
export function FeeScheduleCard({ card }: { card: any }) {
  const d = card.data || {};
  const sems: any[] = semestersOf(d) || [];
  const extras = [d.hostel_label ? `your hostel (${d.hostel_label})` : ""]
    .filter(Boolean)
    .join(" and ");
  return (
    <div className="rich-card fp-card fp-stage fp-stage--schedule">
      <div className="card-header">
        <span className="card-badge">
          <RupeeIcon size={14} /> Payment schedule
        </span>
        <h4 className="card-title">{d.course || d.program}</h4>
      </div>
      <p className="fp-meta">Academic year {d.academic_year} · first year</p>

      <div className="fp-sem-tiles">
        {sems.map((sem) => (
          <div className="fp-sem-tile" key={sem.semester}>
            <span className="fp-sem-tile-label">Semester {sem.semester}</span>
            <span className="fp-sem-tile-amount">{sem.total}</span>
          </div>
        ))}
      </div>
      <div className="fp-year-total">
        <span>First-year total</span>
        <strong>{d.payable_confirmed}</strong>
      </div>
      {d.payable_after_approval && (
        <p className="fp-stage-muted">
          If the pending items are approved: <strong>{d.payable_after_approval}</strong> (estimate)
        </p>
      )}
      <StageNotes notes={pendingNotes(d)} />
      <ul className="fp-stage-lines">
        <li>Includes applicable mandatory university charges{extras ? ` and ${extras}` : ""}.</li>
        <li>Subject to university verification.</li>
      </ul>
      <StageFooter d={d} />
    </div>
  );
}
