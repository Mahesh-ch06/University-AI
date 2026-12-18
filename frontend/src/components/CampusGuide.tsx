import { useId, useState } from "react";
import { PlacementPoster } from "./WidgetPlainCards";
import { getUiLocale } from "../i18n";
import "./CampusGuide.css";

type Group = { label: string; items: (string | { title: string; detail: string })[] };
type VisitInfo = {
  phone?: string;
  mobile?: string;
  whatsapp?: string;
  address?: string;
  visit_page?: string;
  subtitle?: string;
};
type GuideData = {
  campus_visit?: VisitInfo;
  title: string;
  topic: "placements" | "hostel";
  initial?: number;
  groups: Group[];
  poster?: { image_url: string; image_alt: string };
};

const copy: Record<string, Record<string, string>> = {
  te: {
    "Campus recruiters": "క్యాంపస్ నియామకాలు", "Top packages": "టాప్ ప్యాకేజీలు", "By selections": "ఎంపికల ప్రకారం",
    "Hostel facilities": "హాస్టల్ సౌకర్యాలు", Rooms: "గదులు", "Daily life": "రోజువారీ జీవితం", Safety: "భద్రత",
    "Show all": "అన్నీ చూడండి", "Show less": "తక్కువ చూపించు", "Placement highlights": "ప్లేస్‌మెంట్ వివరాలు",
    "University-wide": "విశ్వవిద్యాలయం మొత్తం", "Hostel handbook": "హాస్టల్ మార్గదర్శిని",
  },
  hi: {
    "Campus recruiters": "कैंपस भर्तियाँ", "Top packages": "टॉप पैकेज", "By selections": "चयन के अनुसार",
    "Hostel facilities": "हॉस्टल सुविधाएँ", Rooms: "कमरे", "Daily life": "दिनचर्या", Safety: "सुरक्षा",
    "Show all": "सभी देखें", "Show less": "कम दिखाएँ", "Placement highlights": "प्लेसमेंट की झलक",
    "University-wide": "पूरे विश्वविद्यालय में", "Hostel handbook": "हॉस्टल पुस्तिका",
  },
};

export function CampusGuide({ card }: { card: GuideData }) {
  const id = useId();
  const [index, setIndex] = useState(card.initial || 0);
  const [expanded, setExpanded] = useState(false);
  const groups = Array.isArray(card.groups) ? card.groups : [];
  const active = groups[index] || groups[0];
  if (!active?.items?.length) return null;
  const placements = card.topic === "placements";
  const locale = getUiLocale();
  const label = (key: string) => {
    // Older saved replies used different English captions for the same rankings.
    const legacy = key === "Top Packages" ? "Top packages" : key === "As per Selections" ? "By selections" : key;
    if (locale.script !== "Latn" && copy[locale.language]?.[legacy]) return copy[locale.language][legacy];
    return legacy === "Top packages" ? "Top Packages" : legacy === "By selections" ? "As per Selections" : key;
  };
  const title = label(card.title);
  const rows = expanded ? active.items : active.items.slice(0, 4);
  return (
    <section className="buddy-guide" aria-label={title}>
      <header>
        <small>{label(placements ? "University-wide" : "Hostel handbook")}</small>
        <h3>{title}</h3>
      </header>
      <div className="guide-switch" role="group" aria-label={title}>
        {groups.map((group, i) => (
          <button key={group.label} type="button" aria-controls={id} aria-pressed={active === group}
            onClick={() => { setIndex(i); setExpanded(false); }}>
            {label(group.label)}
          </button>
        ))}
      </div>
      <div id={id} role="region" aria-label={label(active.label)} aria-live="polite">
        <ol className="guide-list" key={active.label}>
          {rows.map((item, i) => typeof item === "string" ? (
            <li key={item}><span className="guide-number" aria-hidden="true">{i + 1}</span>{item}</li>
          ) : (
            <li key={item.title}>
              <details open={i === 0}>
                <summary>{item.title}</summary>
                <p>{item.detail}</p>
              </details>
            </li>
          ))}
        </ol>
      </div>
      {active.items.length > 4 && (
        <button className="guide-more" type="button" aria-expanded={expanded} aria-controls={id}
          onClick={() => setExpanded((value) => !value)}>
          {expanded ? label("Show less") : label("Show all") + " (" + active.items.length + ")"}
        </button>
      )}
      {card.campus_visit && (
        <details className="guide-visit">
          <summary>Plan a campus visit</summary>
          <VisitDetails data={card.campus_visit} />
        </details>
      )}
      {placements && card.poster && (
        <details className="guide-poster">
          <summary>{label("Placement highlights")}</summary>
          <PlacementPoster card={card.poster} />
        </details>
      )}
    </section>
  );
}


// The contact tool supplies the current visit desk. Older saved cards may lack some fields.
export function VisitDetails({ data }: { data: VisitInfo }) {
  const phone = data.phone || data.mobile || "833 100 4040";
  const digits = phone.replace(/\D/g, "");
  const international = digits.length === 10 ? "91" + digits : digits;
  const whatsapp = data.whatsapp && /^https:\/\/wa\.me\/\d+(?:\?|$)/.test(data.whatsapp)
    ? data.whatsapp : "https://wa.me/" + international;
  const address = data.address || "SR University, Ananthasagar, Hasanparthy, Warangal Urban 506371, Telangana";
  const page = data.visit_page && /^https:\/\/(?:www\.)?sru\.edu\.in\//i.test(data.visit_page)
    ? data.visit_page : "https://sru.edu.in/visit-us";
  return (
    <div className="visit-details">
      <p>{data.subtitle || "Contact admissions to confirm your date and time before you travel."}</p>
      <div className="visit-actions" role="group" aria-label="Contact the campus visit team">
        <a href={"tel:+" + international}>Call {phone}</a>
        <a href={whatsapp} target="_blank" rel="noopener noreferrer">WhatsApp</a>
      </div>
      <address>{address}</address>
      <div className="visit-actions">
        <a href={"https://maps.google.com/?q=" + encodeURIComponent(address)} target="_blank" rel="noopener noreferrer">
          Get directions
        </a>
        <a href={page} target="_blank" rel="noopener noreferrer">Visit Us page</a>
      </div>
    </div>
  );
}
