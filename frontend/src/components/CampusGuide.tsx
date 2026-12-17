import { useId, useState } from "react";
import { PlacementPoster } from "./WidgetPlainCards";
import { getUiLocale } from "../i18n";
import "./CampusGuide.css";

type Group = { label: string; items: (string | { title: string; detail: string })[] };
type GuideData = {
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
  const label = (key: string) => locale.script === "Latn" ? key : (copy[locale.language]?.[key] || key);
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
      {placements && card.poster && (
        <details className="guide-poster">
          <summary>{label("Placement highlights")}</summary>
          <PlacementPoster card={card.poster} />
        </details>
      )}
    </section>
  );
}
