import { useI18n } from "../i18n";
import { WelcomeActionsCard } from "./Cards";
import { BoltIcon } from "./Icons";
import type { MessageData } from "../services/api";

/** Full-page introduction. Keep the same live tiles mounted when the first answer arrives. */
export default function PageWelcome({ cards, onSelect }: {
  cards: MessageData["cards"];
  onSelect: (prompt: string) => void;
}) {
  const { t, locale } = useI18n();
  const actions = cards?.find(card => card.type === "welcome_actions");
  // Some translations put the whole introduction on one line. Only use a short greeting as the title.
  const welcome = t("welcome.text");
  const greeting = welcome.match(/^(.{1,40}?)[,،]\s*([\s\S]+)$/u);
  const details = (greeting?.[2] ?? welcome).split(/\n+/);
  return (
    <section className="sru-page-welcome" aria-labelledby="sru-welcome-title">
      <div className="sru-page-intro">
        {locale.language === "en" ? (
          <>
            <h1 id="sru-welcome-title">Hi, I’m <span>SRU Buddy</span></h1>
            <p>Ask me about admissions, scholarships and campus life at SR University.</p>
            <p className="sru-page-languages">Chat in English, <span lang="te">తెలుగు</span> or <span lang="hi">हिंदी</span>.</p>
          </>
        ) : (
          <>
            <h1 id="sru-welcome-title" className="sru-page-translated" dir="auto">{greeting?.[1] ?? "SRU Buddy"}</h1>
            {details.map(line => <p dir="auto" key={line}>{line}</p>)}
          </>
        )}
      </div>
      {actions && (
        <>
          <h2 className="welcome-actions-heading"><BoltIcon />{t("welcome.quick_start")}</h2>
          <WelcomeActionsCard card={{ ...actions, heading: null }} onSelect={onSelect} />
        </>
      )}
    </section>
  );
}
