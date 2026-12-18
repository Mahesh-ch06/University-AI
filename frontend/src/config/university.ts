/** Centralized SR University public links & contact constants (with optional Vite env overrides). */
export const CAMPUS_ACCOUNTS = {
  instagram: { name: "Instagram", href: "https://www.instagram.com/sr_university/?hl=en" },
  youtube: { name: "YouTube", href: "https://www.youtube.com/@SRUniversity" },
} as const;

export const UNIVERSITY_CONFIG = {
  admissionsPhone: import.meta.env.VITE_ADMISSIONS_PHONE || "833 100 3030",
  admissionsWhatsapp: import.meta.env.VITE_ADMISSIONS_WHATSAPP || "918331003030",
  websiteUrl: import.meta.env.VITE_SRU_WEBSITE_URL || "https://sru.edu.in/",
  feePortalUrl: import.meta.env.VITE_FEE_PORTAL_URL || "https://sru.edu.in/fee-scholarship/",
  youtubeChannelUrl: import.meta.env.VITE_YOUTUBE_CHANNEL_URL || "https://www.youtube.com/@SRUniversity/videos",
} as const;
