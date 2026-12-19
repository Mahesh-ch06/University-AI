import React, { useEffect, useMemo, useState } from "react";
import { UNIVERSITY_CONFIG } from "../config/university";
import {
  CalculatorIcon,
  AwardIcon,
  BoltIcon,
  CalendarIcon,
  PinIcon,
  FlaskIcon,
  HeartHandIcon,
  MessageSquareIcon,
  CloseIcon,
  ShieldCheckIcon,
  CheckIcon,
  InfoIcon,
} from "./Icons";
import { createLead, calculateAgentFee, fetchFeeConfig } from "../services/api";
import {
  calculateParams,
  estimateFromBackend,
  estimateFromConfig,
  inr,
  matchSlab,
  parseScore,
  scholarshipStartText,
} from "../utils/feeCalculator";
import type { Estimate, FeeConfig } from "../utils/feeCalculator";
import { getSessionId } from "../hooks/useSession";
import { cleanPhone, saveStudentDetails } from "../utils/studentProfile";
import "./ScholarshipCalculatorModal.css";
import { SemesterFeeTable } from "./SemesterFeeTable";
import { safeLocal, safeSession } from "../utils/safeStorage";

/*
 * Fee & Scholarship Calculator.
 *
 * This component holds NO fee amounts and does NO fee arithmetic. Every rupee comes from the ONE fee
 * engine (backend/app/sru_agent/fees.py, reading fee_policy_2027_28.json): the day-scholar estimate for
 * each slab is in the fee table (GET /api/v1/agent/fee-config), and the exact schedule for the student's score, hostel and bus comes
 * from POST /api/v1/agent/calculate.
 *
 * To change a fee: edit fee_policy_2027_28.json, run `python scripts/export_fee_config.py` in backend/.
 */

interface Props {
  onClose: () => void;
  onAskBuddy: (prompt: string) => void;
}

const ADMISSIONS_WHATSAPP = UNIVERSITY_CONFIG.admissionsWhatsapp;

/** One answer from the fee engine, with the exact inputs it was asked for. */
interface Quote {
  key: string;
  status: "loading" | "ok" | "error";
  hostelChoice: string;
  includeBus: boolean;
  display: string;
  estimate?: Estimate;
  eligibility?: string;
}

/** The estimate on screen: the table, the total, WhatsApp and "Ask SRU Buddy" all read this one object. */
interface Shown {
  estimate: Estimate;
  hostelChoice: string;
  includeBus: boolean;
  display: string;
}
const HOSTEL_ORDER = ["non_ac_4", "non_ac_3", "ac_4", "ac_3", "ac_2"];

type LockedTable = {
  status: "needs_mobile_number";
  programs: { key: string; name: string; tuition_per_year?: string }[];
};

export default function ScholarshipCalculatorModal(props: Props) {
  const [table, setTable] = useState<FeeConfig | LockedTable | null>(null);
  const [phone, setPhone] = useState("");
  const [program, setProgram] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    fetchFeeConfig<FeeConfig | LockedTable>(controller.signal)
      .then((data) => {
        if (!data?.programs?.length || !["ok", "needs_mobile_number"].includes(data.status)) {
          throw new Error("Missing table");
        }
        if (!controller.signal.aborted) setTable(data);
      })
      .catch(() => {
        if (!controller.signal.aborted) setError("The fee table is unavailable. Please retry.");
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [attempt]);

  if (table?.status === "ok") return <Calculator {...props} initialProgram={program} config={table} />;
  const choices = table?.status === "needs_mobile_number" ? table.programs : [];
  const selected = choices.find((p) => p.key === program) || choices[0];
  const retry = () => {
    setError("");
    setLoading(true);
    setAttempt((a) => a + 1);
  };
  const unlock = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!cleanPhone(phone)) {
      setError("Please enter a valid 10-digit mobile number.");
      return;
    }
    setLoading(true);
    try {
      await saveStudentDetails(getSessionId(), { phone });
      retry();
    } catch {
      setError("Please check your number and try again.");
      setLoading(false);
    }
  };
  return (
    <div className="scholarship-modal-backdrop" onClick={props.onClose}>
      <div className="scholarship-modal-card" role="dialog" aria-label="Fee calculator" onClick={(e) => e.stopPropagation()}>
        <div className="calc-header">
          <h3 className="calc-title">Fee &amp; Scholarship Calculator</h3>
          <button type="button" className="calc-close-btn" onClick={props.onClose} aria-label="Close"><CloseIcon size={20} /></button>
        </div>
        <form className="calc-input-section" onSubmit={unlock}>
          <div className="calc-input-box">
            {selected?.tuition_per_year && <>
              <label className="calc-input-label" htmlFor="public-course">Standard first-year tuition</label>
              <select id="public-course" value={selected.key} onChange={(e) => setProgram(e.target.value)}>
                {choices.map((item) => <option key={item.key} value={item.key}>{item.name}</option>)}
              </select>
              <p><strong>{selected.tuition_per_year}</strong> before scholarships. Other charges are additional.</p>
            </>}
            {loading ? <p role="status">Checking fee access…</p> : table ? <>
              <label className="calc-input-label" htmlFor="fee-phone">Mobile number for a personalised estimate</label>
              <p>Adding your number does not request a call.</p>
              <div className="calc-input-action-row">
                <input type="tel" className="calc-main-input" id="fee-phone" value={phone} autoComplete="tel" inputMode="numeric" placeholder="10-digit mobile number"
                  onChange={(e) => setPhone(e.target.value)} />
                <button className="calc-submit-btn" type="submit">View calculator</button>
              </div>
              <button type="button" className="calc-not-now-btn" onClick={props.onClose}>Not now</button>
            </> : <button type="button" className="calc-submit-btn" onClick={retry}>Retry</button>}
            {error && <p role="alert">{error}</p>}
          </div>
        </form>
      </div>
    </div>
  );
}

