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
type Highlights = {
  highest?: string;
  average?: string;
  offers?: string;
  internships?: string;
  recruiters?: string;
  years: { year: string; company: string; package: string }[];
  includes_internships: boolean;
};
type GuideData = {
  highlights?: Highlights;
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
    "Highest recorded package": "అత్యధిక ప్యాకేజీ", "Average engineering package": "ఇంజినీరింగ్ సగటు ప్యాకేజీ",
    "Total job offers": "మొత్తం ఉద్యోగ ఆఫర్లు", "Paid internships": "చెల్లింపు ఇంటర్న్‌షిప్‌లు", Recruiters: "నియామక సంస్థలు",
    "Highest packages by year": "ఏడాది వారీగా అత్యధిక ప్యాకేజీలు",
    "SRU’s reported highs include internships.": "SRU తెలిపిన అత్యధిక ప్యాకేజీల్లో ఇంటర్న్‌షిప్‌లు ఉన్నాయి.",
    "View official placement highlights": "అధికారిక ప్లేస్‌మెంట్ వివరాలు చూడండి", "Hostel handbook": "హాస్టల్ మార్గదర్శిని",
  },
  hi: {
    "Campus recruiters": "कैंपस भर्तियाँ", "Top packages": "टॉप पैकेज", "By selections": "चयन के अनुसार",
    "Hostel facilities": "हॉस्टल सुविधाएँ", Rooms: "कमरे", "Daily life": "दिनचर्या", Safety: "सुरक्षा",
    "Show all": "सभी देखें", "Show less": "कम दिखाएँ", "Placement highlights": "प्लेसमेंट की झलक",
    "Highest recorded package": "सर्वाधिक पैकेज", "Average engineering package": "इंजीनियरिंग का औसत पैकेज",
    "Total job offers": "कुल नौकरी के ऑफ़र", "Paid internships": "सवेतन इंटर्नशिप", Recruiters: "भर्ती कंपनियाँ",
    "Highest packages by year": "वर्ष के अनुसार सर्वाधिक पैकेज",
    "SRU’s reported highs include internships.": "SRU के अनुसार इन पैकेजों में इंटर्नशिप शामिल है।",
    "View official placement highlights": "आधिकारिक प्लेसमेंट विवरण देखें", "Hostel handbook": "हॉस्टल पुस्तिका",
  },
};

const logos = new Map(Object.entries({
  Microsoft: "microsoft.png", Amazon: "amazon.png", ServiceNow: "servicenow.png", Salesforce: "salesforce.png",
  PayPal: "paypal.png", "JP MorganChase": "jpmorganchase.jpg", "Flipkart Neev": "flipkart.png", Infosys: "infosys.png",
  TCS: "tcs.png", "BNP Paribas": "bnpparibas.jpg", Accenture: "accenture.png", Cognizant: "cognizant.png",
  CapGemini: "capgemini.png", Virtusa: "virtusa.png", RealPage: "realpage.png",
}));

function Company({ name }: { name: string }) {
  const file = logos.get(name);
  return <span className="guide-company">
    {file && <img src={`/recruiters/${file}`} alt="" width="22" height="22" loading="lazy" />}
    {name}
  </span>;
}

function Results({ data, label }: { data: Highlights; label: (key: string) => string }) {
  const stats = (items: [string, string | undefined][], className: string) => {
    if (!items.some(([, value]) => value)) return null;
    return <dl className={className}>
      {items.map(([key, value]) => value && (
        <div key={key}><dt>{label(key)}</dt><dd>{value}</dd></div>
      ))}
    </dl>;
  };
  return <>
    {stats([["Highest recorded package", data.highest], ["Average engineering package", data.average]], "guide-packages")}
    {stats([["Total job offers", data.offers], ["Paid internships", data.internships], ["Recruiters", data.recruiters]], "guide-counts")}
    <div className="guide-years">
      <h3>{label("Highest packages by year")}</h3>
      {data.years.map(row => (
        <div key={row.year}>
          <time dateTime={row.year}>{row.year}</time>
          <Company name={row.company} />
          <strong>{row.package}</strong>
        </div>
      ))}
      {data.includes_internships && <small>{label("SRU’s reported highs include internships.")}</small>}
    </div>
  </>;
}

export function CampusGuide({ card }: { card: GuideData }) {
  const id = useId();
  const [index, setIndex] = useState(card.initial || 0);
  const [expanded, setExpanded] = useState(false);
  const groups = Array.isArray(card.groups) ? card.groups : [];
  const active = groups[index] || groups[0];
  if (!active?.items?.length && !card.highlights && !card.poster) return null;
  const placements = card.topic === "placements";
  const locale = getUiLocale();
  const label = (key: string) => {
    // Older saved replies used different English captions for the same rankings.
    const legacy = key === "Top Packages" ? "Top packages" : key === "As per Selections" ? "By selections" : key;
    if (locale.script !== "Latn" && copy[locale.language]?.[legacy]) return copy[locale.language][legacy];
    return legacy === "Top packages" ? "Top Packages" : legacy === "By selections" ? "As per Selections" : key;
  };
  const title = label(card.title);
  const rows = expanded ? active?.items : active?.items.slice(0, 4);
  const directory = rows?.length ? (
    <>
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
            <li key={item}><span className="guide-number" aria-hidden="true">{i + 1}</span><Company name={item} /></li>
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
    </>
  ) : null;

  return (
    <section className={placements ? "buddy-guide placement-guide" : "buddy-guide"}
      aria-label={card.highlights ? label("Placement highlights") : title}>
      {card.highlights && <Results data={card.highlights} label={label} />}
      {placements ? directory && (
        <details className="guide-recruiters" open={!card.highlights}>
          <summary>{title}</summary>
          {directory}
        </details>
      ) : (
        <>
          <header>
            <small>{label("Hostel handbook")}</small>
            <h3>{title}</h3>
          </header>
          {directory}
        </>
      )}
      {card.campus_visit && (
        <details className="guide-visit">
          <summary>Plan a campus visit</summary>
          <VisitDetails data={card.campus_visit} />
        </details>
      )}
      {placements && card.poster && (
        <details className="guide-poster">
          <summary>{label("View official placement highlights")}</summary>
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
