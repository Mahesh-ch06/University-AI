import {
  AlertTriangleIcon,
  AwardIcon,
  BookOpenIcon,
  BusIcon,
  CalendarIcon,
  ClockIcon,
  HeartHandIcon,
  InfoIcon,
  MessageSquareIcon,
  PinIcon,
  ShieldCheckIcon,
  SruCalcIcon,
  SruCampusIcon,
  SruCapIcon,
  SruCloseBadge,
  SruEvaluationIcon,
  SruFeeIcon,
  SruHandbookIcon,
  SruHandshakeIcon,
  SruHostelIcon,
  SruLabIcon,
  SruLensIcon,
  SruMoonIcon,
  SruPlacementIcon,
  SruPolicyIcon,
  SruRocketIcon,
  SruSparkleIcon,
  SruStatsIcon,
  SruSunIcon,
  SruTargetIcon,
  SruTechIcon,
  SruVideoIcon,
  SruWaveIcon
} from "./Icons";

/**
 * Universal resolver to match legacy or dynamic emoji keys to vector SVG icons.
 * Fully customized for SR University official brand aesthetic.
 */
export function renderUniIcon(keyOrEmoji: string, size = 16, className = ""): React.ReactNode {
  const clean = keyOrEmoji.replace(/[\uFE0E\uFE0F]/g, "").trim().toLowerCase();
  switch (clean) {
    case "🔍":
    case "🔎":
    case "search":
    case "query":
    case "enquiry":
    case "reviewing":
      return <SruLensIcon size={size} className={className} />;
    case "📘":
    case "book-blue":
    case "handbook":
    case "regulations":
      return <SruHandbookIcon size={size} className={className} />;
    case "⚖":
    case "⚖️":
    case "scale":
    case "criteria":
    case "evaluating":
    case "compare":
    case "vs":
    case "🆚":
      return <SruEvaluationIcon size={size} className={className} />;
    case "📋":
    case "document":
    case "policy":
    case "policies":
    case "verifying":
    case "apply":
      return <SruPolicyIcon size={size} className={className} />;
    case "✨":
    case "sparkle":
    case "sparkles":
    case "preparing":
    case "synthesis":
    case "ai":
      return <SruSparkleIcon size={size} className={className} />;
    case "🎓":
    case "cap":
    case "degree":
    case "academic":
    case "course":
    case "btech":
    case "mtech":
      return <SruCapIcon size={size} className={className} />;
    case "🧮":
    case "calculator":
    case "calc":
    case "scholarship":
      return <SruCalcIcon size={size} className={className} />;
    case "💰":
    case "💳":
    case "💵":
    case "₹":
    case "rupee":
    case "fee":
    case "fees":
    case "tuition":
      return <SruFeeIcon size={size} className={className} />;
    case "💼":
    case "briefcase":
    case "placement":
    case "job":
    case "recruiters":
    case "mba":
      return <SruPlacementIcon size={size} className={className} />;
    case "📈":
    case "📊":
    case "trending":
    case "growth":
    case "stats":
    case "highest":
      return <SruStatsIcon size={size} className={className} />;
    case "🏠":
    case "bed":
    case "hostel":
    case "room":
    case "mess":
    case "housing":
      return <SruHostelIcon size={size} className={className} />;
    case "🔬":
    case "flask":
    case "lab":
    case "labs":
    case "research":
      return <SruLabIcon size={size} className={className} />;
    case "🚀":
    case "rocket":
    case "srix":
    case "incubator":
    case "startup":
      return <SruRocketIcon size={size} className={className} />;
    case "🎯":
    case "target":
    case "cutoff":
    case "goal":
      return <SruTargetIcon size={size} className={className} />;
    case "🏢":
    case "🏫":
    case "🏛️":
    case "🏛":
    case "building":
    case "campus":
    case "university":
    case "sru":
      return <SruCampusIcon size={size} className={className} />;
    case "⚡":
    case "bolt":
    case "ece":
    case "tech":
    case "engineering":
      return <SruTechIcon size={size} className={className} />;
    case "🎥":
    case "video":
    case "tour":
      return <SruVideoIcon size={size} className={className} />;
    case "🤝":
    case "handshake":
    case "special":
    case "support":
    case "aid":
      return <SruHandshakeIcon size={size} className={className} />;
    case "☀️":
    case "sun":
    case "morning":
    case "day":
      return <SruSunIcon size={size} className={className} />;
    case "🌙":
    case "moon":
    case "evening":
    case "night":
      return <SruMoonIcon size={size} className={className} />;
    case "👋":
    case "wave":
    case "hello":
    case "hi":
      return <SruWaveIcon size={size} className={className} />;
    case "❌":
    case "close":
    case "dismiss":
    case "no":
      return <SruCloseBadge size={size} className={className} />;
    case "🎉":
    case "award":
    case "trophy":
      return <AwardIcon size={size} className={className} color="#f59e0b" />;
    case "❤️":
    case "heart":
    case "care":
      return <HeartHandIcon size={size} className={className} color="#0055a4" />;
    case "📌":
    case "pin":
      return <PinIcon size={size} className={className} color="#0055a4" />;
    case "⚠️":
    case "warning":
    case "alert":
      return <AlertTriangleIcon size={size} className={className} color="#f59e0b" />;
    case "ℹ️":
    case "info":
      return <InfoIcon size={size} className={className} color="#0055a4" />;
    case "🛡️":
    case "shield":
      return <ShieldCheckIcon size={size} className={className} color="#10b981" />;
    case "📚":
    case "book":
    case "curriculum":
      return <BookOpenIcon size={size} className={className} color="#0055a4" />;
    case "💬":
    case "chat":
    case "message":
      return <MessageSquareIcon size={size} className={className} color="#0055a4" />;
    case "📅":
    case "calendar":
      return <CalendarIcon size={size} className={className} color="#0055a4" />;
    case "🕒":
    case "clock":
    case "time":
      return <ClockIcon size={size} className={className} color="#64748b" />;
    case "🚌":
    case "bus":
    case "transport":
      return <BusIcon size={size} className={className} color="#0055a4" />;
    default:
      return null;
  }
}