function Calculator({ onClose, onAskBuddy, config, initialProgram }: Props & { config: FeeConfig; initialProgram: string }) {
  // Details saved earlier by the "verify" step, if any
  const savedLead = useMemo(() => {
    try {
      const raw = safeLocal.getItem("sru_student_lead");
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      const digits = (parsed?.phone || "").replace(/\D/g, "");
      if (digits.length >= 10 && Boolean(parsed?.name)) {
        return { name: parsed.name.trim(), phone: parsed.phone.trim() };
      }
      return null;
    } catch {
      return null;
    }
  }, []);

  const [isVerified, setIsVerified] = useState<boolean>(Boolean(savedLead?.name && savedLead?.phone));

  // What the student chose and typed
  const [selectedProgramId, setSelectedProgramId] = useState<string>(initialProgram || "btech_cse");
  const [specialisation, setSpecialisation] = useState("");
  const [selectedExamKey, setSelectedExamKey] = useState<string>("state_board");
  const [enteredScore, setEnteredScore] = useState<string>("");
  const [showSlabsPreview, setShowSlabsPreview] = useState<boolean>(false);
  const [includeHostel, setIncludeHostel] = useState<boolean>(false);
  const [hostelKey, setHostelKey] = useState<string>("non_ac_4");
  const [includeBus, setIncludeBus] = useState<boolean>(false);

  // Optional callback request
  const [studentName, setStudentName] = useState<string>(savedLead?.name || "");
  const [studentPhone, setStudentPhone] = useState<string>(savedLead?.phone || "");
  const [consentAgreed, setConsentAgreed] = useState<boolean>(false);
  const [leadSuccessMsg, setLeadSuccessMsg] = useState<string | null>(null);
  const [validationError, setValidationError] = useState<string | null>(null); // about the score
  const [callbackError, setCallbackError] = useState<string | null>(null); // about the callback form

  // Everything below is worked out from the inputs on every render, so nothing can go stale.
  const program = useMemo(
    () => config.programs.find((p) => p.id === selectedProgramId) || config.programs[0],
    [config, selectedProgramId]
  );
  const parsed = useMemo(
    () => parseScore(program, selectedExamKey, enteredScore),
    [program, selectedExamKey, enteredScore]
  );
  // The exam actually in use. Typing "EAPCET 9000" switches it even if "State Board" is selected.
  const examKey = parsed.examKey;
  const exam = program.exams.find((e) => e.key === examKey) || program.exams[0];
  const hasScore = parsed.status === "ok" && parsed.value !== undefined;
  const hostelChoice = includeHostel ? hostelKey : "none";
  const localPercent = hasScore ? matchSlab(program, examKey, parsed.value as number) : 0;
  // Day-scholar figures straight from the engine's slab row; hostel / bus need the backend schedule.
  const localEstimate = useMemo(
    () => estimateFromConfig(config, program, localPercent, examKey),
    [config, program, localPercent, examKey]
  );
  const specialisations = program.id.startsWith("btech_")
    ? (program.name.match(/\(([^()]*,[^()]*)\)/)?.[1] || "").split(",").map((s) => s.trim()).filter(Boolean)
    : [];
  const specSelected = specialisations.includes(specialisation);
  const needsBackend = includeHostel || includeBus || (specSelected && program.specialization_fee_applies);

  // Confirm with the backend (the same engine the chat agent uses). Each answer is stored with the exact
  // inputs it was asked for (and the attempt number, for Retry); an answer for anything else - an older
  // score, the room picked before the current one - is never shown or shared.
  const inputsKey = specialisation + "|" + `${program.id}|${examKey}|${hasScore ? parsed.value : ""}|${hostelChoice}|${includeBus}`;
  const [attempt, setAttempt] = useState(0);
  const quoteKey = `${inputsKey}#${attempt}`;
  const [quote, setQuote] = useState<Quote | null>(null);
  useEffect(() => {
    if (!hasScore) return;
    let stale = false;
    const controller = new AbortController();
    const asked: Quote = {
      key: quoteKey, status: "loading", hostelChoice, includeBus, display: parsed.display,
    };
    const timer = window.setTimeout(() => {
      calculateAgentFee({ ...calculateParams(program.id, parsed, hostelChoice, includeBus), specialization: specSelected }, controller.signal)
        .then((res) => {
          if (stale) return;
          setQuote(res?.status === "ok"
            ? { ...asked, status: "ok", estimate: estimateFromBackend(res),
                eligibility: (res as { admission_eligibility?: { explanation?: string } }).admission_eligibility?.explanation }
            : { ...asked, status: "error" });
        })
        .catch(() => {
          if (!stale) setQuote({ ...asked, status: "error" });
        });
    }, 350);
    return () => {
      stale = true;
      window.clearTimeout(timer);
      controller.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [quoteKey]);

  const current = quote && quote.key === quoteKey ? quote : null;
  const isConfirmed = current?.status === "ok";
  // What is on screen and what is shared are ONE snapshot. Day scholar: the engine's slab row from the fee
  // table until the backend confirms it. Hostel or bus: only the engine's answer for exactly these options;
  // until it arrives (or if it fails) there is no total to show or share.
  const shown: Shown | null = isConfirmed && current?.estimate
    ? { estimate: current.estimate, hostelChoice: current.hostelChoice, includeBus: current.includeBus,
        display: current.display }
    : needsBackend
      ? null
      : { estimate: localEstimate, hostelChoice: "none", includeBus: false, display: parsed.display };
  const estimate: Estimate = shown?.estimate || localEstimate;
  const optionsPending = needsBackend && !isConfirmed;
  const optionsFailed = needsBackend && current?.status === "error";
  const pct = estimate.scholarshipPercent;
  const matchedRange = program.slabs.find((s) => s.scholarship_percent === pct)?.ranges[examKey] || "";
  const belowMinimum =
    hasScore && (examKey === "state_board" || examKey === "cbse") && (parsed.value as number) < program.minimum_percent;
  const year = config.academic_year;
  const shortProgramName = program.name.split(" (")[0] + (specSelected ? " · " + specialisation : "");
  const selectedName = specialisations.length ? shortProgramName : program.name;
  const shownHostelLabel = shown && shown.hostelChoice !== "none"
    ? config.hostel_labels[shown.hostelChoice] || shown.hostelChoice
    : "";
  const charge = (key: string) => config.charges[key]?.amount || 0;

  const concessionGroups = useMemo(() => {
    const groups = new Map<number, string[]>();
    for (const c of config.special_concessions) {
      groups.set(c.amount, [...(groups.get(c.amount) || []), c.label]);
    }
    return [...groups.entries()].sort((a, b) => b[0] - a[0]);
  }, [config]);

  const handleResetScore = () => {
    setEnteredScore("");
    setValidationError(null);
    setIncludeHostel(false);
  };

  const handleScoreChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setEnteredScore(e.target.value);
    if (validationError) setValidationError(null);
  };

  const handleProgramChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    const next = config.programs.find((p) => p.id === e.target.value);
    setSelectedProgramId(e.target.value);
    setSpecialisation("");
    if (next && !next.exams.some((x) => x.key === selectedExamKey)) setSelectedExamKey(next.exams[0].key);
    setValidationError(null);
  };

  const handleExamChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    setSelectedExamKey(e.target.value);
    setValidationError(null);
  };

  // "Calculate" button. The fee already updates while typing; this validates the entry and, for a
  // student who verified earlier, records the estimate ONCE (never on every keystroke).
  const handleCalculateSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (parsed.status === "empty") {
      setValidationError("Please enter your marks (out of 1000), percentage (%), or EAPCET rank.");
      return;
    }
    if (parsed.status === "invalid" || parsed.status === "ambiguous") {
      setValidationError(parsed.message || "Please check the score you entered.");
      return;
    }
    setValidationError(null);
    if (!savedLead) return;
    const onceKey = `sru_calc_lead:${inputsKey}`;
    try {
      if (safeSession.getItem(onceKey)) return;
      safeSession.setItem(onceKey, "1");
    } catch {
      /* private mode: fall through and save once for this click */
    }
    try {
      const activeConv = safeSession.getItem("sru_active_conv_id");
      await createLead({
        name: savedLead.name,
        phone: savedLead.phone,
        program_interest: selectedName,
        score: parsed.display,
        exam_type: exam.label,
        source: "scholarship_calculator",
        conversation_id: activeConv || undefined,
        metadata: {
          calculated_discount: Math.round(estimate.savingYear / 2),
          scholarship_percent: pct,
          payable_sem: estimate.netSem,
          admission_year: year,
        },
      });
    } catch (err) {
      console.warn("Lead registration note:", err);
    }
  };

  // Optional admissions callback, only with consent and only when the button is pressed
  const handleRequestCallback = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanName = studentName.trim();
    const cleanPhone = studentPhone.replace(/\D/g, "").replace(/^(?:91|0)(?=[6-9]\d{9}$)/, "");
    if (cleanName.length < 2) {
      setCallbackError("Please enter student name.");
      return;
    }
    if (!/^[6-9]\d{9}$/.test(cleanPhone)) {
      setCallbackError("Please enter a valid 10-digit mobile number.");
      return;
    }
    if (!consentAgreed) {
      setCallbackError("Please agree that SR University may contact you about admissions.");
      return;
    }

    setCallbackError(null);
    try {
      await saveStudentDetails(getSessionId(), { name: cleanName, phone: cleanPhone });
      setIsVerified(true);
      const activeConv = safeSession.getItem("sru_active_conv_id");
      await createLead({
        name: cleanName,
        phone: cleanPhone,
        program_interest: selectedName,
        score: parsed.display || "Direct Inquiry",
        exam_type: exam.label,
        source: "scholarship_calculator_callback",
        conversation_id: activeConv || undefined,
        metadata: {
          consent_given: true,
          request_type: "callback",
          calculated_discount: Math.round(estimate.savingYear / 2),
          scholarship_percent: pct,
          payable_sem: estimate.netSem,
          admission_year: year,
        },
      });
      setLeadSuccessMsg("Callback requested. An admissions counsellor will call you on this number.");
    } catch (err) {
      console.warn("Lead registration note:", err);
      setLeadSuccessMsg(null);
      setCallbackError(`We could not save your request just now. Please try again, or call ${UNIVERSITY_CONFIG.admissionsPhone}.`);
    }
  };

  const handleWhatsAppShare = () => {
    if (!hasScore || !shown) return; // hostel / bus total not confirmed yet: nothing to share
    const e = shown.estimate;
    const lines = [
      `Hello SR University Admissions! I calculated my fee estimate for ${selectedName} (Admissions ${year}).`,
      `• Score/Rank: ${shown.display}`,
      `• Merit scholarship: ${e.scholarshipPercent}%`,
      `• Net tuition: ${inr(e.netSem)}/sem (${inr(e.netYear)}/year)`,
    ];
    lines.push(shownHostelLabel ? `• Hostel: ${shownHostelLabel}` : "• Hostel: none (day scholar)");
    if (shown.includeBus) lines.push("• University bus: yes");
    lines.push(
      ...e.semesters.map((s) => `• Semester ${s.semester}: ${inr(s.total)}`),
      `• Total 1st year: ${inr(e.firstYearTotal)}`,
      "Please share further admission and counselling guidance."
    );
    window.open(`https://wa.me/${ADMISSIONS_WHATSAPP}?text=${encodeURIComponent(lines.join("\n"))}`, "_blank");
  };

  const handlePrint = () => {
    window.print();
  };

  const upgradeMessage = estimate.nextSlab
    ? `${estimate.nextSlab.requires} unlocks the ${estimate.nextSlab.percent}% scholarship, saving a further ` +
      `${inr(estimate.nextSlab.extraSavingYear)} in the first year.`
    : "";
  const scoreSummary = parsed.display;

  return (
    <div className="scholarship-modal-backdrop" onClick={onClose}>
      <div className="scholarship-modal-card" onClick={(e) => e.stopPropagation()}>
        {/* Header */}
        <div className="calc-header">
          <div className="calc-title-group">
            <div className="calc-icon-badge" aria-hidden="true">
              <CalculatorIcon size={20} />
            </div>
            <div>
              <h3 className="calc-title">Fee & Scholarship Calculator</h3>
              <p className="calc-subtitle">SR University fees and merit scholarships, admissions {year}</p>
            </div>
          </div>
          <button className="calc-close-btn" onClick={onClose} aria-label="Close calculator" type="button">
            <CloseIcon size={18} />
          </button>
        </div>

        {/* 1. Verified student strip */}
        {isVerified && savedLead && (
          <div className="calc-verified-strip">
            <div className="calc-verified-info">
              <span className="calc-verified-check"><CheckIcon size={13} /></span>
              <span className="calc-verified-text">
                Verified Student: <strong>{savedLead.name}</strong> <span className="calc-verified-phone">({savedLead.phone})</span>
              </span>
            </div>
            <span className="calc-verified-tag">Authenticated</span>
          </div>
        )}

        {/* 2. Program and exam */}
        <div className="calc-selectors-grid">
          <div className="calc-select-group">
            <label htmlFor="calc-prog-select">Degree Program</label>
            <div className="calc-select-wrap">
              <select
                id="calc-prog-select"
                value={program.id}
                onChange={handleProgramChange}
                className="calc-select-modern"
              >
                <optgroup label="Bachelors Degrees">
                  {config.programs.filter((p) => p.level !== "pg").map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </optgroup>
                <optgroup label="Masters Degrees">
                  {config.programs.filter((p) => p.level === "pg").map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </optgroup>
              </select>
            </div>
          </div>

          {specialisations.length > 0 && (
            <div className="calc-select-group">
              <label htmlFor="calc-specialisation">Specialisation</label>
              <div className="calc-select-wrap">
                <select id="calc-specialisation" value={specialisation} className="calc-select-modern"
                  onChange={(event) => setSpecialisation(event.target.value)}>
                  <option value="">General programme</option>
                  {specialisations.map((name) => <option key={name} value={name}>{name}</option>)}
                </select>
              </div>
            </div>
          )}

          <div className="calc-select-group">
            <label htmlFor="calc-exam-select">Qualifying Exam / Board</label>
            <div className="calc-select-wrap">
              <select
                id="calc-exam-select"
                value={exam.key}
                onChange={handleExamChange}
                className="calc-select-modern"
              >
                {program.exams.map((ex) => (
                  <option key={ex.key} value={ex.key}>
                    {ex.label}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </div>

        {/* 3. Score input */}
        <form onSubmit={handleCalculateSubmit} className="calc-input-section">
          <div className="calc-input-box">
            <label htmlFor="calc-marks-input" className="calc-input-label">
              <span>Enter Your Score / Percentage / Rank</span>
              <span className="calc-input-subtext">e.g. 850 marks in Inter, 88%, or EAPCET 4500</span>
            </label>

            <div className="calc-input-action-row">
              <div className="calc-input-field-wrap">
                <input
                  id="calc-marks-input"
                  type="text"
                  className="calc-main-input"
                  placeholder="Type marks, percentage, or rank..."
                  value={enteredScore}
                  onChange={handleScoreChange}
                  autoFocus
                />
                {enteredScore && (
                  <button
                    type="button"
                    className="calc-input-clear-btn"
                    onClick={handleResetScore}
                    title="Clear marks"
                    aria-label="Clear marks"
                  >
                    ✕
                  </button>
                )}
              </div>

              <button type="submit" className="calc-submit-btn">
                <BoltIcon size={16} />
                <span>Calculate</span>
              </button>
            </div>

            {hasScore && pct > 0 && (
              <div className="calc-matched-badge">
                <AwardIcon size={14} />
                <span>
                  <strong>{pct}% Scholarship Matched</strong>
                  {" • "}{exam.label}: {matchedRange}
                  {` (${scoreSummary})`}
                </span>
              </div>
            )}
            {hasScore && !belowMinimum && pct === 0 && (
              <div className="calc-matched-badge below-cutoff">
                <InfoIcon size={14} />
                <span>
                  <strong>Standard Tuition</strong>
                  {" • "}{scoreSummary}
                  {" • "}{scholarshipStartText(program, examKey)}
                </span>
              </div>
            )}
            {belowMinimum && (
              <div className="calc-matched-badge below-cutoff">
                <InfoIcon size={14} />
                <span>
                  {current?.eligibility?.replaceAll("**", "") ||
                    `${parsed.value}% is below the ${program.minimum_percent}% minimum for this course.`}
                </span>
              </div>
            )}
            {parsed.status === "ambiguous" && (
              <div className="calc-error-banner calc-ambiguous" role="group" aria-label="Which score should I use?">
                <span>{parsed.message}</span>
                <div className="calc-ambiguous-options">
                  {(parsed.options || []).map((opt) => (
                    <button
                      key={opt}
                      type="button"
                      className="calc-ambiguous-btn"
                      onClick={() => {
                        setEnteredScore(opt);
                        setValidationError(null);
                      }}
                    >
                      Use {opt}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {parsed.status === "invalid" && !validationError && (
              <div className="calc-error-banner" style={{ marginTop: "4px" }}>
                <span>{parsed.message}</span>
              </div>
            )}
            {validationError && parsed.status !== "ambiguous" && (
              <div className="calc-error-banner" style={{ marginTop: "4px" }}>
                <span>{validationError}</span>
              </div>
            )}
          </div>
        </form>

        {/* 4a. Before a score is entered */}
        {!hasScore && (
          <div className="calc-empty-card">
            <div className="calc-empty-icon">🎯</div>
            <div className="calc-empty-info">
              <h4>Enter your marks to see your personalized fee</h4>
              <p>
                {shortProgramName}: tuition {inr(program.tuition_per_year)} per year. Merit scholarships of{" "}
                {program.slabs[0]?.scholarship_percent}% to {program.slabs[program.slabs.length - 1]?.scholarship_percent}%
                {" "}are available, subject to marksheet verification.
              </p>
            </div>
            <button
              type="button"
              className="calc-toggle-slabs-btn"
              onClick={() => setShowSlabsPreview(!showSlabsPreview)}
            >
              {showSlabsPreview ? "Hide Merit Slabs Table ▴" : "View Official Slabs & Criteria ▾"}
            </button>

            {showSlabsPreview && (
              <div className="calc-slabs-preview-table">
                <div className="slabs-table-header">
                  <span>Merit Waiver</span>
                  <span>{exam.label}</span>
                  <span>Tuition / semester</span>
                </div>
                {program.slabs.map((slab) => (
                  <div key={slab.scholarship_percent} className="slabs-table-row">
                    <span className="slab-badge-min">{slab.scholarship_percent}% Waiver</span>
                    <span className="slab-criteria-min">{slab.ranges[exam.key] || "Not applicable"}</span>
                    <span className="slab-payable-min">{inr(slab.tuition_per_semester)}/sem</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* 4b. The estimate */}
        {hasScore && !belowMinimum && (
          <div className="calc-results-container">
            <div className="calc-results-header">
              <div className="calc-status-badge-wrap">
                <span className="calc-result-heading">Your estimate for {shortProgramName}</span>
              </div>
              <button
                type="button"
                className="calc-reset-action"
                onClick={handleResetScore}
                title="Test another score"
              >
                ↺ Test Another Score
              </button>
            </div>

            <div className="calc-metrics-grid">
              <div className="calc-metric-card primary-card">
                <span className="metric-tag">Tuition per semester (after scholarship)</span>
                <div className="metric-primary-val">
                  {inr(estimate.netSem)}
                  <span className="metric-unit"> / semester</span>
                </div>
                <div className="metric-sub-val">{inr(estimate.netYear)} / year</div>
              </div>

              <div className={`calc-metric-card ${pct > 0 ? "savings-card" : "neutral-card"}`}>
                <span className="metric-tag">{pct > 0 ? "Merit Scholarship Savings" : "Scholarship Status"}</span>
                <div className="metric-primary-val green">
                  {pct > 0 ? `Save ${inr(estimate.savingYear)}/yr` : "Standard Fee"}
                </div>
                <div className="metric-sub-val">
                  {pct > 0
                    ? `${pct}% off first-year tuition of ${inr(estimate.tuitionYear)}`
                    : scholarshipStartText(program, examKey)}
                </div>
              </div>
            </div>

            {/* First-year breakdown, semester by semester (engine figures only) */}
            <div className="calc-breakdown-card">
              <div className="breakdown-card-header">
                <strong>First-Year Fee, Semester by Semester ({year})</strong>
                <span className="breakdown-badge">{shortProgramName}</span>
              </div>

              <div className="calc-option-row">
                <label className="hostel-toggle-label">
                  <input
                    type="checkbox"
                    checked={includeHostel}
                    onChange={(e) => setIncludeHostel(e.target.checked)}
                    className="hostel-checkbox"
                  />
                  <span className="hostel-toggle-text"><strong>Add hostel</strong> (optional)</span>
                </label>
                <label className="hostel-toggle-label">
                  <input
                    type="checkbox"
                    checked={includeBus}
                    onChange={(e) => setIncludeBus(e.target.checked)}
                    className="hostel-checkbox"
                  />
                  <span className="hostel-toggle-text">
                    <strong>Add university bus</strong> ({inr(charge("bus"))}/yr, optional)
                  </span>
                </label>
              </div>
              {includeHostel && (
                <div className="hostel-sub-picker">
                  {HOSTEL_ORDER.filter((k) => config.hostel_per_year[k] !== undefined).map((k) => (
                    <label key={k} className={`hostel-type-pill ${hostelKey === k ? "selected" : ""}`}>
                      <input
                        type="radio"
                        name="hostelType"
                        value={k}
                        checked={hostelKey === k}
                        onChange={() => setHostelKey(k)}
                      />
                      <span>{config.hostel_labels[k] || k}: {inr(config.hostel_per_year[k])} / year</span>
                    </label>
                  ))}
                </div>
              )}

              {optionsFailed ? (
                <div className="calc-sem-pending calc-sem-failed" role="alert">
                  <span>We could not work out the fee with these options just now.</span>
                  <button type="button" className="calc-retry-btn" onClick={() => setAttempt((a) => a + 1)}>
                    Retry
                  </button>
                </div>
              ) : optionsPending ? (
                <div className="calc-sem-pending" role="status">Working out your semester fees with these options…</div>
              ) : (
                <div className="calc-sem-table-wrap">
                  <SemesterFeeTable
                    semesters={estimate.semesters.map((sem) => ({
                      semester: sem.semester,
                      total: sem.total,
                      items: sem.items.map((i) => ({ label: i.label, amount: i.amount, kind: i.kind })),
                    }))}
                  />
                  <div className="breakdown-total-row">
                    <span className="total-label">First-year total (Sem 1 + Sem 2):</span>
                    <span className="total-val bold-emerald">{inr(estimate.firstYearTotal)}</span>
                  </div>
                  {estimate.fullCourseTotal ? (
                    <div className="breakdown-line sub">
                      <span className="line-label">Full course ({estimate.years.length} years):</span>
                      <span className="line-val">{inr(estimate.fullCourseTotal)}</span>
                    </div>
                  ) : null}
                </div>
              )}
              {estimate.flags.length > 0 && (
                <div className="calc-flags" role="note">
                  {estimate.flags.map((f) => (
                    <p key={f}>⚠️ {f}</p>
                  ))}
                </div>
              )}
            </div>

            {estimate.nextSlab && (
              <div className="calc-upgrade-card">
                <div className="upgrade-card-icon">💡</div>
                <div className="upgrade-card-text">
                  <strong>Next scholarship level: </strong>
                  <span>{upgradeMessage}</span>
                </div>
              </div>
            )}

            {!optionsPending && estimate.years.length > 1 && (
              <div className="calc-progression-card">
                <div className="progression-header">
                  <CalendarIcon size={14} />
                  <span>
                    Payable each year (tuition rises by {inr(program.yearly_increase)} a year, irrespective of
                    scholarship):
                  </span>
                </div>
                <div className="progression-pill-grid">
                  {estimate.years.map((amount, i) => (
                    <div key={i} className="prog-pill">
                      <span className="prog-yr">Year {i + 1}</span>
                      <span className="prog-amt">{inr(amount)}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="calc-notes">
              <div className="note-item">
                <PinIcon size={15} />
                <div>
                  <strong>How the charges are placed:</strong> tuition is split between the two semesters and the
                  examination fee ({inr(charge("exam_fee"))}) is paid every semester. Semester 1 of Year 1 has the
                  enrolment fee ({inr(charge("enrollment_fee"))}); the other academic / university charges (
                  {inr(charge("other_fee"))}) are paid in Semester 1 every year. Merit scholarships reduce tuition
                  only.
                </div>
              </div>
              {program.specialization_fee_applies && (
                <div className="note-item">
                  <FlaskIcon size={15} />
                  <div>
                    <strong>Specialisation fee</strong> {inr(charge("specialization_fee"))} per year from Year 2.
                    {specSelected ? " Your first-year amount stays the same." : " Applies only if you choose a specialisation."}
                  </div>
                </div>
              )}
              {concessionGroups.length > 0 && (
                <div className="note-item special-scholarship">
                  <HeartHandIcon size={15} />
                  <div>
                    <details>
                      <summary>
                        <strong>{config.special_concessions.length} Special Category Concessions</strong> (per year,
                        subject to document verification). Tap to view.
                      </summary>
                      {concessionGroups.map(([amount, labels]) => (
                        <p key={amount} style={{ margin: "6px 0 0" }}>
                          <strong>{inr(amount)} per year:</strong> {labels.join("; ")}.
                        </p>
                      ))}
                    </details>
                  </div>
                </div>
              )}
              <div className="note-item">
                <InfoIcon size={15} />
                <div>
                  {isConfirmed ? "Checked against the official fee table. " : ""}
                  This is an estimate for {year}. The scholarship is subject to marksheet verification and admission
                  depends on seat availability.
                </div>
              </div>
            </div>

            {/* Optional callback request */}
            <div className="calc-auth-box">
              <div className="calc-auth-header">
                <ShieldCheckIcon size={15} />
                <span>Request an Admissions Counsellor Callback (Optional)</span>
              </div>
              <p className="calc-auth-subtext">
                Share this estimate with the admissions team and get guidance for {year} admissions.
              </p>
              {leadSuccessMsg ? (
                <div className="calc-lead-success">
                  <CheckIcon size={16} />
                  <span>{leadSuccessMsg}</span>
                </div>
              ) : (
                <div className="calc-callback-form-wrap">
                  <div className="calc-auth-grid">
                    <div className="calc-field">
                      <label htmlFor="calc-student-name">Student Full Name</label>
                      <input
                        id="calc-student-name"
                        type="text"
                        className="calc-input"
                        placeholder="Enter full name"
                        value={studentName}
                        onChange={(e) => {
                          setStudentName(e.target.value);
                          if (callbackError) setCallbackError(null);
                        }}
                      />
                    </div>
                    <div className="calc-field">
                      <label htmlFor="calc-student-phone">10-Digit Mobile Number</label>
                      <input
                        id="calc-student-phone"
                        type="tel"
                        className="calc-input"
                        placeholder="e.g. 9876543210"
                        inputMode="numeric"
                        autoComplete="tel"
                        value={studentPhone}
                        onChange={(e) => {
                          const digits = e.target.value.replace(/\D/g, "").slice(0, 10);
                          setStudentPhone(digits);
                          if (callbackError) setCallbackError(null);
                        }}
                        maxLength={10}
                      />
                    </div>
                  </div>
                  <label className="calc-consent-label">
                    <input
                      type="checkbox"
                      checked={consentAgreed}
                      onChange={(e) => setConsentAgreed(e.target.checked)}
                    />
                    <span>I agree that SR University may contact me about admissions.</span>
                  </label>
                  {callbackError && (
                    <div className="calc-error-banner">
                      <span>{callbackError}</span>
                    </div>
                  )}
                  <button type="button" onClick={handleRequestCallback} className="calc-callback-btn">
                    Request Admissions Callback
                  </button>
                </div>
              )}
            </div>

            <div className="calc-footer-actions">
              <button
                type="button"
                className="btn-whatsapp"
                onClick={handleWhatsAppShare}
                disabled={!shown}
                title={shown ? undefined : "Available once the fee with your options is worked out"}
              >
                <span>💬 Send Estimate to WhatsApp</span>
              </button>
              <button type="button" className="btn-print" onClick={handlePrint} disabled={!shown}>
                <span>🖨️ Download / Print PDF</span>
              </button>
              <button
                type="button"
                className="btn-ask-buddy"
                disabled={!shown}
                onClick={() => {
                  if (!shown) return;
                  onClose();
                  const hostelText = shownHostelLabel
                    ? `, with ${shownHostelLabel} hostel (first-year total ${inr(shown.estimate.firstYearTotal)})`
                    : "";
                  onAskBuddy(
                    `I used the fee calculator for ${selectedName} with ${shown.display}. It shows a ` +
                      `${shown.estimate.scholarshipPercent}% merit scholarship and ${inr(shown.estimate.netSem)} ` +
                      `tuition per semester${hostelText}. Please confirm this and tell me the next steps for admission.`
                  );
                }}
              >
                <MessageSquareIcon size={16} />
                <span>Ask SRU Buddy About This Fee</span>
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
