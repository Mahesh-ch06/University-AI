import { API_BASE } from "../services/api";
import FollowUps from "../components/admin/FollowUps";
import React, { useState, useEffect, useCallback, useRef } from "react";
import {
  fetchAdminStats,
  fetchAdminDocuments,
  enqueueDocumentUploadJob,
  pollAdminJob,
  deactivateDocument,
  fetchAdminFeedback,
  fetchAdminConversations,
  fetchAdminConversationDetail,

  promoteExemplar,
  downloadAllConversations,
  fetchAdminLeads,

  updateLeadStatus,
  exportAdminLeads,
  DEFAULT_LEAD_HOSTEL_FILTERS,
  type AdminStats,
  type DocumentItem,
  type FeedbackItem,
  type AdminConversationItem,
  type AdminConversationDetail,
  type AdminMessageDetail,
  type ProspectiveLeadItem,

  type LeadHostelFilters,
} from "../services/api";
import MarkdownContent from "../components/MarkdownContent";
import { RenderCard } from "../components/Cards";
import AgentControlTab, { LiveRequestBanner } from "../components/admin/AgentControlTab";
import CampusMediaTab from "../components/admin/CampusMediaTab";
import { DocumentsTab } from "../components/admin/DocumentsTab";
import { FeedbackTab } from "../components/admin/FeedbackTab";
import { LeadsTab } from "../components/admin/LeadsTab";
import { OverviewTab } from "../components/admin/OverviewTab";
import StaffLogin from "../components/admin/StaffLogin";
import {MyStudents, StaffPanel, MySecurity} from "../components/admin/StaffPanel";
import "../components/admin/AdminShell.css";
import "./AdminMobile.css";
import "./AdminPage.css";
import "./AdminChats.css";
import { Admissions, Dates, type Navigate } from "../components/admin/Admissions";
import { DataControls, ExportDialog } from "../components/admin/DataControls";
import { crm, signedOut, isoDay, period, readable, sentence, type Span, type Permissions } from "../services/crm";
import { SitePicker } from "../components/admin/SitePicker";
import { formatAdminDate, formatAdminShortDateTime, formatAdminTime, plainDay, plainPreview } from "../components/admin/adminFormat";
import { LANGUAGES, languageByCode } from "../i18n";
import "../components/admin/Admissions.css";
import { safeSession } from "../utils/safeStorage";
import { forgetBrowser } from "../utils/staffBrowser";
import { endStaffSession, keepStaffSession, resumeStaffSession, touchStaffSession } from "../utils/staffSession";
import { isCrmHost } from "../utils/consoleAddress";

interface Props {
  onBackToChat: () => void;
}

/** Strips markdown formatting to display clean preview text */
// Student chats (v4.15.1): who the student is, when, and what happened, at a glance.
function initials(name?: string | null): string {
  const parts = (name || "").trim().split(/\s+/).filter(Boolean);
  return parts.length ? (parts[0][0] + (parts[1]?.[0] || "")).toUpperCase() : "?";
}
function chatWhen(iso: string): string {
  const d = new Date(iso);
  const now = new Date();
  const day = (x:Date)=>Date.parse(isoDay(0,x.getTime()));
  const diff = Math.round((day(now) - day(d)) / 86400000);
  if (diff === 0) return d.toLocaleTimeString("en-IN", {timeZone:"Asia/Kolkata", hour: "numeric", minute: "2-digit" });
  if (diff === 1) return "Yesterday";
  if (diff < 7) return d.toLocaleDateString("en-IN", {timeZone:"Asia/Kolkata", weekday: "short" });
  return d.toLocaleDateString("en-IN", {timeZone:"Asia/Kolkata", day: "numeric", month: "short" });
}
function prettyPhone(p?: string | null): string {
  const d = (p || "").replace(/\D/g, "").slice(-10);
  return d.length === 10 ? `${d.slice(0, 5)} ${d.slice(5)}` : (p || "");
}
function requestLabel(r?: string | null): string {
  return r === "campus_visit" ? "Visit request" : r === "callback" ? "Callback requested" : r ? "Request" : "";
}

const PROGRAM_LABEL_MAP: Record<string, string> = {
  btech_cse: "B.Tech CSE",
  btech_ai_robotics: "B.Tech AI & Robotics",
  btech_ece: "B.Tech ECE",
  btech_eee: "B.Tech EEE",
  btech_mech: "B.Tech Mechanical",
  btech_civil: "B.Tech Civil",
  btech_biotech: "B.Tech Biotechnology",
  btech_food_tech: "B.Tech Food Technology",
  btech_engg_physics: "B.Tech Engineering Physics",
  btech_iep: "B.Tech IEP (International)",
  bsc_agri: "B.Sc Agriculture",
  bdes: "B.Des (Design)",
  bba: "BBA",
  bsc_hospitality: "B.Sc Hospitality",
  bba_specialised: "BBA (Specialised)",
  bca: "BCA",
  bsc_cs: "B.Sc Computer Science",
  bsc_maths_ai: "B.Sc Mathematics & AI",
  bcom: "B.Com",
  bsc_physics: "B.Sc Physics",
  bsc_chemistry: "B.Sc Chemistry",
  mba: "MBA",
  mba_agri: "MBA Agri Business",
  mca: "MCA",
  mtech: "M.Tech",
  msc: "M.Sc",
};

/** Formats program interest into clean, professional titles and resolves missing or raw slug values */
function formatProgramInterest(raw?: string | null, meta?: any): string {
  const val = (raw || "").trim();
  const lower = val.toLowerCase();

  // If known slug
  if (PROGRAM_LABEL_MAP[lower]) {
    return PROGRAM_LABEL_MAP[lower];
  }

  // If already a valid specific name and not an unhelpful placeholder
  if (val && !["not specified", "unknown", "none", "null", "undefined", ""].includes(lower)) {
    // If it has parenthesized specialisations (e.g. "B.Tech CSE (AIML, Data Science...)"), shorten to primary
    if (val.includes(" (") && val.startsWith("B.Tech")) {
      return val.split(" (")[0];
    }
    return val;
  }

  // Attempt resolution from metadata (pending_question, query, program)
  const metaQ = meta?.pending_question || meta?.query || meta?.program_interest || meta?.program || "";
  const q = String(metaQ).toLowerCase();
  if (q) {
    if (q.includes("ai & robotics") || q.includes("ai and robotics")) return "B.Tech in AI and Robotics";
    if (q.includes("agri")) return "B.Sc Agriculture";
    if (q.includes("ece") || q.includes("electronics")) return "B.Tech ECE";
    if (q.includes("eee") || q.includes("electrical")) return "B.Tech EEE";
    if (q.includes("mech")) return "B.Tech Mechanical";
    if (q.includes("civil")) return "B.Tech Civil";
    if (q.includes("biotech")) return "B.Tech Biotechnology";
    if (q.includes("food tech")) return "B.Tech Food Technology";
    if (q.includes("mba")) return "MBA";
    if (q.includes("bba")) return "BBA";
    if (q.includes("bca")) return "BCA";
    if (q.includes("mca")) return "MCA";
    if (q.includes("design") || q.includes("bdes")) return "B.Des";
    if (q.includes("bcom") || q.includes("commerce")) return "B.Com";
    if (q.includes("cse") || q.includes("computer") || q.includes("software") || q.includes("data science") || q.includes("aiml")) return "B.Tech CSE";
  }

  return "";
}

function NavIcon({ d }: { d: string }) {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round"
         strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>
  );
}


const required: Record<string,string> = {overview:"reports",sources:"reports",leads:"students",chats:"chats","follow-ups":"followups",documents:"knowledge",media:"settings",agent:"settings",feedback:"feedback",assigned:"assigned"};
function allowed(tab:string,access:Permissions){
  if(!access.role)return !["security","assigned","access"].includes(tab);
  if(tab==="security")return true;
  if(tab==="access"||tab==="cleanup")return access.role==="Super Admin";
  return !!access.permissions?.includes(required[tab])
}
// A copied link names a tab and a chat, and so does a refreshed page. The tab opens when the role allows it.
const LINKED=["overview","assigned","leads","chats","follow-ups","documents","agent","feedback","security"] as const;
const EVERY_TAB=[...LINKED,"sources","media","cleanup","access"] as const;
function firstTab(access:Permissions,known:readonly (typeof EVERY_TAB)[number][]=LINKED){
  const asked=new URLSearchParams(location.search).get("tab");
  return known.find(tab=>tab===asked&&allowed(tab,access))||LINKED.find(tab=>allowed(tab,access))||"security";
}
function firstChat(tab:string){
  const link=new URLSearchParams(location.search);
  return tab==="chats"&&link.get("tab")==="chats"?link.get("cid")||"":"";
}
export default function AdminPage({ onBackToChat }: Props) {
  // A refreshed page goes on with the same sign-in. A link from a staff email always starts at its own form.
  const [resumed]=useState(()=>{
    if(!location.hash.includes("?ticket="))return resumeStaffSession();
    endStaffSession();return null;
  });
  const [adminKey, setAdminKey] = useState<string>(
    () => location.hash.includes("?ticket=")?"":resumed?.token || safeSession.getItem("university_ai_admin_key") || ""
  );
  const [activeTab, setActiveTab] = useState<"leads" | "follow-ups" | "chats" | "overview" | "documents" | "feedback" | "agent" | "media" | "sources" | "cleanup" | "security" | "assigned" | "access">(()=>resumed?firstTab(resumed.identity,EVERY_TAB):"overview");
  const linkedChat=useRef(resumed?firstChat(activeTab):"");
  const [chatRange,setChatRange]=useState<Span>(()=>period());
  const [target,setTarget]=useState("");
  const [exporting,setExporting]=useState<"students"|"chats"|null>(null);
  const [permissions,setPermissions]=useState<Permissions>(resumed?.identity||{actor:"Staff",private:false,cleanup:false});
  const [more,setMore]=useState(false);
  const [todayQueue,setTodayQueue]=useState(false);
  const chatSequence=useRef(0);
  const leadSequence=useRef(0);
  const detailSequence=useRef(0);
  const [stats, setStats] = useState<AdminStats | null>(null);
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [feedback, setFeedback] = useState<FeedbackItem[]>([]);

  // Conversations (Audit) state
  const [conversations, setConversations] = useState<AdminConversationItem[]>([]);
  const [conversationsTotal, setConversationsTotal] = useState<number>(0);
  const [selectedConvId, setSelectedConvId] = useState<string | null>(null);
  const [selectedConvDetail, setSelectedConvDetail] = useState<AdminConversationDetail | null>(null);
  const [isLoadingDetail, setIsLoadingDetail] = useState<boolean>(false);
  const [chatSearch, setChatSearch] = useState<string>("");
  const [feedbackFilter, setFeedbackFilter] = useState<string>("all");
  const [currentPage, setCurrentPage] = useState<number>(1);
  const [pageSize, setPageSize] = useState<number>(50);
  const [isExportingAll, setIsExportingAll] = useState<boolean>(false);

  // Rich Transcript UX State
  const [transcriptViewMode, setTranscriptViewMode] = useState<"student" | "inspector">("student");
  const [transcriptFilterText, setTranscriptFilterText] = useState<string>("");
  const [copiedChatId, setCopiedChatId] = useState<string | null>(null);
  const [copiedTranscript, setCopiedTranscript] = useState<boolean>(false);

  // Leads State
  const [leads, setLeads] = useState<ProspectiveLeadItem[]>([]);
  const [leadsTotal, setLeadsTotal] = useState<number>(0);

  const [leadSearch, setLeadSearch] = useState<string>("");
  const [leadProgramFilter, setLeadProgramFilter] = useState<string>("all");
  const [leadSourceFilter, setLeadSourceFilter] = useState<string>("all");
  const [leadStatusFilter, setLeadStatusFilter] = useState<string>("all");
  const [leadHostelFilters, setLeadHostelFilters] = useState<LeadHostelFilters>(()=>({...DEFAULT_LEAD_HOSTEL_FILTERS,...period()}));
  const [leadsRefreshedAt, setLeadsRefreshedAt] = useState<number>(0);
  const [leadPage, setLeadPage] = useState<number>(1);
  const [leadPageSize] = useState<number>(50);
  const [isExportingLeads, setIsExportingLeads] = useState<boolean>(false);
  const [updatingLeadId, setUpdatingLeadId] = useState<string | null>(null);

  const matchedLead = selectedConvDetail
    ? leads.find(l=>l.conversation_id===selectedConvDetail.id)
    : null;

  const filteredMessages = selectedConvDetail
    ? selectedConvDetail.messages.filter((m) => {
        if (!transcriptFilterText.trim()) return true;
        return m.content.toLowerCase().includes(transcriptFilterText.toLowerCase());
      })
    : [];

  const [promotingMessageId, setPromotingMessageId] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<{ text: string; type: "success" | "error" } | null>(null);

  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // Upload Form state
  const [uploadTitle, setUploadTitle] = useState("");
  const [uploadType, setUploadType] = useState("policy");
  const [uploadDept, setUploadDept] = useState("");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [isUploading, setIsUploading] = useState(false);
  const [uploadSuccess, setUploadSuccess] = useState<string | null>(null);

  const detailScrollRef = useRef<HTMLDivElement>(null);

  const loadSequence=useRef(0);
  const loadData = useCallback(async (key:string, tab:string="documents")=>{
    const seq=++loadSequence.current;
    setIsLoading(true);
    try {
      if(tab==="feedback"){
        const result=await fetchAdminFeedback(key);
        if(seq===loadSequence.current)setFeedback(result.items);
      }
      if(tab==="documents"){
        const [docs,summary]=await Promise.all([fetchAdminDocuments(key),fetchAdminStats(key)]);
        if(seq===loadSequence.current){setDocuments(docs.documents);setStats(summary)}
      }
    }catch(err){if(seq===loadSequence.current)setActionNotice({type:"error",text:readable(err)})}
    finally{if(seq===loadSequence.current)setIsLoading(false)}
  },[]);
  useEffect(()=>{
    if(!adminKey||(activeTab!=="documents"&&activeTab!=="feedback"))return;
    const timer=window.setTimeout(()=>void loadData(adminKey,activeTab),0);
    return ()=>clearTimeout(timer);
  },[activeTab,adminKey,loadData]);
  useEffect(()=>{
    const timer=setInterval(()=>{
      const shift=<T extends Span,>(r:T)=>r.preset&&["Today","Yesterday","Last 7 days","Last 30 days"].includes(r.preset)
        &&r.dateTo!==period(r.preset).dateTo?{...r,...period(r.preset)}:r;
      setChatRange(r=>r.active?{...shift(r)}:shift(r));
      setLeadHostelFilters(shift);
    },30000);
    return ()=>clearInterval(timer)
  },[]);

  const loadConversationsOnly = useCallback(
    async (key: string, page: number, size: number, search: string, filter: string) => {
      const seq=++chatSequence.current;
      try {
        const res = await fetchAdminConversations(key, {
          page, range:chatRange,
          pageSize: size,
          search: search.trim() || undefined,
          feedbackFilter: filter === "all" ? undefined : filter,
        });
        if (seq!==chatSequence.current)return;
        setConversations(res.conversations);
        setConversationsTotal(res.total);
      } catch (err: unknown) {
        if(seq===chatSequence.current)setActionNotice({type:"error",text:readable(err)});
      }
    },
    [chatRange]
  );

  const loadLeadsOnly = useCallback(
    async (
      key: string,
      page: number,
      size: number,
      search: string,
      program: string,
      source: string,
      status: string,
      hostel: LeadHostelFilters = DEFAULT_LEAD_HOSTEL_FILTERS
    ) => {
      try {
        const seq=++leadSequence.current;
        const leadsRes = await fetchAdminLeads(key, {
            page,
            pageSize: size,
            search: search.trim() || undefined,
            program: program === "all" ? undefined : program,
            source: source === "all" ? undefined : source,
            status: status === "all" ? undefined : status,
            hostel,
          });
        if(seq!==leadSequence.current)return;
        setLeads(leadsRes.items || (leadsRes as any).leads || []);
        setLeadsTotal(leadsRes.total);

        setLeadsRefreshedAt(Date.now());
      } catch (err: unknown) {
        setActionNotice({type:"error",text:readable(err)});
      }
    },
    []
  );

  const handleSelectConversation = useCallback(
    async (convId: string) => {
      const seq=++detailSequence.current;
      setSelectedConvDetail(null);
      setSelectedConvId(convId);
      setIsLoadingDetail(true);
      setActionNotice(null);
      try {
        const url = new URL(window.location.href);
        url.searchParams.set("tab", "chats");
        url.searchParams.set("cid", convId);
        window.history.replaceState(null, "", url.toString());
      } catch {}
      try {
        const detail = await fetchAdminConversationDetail(adminKey, convId);
        if(seq!==detailSequence.current)return;
        setSelectedConvDetail(detail);
        setTimeout(() => {
          if (detailScrollRef.current) {
            detailScrollRef.current.scrollTop = 0;
          }
        }, 50);
      } catch (err: unknown) {
        if(seq===detailSequence.current)setActionNotice({type:"error",text:readable(err)});
      } finally {
        if(seq===detailSequence.current)setIsLoadingDetail(false);
      }
    },
    [adminKey]
  );

  useEffect(() => {
    if (adminKey) {
      // Cancel the initial fetch on a quick sign-out or a Strict Mode remount.
      const timer = window.setTimeout(() => {
        crm<Permissions>(adminKey,"permissions").then(value=>setPermissions(p=>({...value,expires:p.expires}))).catch(e=>{
          if(adminKey.startsWith("crm1_")){if(signedOut(e)){endStaffSession();setAdminKey("");setError("Session expired. Please sign in again.")}}
          else if(!adminKey.startsWith("crm1_"))void fetch(API_BASE+"/api/v1/crm-auth/mode").then(r=>r.json()).then(v=>{if(v.email){safeSession.removeItem("university_ai_admin_key");setAdminKey("");location.reload()}}).catch(()=>undefined)
        });
        if(adminKey.startsWith("crm1_")){
          const cid=linkedChat.current;
          linkedChat.current="";
          if(cid)void handleSelectConversation(cid);
          return;
        }
        try {
          const params = new URLSearchParams(window.location.search);
          const tabParam = params.get("tab") as any;
          if (tabParam && ["leads", "follow-ups", "chats", "overview", "documents", "feedback", "agent", "media", "sources","cleanup"].includes(tabParam)) {
            setActiveTab(tabParam);
          }
          const cidParam = params.get("cid") || params.get("chat_id") || params.get("conv_id");
          if (cidParam) {
            setActiveTab("chats");
            setSelectedConvId(cidParam);
            handleSelectConversation(cidParam);
          }
        } catch {}
      }, 0);
      return () => window.clearTimeout(timer);
    }
  }, [adminKey, loadData, handleSelectConversation]);

  // Refetch conversations when page, pageSize, filters or search change
  useEffect(() => {
    if (adminKey && activeTab === "chats") {
      const timer = setTimeout(() => {
        loadConversationsOnly(adminKey, currentPage, pageSize, chatSearch, feedbackFilter);
      }, 250);
      return () => clearTimeout(timer);
    }
  }, [adminKey, activeTab, currentPage, pageSize, chatSearch, feedbackFilter, loadConversationsOnly]);

  // Refetch leads when lead filters change
  useEffect(() => {
    if (adminKey && activeTab === "leads") {
      const timer = setTimeout(() => {
        loadLeadsOnly(
          adminKey,
          leadPage,
          leadPageSize,
          leadSearch,
          leadProgramFilter,
          leadSourceFilter,
          leadStatusFilter,
          leadHostelFilters
        );
      }, 250);
      return () => clearTimeout(timer);
    }
  }, [
    adminKey,
    activeTab,
    leadPage,
    leadPageSize,
    leadSearch,
    leadProgramFilter,
    leadSourceFilter,
    leadStatusFilter,
    leadHostelFilters,
    loadLeadsOnly,
  ]);

  const handleUpdateLeadStatus = async (leadId: string, newStatus: string) => {
    if (!adminKey) return;
    setUpdatingLeadId(leadId);
    try {
      const updated = await updateLeadStatus(adminKey, leadId, newStatus,leads.find(l=>l.id===leadId)?.status);
      setLeads((prev) => prev.map((l) => (l.id === leadId ? { ...updated, website: l.website } : l)));
      setActionNotice({
        text: `${updated.name || "The student"} is now in ${sentence(newStatus)}.`,
        type: "success",
      });
      setLeadHostelFilters(f=>({...f}));
    } catch (err: any) {
      setActionNotice({
        text: readable(err),
        type: "error",
      });
    } finally {
      setUpdatingLeadId(null);
    }
  };

  const handleExportLeads = async (masked:boolean) => {
    if (!adminKey || isExportingLeads) return;
    setIsExportingLeads(true);
    try {
      await exportAdminLeads(adminKey, { masked,
        search: leadSearch.trim() || undefined,
        program: leadProgramFilter,
        source: leadSourceFilter,
        status: leadStatusFilter,
        hostel: leadHostelFilters,
      });
      setActionNotice({ text: "Students downloaded.", type: "success" });
    } catch (err: any) {
      setActionNotice({ text: readable(err), type: "error" });
    } finally {
      setIsExportingLeads(false);setExporting(null);
    }
  };

  const handleLogout = (all=false) => {
    if(adminKey.startsWith("crm1_")) void crm(adminKey,"session/logout?everywhere="+all,{}).catch(()=>setError("Server sign-out could not be confirmed. This tab is signed out."));
    if(all)forgetBrowser();
    endStaffSession();
    safeSession.removeItem("university_ai_admin_key");
    safeSession.removeItem("sru_admission_view");
    safeSession.removeItem("sru_admin_followup_filters");
    setAdminKey("");
    ++leadSequence.current; ++chatSequence.current; ++detailSequence.current; ++loadSequence.current;
    setIsLoading(false);setLeadSearch("");setChatSearch("");setTranscriptFilterText("");
    setLeadHostelFilters({...DEFAULT_LEAD_HOSTEL_FILTERS,...period()});setChatRange(period());
    setLeads([]);setFeedback([]);setTarget("");setExporting(null);
    setPermissions({actor:"Staff",cleanup:false,private:false});
    setSelectedConvId(null);setActiveTab("overview");setActionNotice(null);
    setStats(null);
    setDocuments([]);
    setConversations([]);
    setSelectedConvDetail(null);
  };

  useEffect(()=>{
    if(!adminKey.startsWith("crm1_"))return;
    let active=true;
    // Only the server's refusal ends the session. A lost connection is tried again at the next check.
    const check=()=>{touchStaffSession();if(!document.hidden)void crm<Permissions>(adminKey,"permissions").catch(e=>{
      if(active&&signedOut(e)){endStaffSession();setAdminKey("");setError("Session unavailable. Sign in again.");location.reload()}
    })};
    const timer=window.setInterval(check,30000),leave=()=>touchStaffSession();
    document.addEventListener("visibilitychange",check);
    window.addEventListener("pagehide",leave);
    return ()=>{active=false;window.clearInterval(timer);document.removeEventListener("visibilitychange",check);window.removeEventListener("pagehide",leave)}
  },[adminKey])
  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!uploadFile || !uploadTitle.trim()) {
      setActionNotice({type:"error",text:"Give the document a title and choose its file."});
      return;
    }

    setIsUploading(true);
    setUploadSuccess(null);
    try {
      const formData = new FormData();
      formData.append("file", uploadFile);
      formData.append("title", uploadTitle.trim());
      formData.append("document_type", uploadType);
      if (uploadDept.trim()) formData.append("department", uploadDept.trim());

      const queued = await enqueueDocumentUploadJob(adminKey, formData);
      setUploadSuccess(`Reading "${uploadTitle}"…`);
      await pollAdminJob(adminKey, queued.job_id);
      setUploadSuccess(`"${uploadTitle}" is ready. SRU Buddy can quote it now.`);
      setUploadTitle("");
      setUploadDept("");
      setUploadFile(null);
      loadData(adminKey);
    } catch (err: unknown) {
      setUploadSuccess(null);
      setActionNotice({type:"error",text:readable(err)});
    } finally {
      setIsUploading(false);
    }
  };

  const handleDeactivate = async (docId: string) => {
    if (!confirm("Stop using this document? SRU Buddy will no longer quote it.")) return;
    try {
      await deactivateDocument(adminKey, docId);
      loadData(adminKey);
    } catch (err: unknown) {
      setActionNotice({type:"error",text:readable(err)});
    }
  };

  const handleOpenLiveStudentChat = (convId: string) => {
    // No key in the URL: the new tab (same site) gets this tab's admin sign-in from sessionStorage.
    const targetUrl = `/?chat=${encodeURIComponent(convId)}`;
    window.open(targetUrl, "_blank");
  };

  const handleCopyConvId = (convId: string) => {
    navigator.clipboard.writeText(convId);
    setCopiedChatId(convId);
    setTimeout(() => setCopiedChatId(null), 2000);
  };

  const handleCopyShareableChatLink = (convId: string) => {
    // The link never carries the admin key: whoever opens it must be signed in to the admin panel.
    // On the console's own address the link opens the chat in the console, after signing in.
    const link = `${window.location.origin}/?${isCrmHost() ? "tab=chats&cid" : "chat"}=${encodeURIComponent(convId)}`;
    navigator.clipboard.writeText(link);
    setActionNotice({ text: "Chat link copied (opens for signed-in staff only).", type: "success" });
    setTimeout(() => setActionNotice(null), 3000);
  };

  const handleCopyFullTranscriptText = (conv: AdminConversationDetail) => {
    const lines = [
      `# SR University AI Companion — Conversation Transcript`,
      `Conversation Title: ${conv.title}`,
      `Conversation ID: ${conv.id}`,
      `Session ID: ${conv.session_id}`,
      `Created At: ${formatAdminDate(conv.created_at)}, ${formatAdminTime(conv.created_at)} IST`,
      `Message Count: ${conv.messages.length}`,
      "",
      "---",
      "",
    ];
    conv.messages.forEach((m, idx) => {
      const sender = m.role === "user" ? "Student" : "SRU Buddy";
      const time = formatAdminShortDateTime(m.created_at);
      lines.push(`### Message ${idx + 1} • ${sender} [${time}]`);
      lines.push(m.content);
      if (m.suggestions && m.suggestions.length > 0) {
        lines.push(`*Quick Suggestions Shown:* ${m.suggestions.join(" | ")}`);
      }
      lines.push("");
    });
    navigator.clipboard.writeText(lines.join("\n"));
    setCopiedTranscript(true);
    setActionNotice({ text: "Whole chat copied.", type: "success" });
    setTimeout(() => {
      setCopiedTranscript(false);
      setActionNotice(null);
    }, 3000);
  };

  const handleDeleteConversation = (id:string) => {navigate("cleanup");setTarget(id)};

  const exportChats = async (format:"csv"|"json"|"markdown",masked:boolean) => {
    setIsExportingAll(true);
    setActionNotice(null);
    try {
      await downloadAllConversations(adminKey, format, {masked,range:chatRange,
        search: chatSearch,
        feedbackFilter,
      });
      setActionNotice({
        text: "Chats downloaded.",
        type: "success",
      });
    } catch (err: unknown) {
      setActionNotice({
        text: readable(err),
        type: "error",
      });
    } finally {
      setIsExportingAll(false);setExporting(null);
    }
  };

  const handleExportSingleJson = async (conv: AdminConversationDetail) => {
    if(!permissions.private || !confirm("Download this whole conversation including private message text?")) return;
    try{await downloadAllConversations(adminKey,"json",{masked:false,conversationId:conv.id})}
    catch(error){setActionNotice({type:"error",text:readable(error)})}
  };

  const handlePrintPdf = () => {
    window.print();
  };

  const handlePromoteExemplar = async (msg: AdminMessageDetail, messages: AdminMessageDetail[]) => {
    const msgIdx = messages.findIndex((m) => m.id === msg.id);
    let question = "";
    for (let i = msgIdx - 1; i >= 0; i--) {
      if (messages[i].role === "user") {
        question = messages[i].content;
        break;
      }
    }

    if (!question) {
      setActionNotice({type:"error",text:"This answer has no question before it, so it can’t be saved."});
      return;
    }

    setPromotingMessageId(msg.id);
    setActionNotice(null);
    try {
      await promoteExemplar(adminKey, {
        message_id: msg.id,
        question,
        answer: msg.content,
      });
      setActionNotice({
        text: "Saved as an approved answer. SRU Buddy will use it as a reference for similar questions.",
        type: "success",
      });
    } catch (err: unknown) {
      setActionNotice({
        text: readable(err),
        type: "error",
      });
    } finally {
      setPromotingMessageId(null);
    }
  };

  const go:Navigate=(tab,opts={})=>{
    if(!allowed(tab,permissions)){setActionNotice({type:"error",text:"Your role does not have access to this section."});return}
    if(tab==="leads"){
      setLeadHostelFilters({...DEFAULT_LEAD_HOSTEL_FILTERS,...(opts.queue?period("All records"):opts.span||period()),
        website:opts.website,owner:opts.owner,queue:opts.queue});
      setLeadSearch("");setLeadPage(1);setLeadSourceFilter("all");setLeadStatusFilter(opts.owner?"new":"all");setLeadProgramFilter("all");
    }
    if(tab==="chats"){
      setChatRange({...opts.span||period(),website:opts.website,active:opts.active});
      setSelectedConvId(null);setSelectedConvDetail(null);setCurrentPage(1);setFeedbackFilter("all");setChatSearch("");
    }
    navigate(tab);
    if(tab==="follow-ups")setTodayQueue(true);
  };
  const handleViewLeadChat = (lead:ProspectiveLeadItem)=>{
    if(!lead.conversation_id||!allowed("chats",permissions))return;
    go("chats",{span:period("All records")});
    void handleSelectConversation(lead.conversation_id);
  };
  function navigate(tab:typeof activeTab){
    setMore(false);setTarget("");setActiveTab(tab);setTodayQueue(false);setActionNotice(null);
    const url=new URL(window.location.href);
    ["cid","chat_id","conv_id"].forEach(k=>url.searchParams.delete(k));
    url.searchParams.set("tab",tab);
    history.replaceState(null,"",url.toString());
  }

  const totalPages = Math.max(1, Math.ceil(conversationsTotal / pageSize));

  // Authentication Box
  if (!adminKey) {
    return (
      <StaffLogin
        onBackToChat={onBackToChat}
        initialError={error}
        onSuccess={(key,identity) => {
          if(identity){
            safeSession.removeItem("university_ai_admin_key");
            setPermissions(identity);
            keepStaffSession(key,identity);
            const start=firstTab(identity);
            linkedChat.current=firstChat(start);
            setActiveTab(start)
          }else safeSession.setItem("university_ai_admin_key", key);
          setError(null);
          setAdminKey(key);
        }}
      />
    );
  }

  const ALL_NAV: { key: typeof activeTab; label: string; icon: React.ReactNode; count?: number }[] = [
    { key: "overview", label: "Today", icon: <NavIcon d="M3 3v18h18M7 16l4-4 3 3 5-6" /> },
    { key: "leads", label: "Students", icon: <NavIcon d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM23 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75" /> },
    { key: "chats", label: "Student chats", icon: <NavIcon d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" /> },
    { key: "follow-ups", label: "Follow-ups", icon: <NavIcon d="M8 5h12v16H4V5h4M8 3h8v4H8zM8 14l3 3 5-6" /> },
    { key:"sources",label:"Sources & reports",icon:<NavIcon d="M12 2a10 10 0 1 0 0 20 10 10 0 1 0 0-20z M2 12h20M12 2q-9 10 0 20 9-10 0-20"/> },
    { key: "documents", label: "Knowledge base", icon: <NavIcon d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20V2H6.5A2.5 2.5 0 0 0 4 4.5v15zM20 22H6.5A2.5 2.5 0 0 1 4 19.5" /> },
    { key: "feedback", label: "Feedback", icon: <NavIcon d="M14 9V5a3 3 0 0 0-6 0v4M5 9h14l-1 12H6L5 9z" /> },
    { key: "media", label: "Campus media", icon: <NavIcon d="M23 7l-7 5 7 5V7zM1 5h15v14H1z" /> },
    { key: "agent", label: "Agent & counsellors", icon: <NavIcon d="M12 2a3 3 0 0 0-3 3v1H7a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-2V5a3 3 0 0 0-3-3zM9 13h.01M15 13h.01M9 17h6" /> },
    { key:"cleanup",label:"Data controls",icon:<NavIcon d="M12 2 3 6v6q0 6 9 10 9-4 9-10V6Z M8 12l3 3 5-6"/> },
    { key:"assigned",label:"My students",icon:<NavIcon d="M4 4h16v16H4z M8 9h8M8 14h8"/> },
    { key:"access",label:"Staff access",icon:<NavIcon d="M3 4l9-2 9 2v7c0 6-5 9-9 11-4-2-9-5-9-11z M8 11l3 3 5-6"/> },
    { key:"security",label:"My security",icon:<NavIcon d="M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3"/> },
  ];
  const NAV=ALL_NAV.filter(n=>allowed(n.key,permissions));
  const activeLabel = NAV.find((n) => n.key === activeTab)?.label || "Dashboard";

  return (
    <div className="admin-container adm-shell">
      <aside className="adm-sidebar" aria-label="Admin navigation">
        <div className="adm-side-brand">
          <img src="/sru-logo.png" alt="SR University" />
          <div>
            <div className="adm-side-name">SRU Buddy</div>
            <div className="adm-side-sub">Admissions CRM</div>
          </div>
        </div>
        <nav className="adm-side-nav">
          {NAV.map((n) => (
            <React.Fragment key={n.key}>
            {["overview","sources","documents","access"].includes(n.key)&&<span className="crm-nav-title">
              {n.key==="overview"?"Admissions":n.key==="sources"?"Insights":n.key==="access"?"Administration":"Management"}
            </span>}
            <button key={n.key} type="button" className={`adm-side-link ${activeTab === n.key ? "active" : ""}`}
                    aria-current={activeTab === n.key ? "page" : undefined} onClick={() => navigate(n.key)}>
              <span className="adm-side-icon">{n.icon}</span>
              <span className="adm-side-label">{n.label}</span>
              {typeof n.count === "number" && n.count > 0 && <span className="adm-side-count">{n.count}</span>}
            </button>
            </React.Fragment>
          ))}
        </nav>
        <div className="adm-side-foot">
          <span className="adm-live">{permissions.actor}</span>
          <button type="button" className="adm-side-signout" onClick={()=>handleLogout()}>Sign out</button>
        </div>
      </aside>

      <div className="adm-body">
      <header className="admin-header adm-topbar">
        <div className="adm-top-left">
          <img src="/sru-logo.png" alt="" className="adm-top-logo" />
          <h1 className="adm-top-title">{activeLabel}</h1>
        </div>
        <div className="admin-header-actions">
          <button aria-label="Open student chat" className="admin-btn-secondary adm-top-btn" onClick={()=>{if(adminKey.startsWith("crm1_")&&!isCrmHost())handleLogout();onBackToChat()}}>
            <NavIcon d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" /> <span>Open student chat</span>
          </button>
          <button className="admin-btn-secondary adm-top-btn adm-top-signout" onClick={()=>handleLogout()}>Sign out</button>
        </div>
      </header>

      <nav className="crm-mobile" data-compact={NAV.length <= 3 || undefined} aria-label="Mobile navigation">
        {NAV.slice(0,3).map(n=><button type="button" key={n.key} aria-current={activeTab===n.key?"page":undefined} onClick={()=>navigate(n.key)}>{n.icon}{n.key==="chats"?"Chats":n.label}</button>)}
        <button type="button" aria-expanded={more} className={NAV.slice(3).some(n=>n.key===activeTab)?"on":undefined}
          onClick={()=>setMore(!more)}><NavIcon d="M4 6h16M4 12h16M4 18h16"/>More {more?"−":"+"}</button>
        {more&&<div>{NAV.slice(3).map(n=><button type="button" key={n.key} aria-current={activeTab===n.key?"page":undefined} onClick={()=>navigate(n.key)}>{n.icon}{n.label}</button>)}</div>}
      </nav>
      {allowed("agent", permissions) && <>
      {/* Students waiting to talk to a counsellor (v4.12.0): rings on every tab */}
      {adminKey && activeTab !== "agent" && (
        <LiveRequestBanner adminKey={adminKey} onOpen={() => navigate("agent")} />
      )}
      </>}

      {/* Action Notification Toast */}
      {actionNotice && (
        <div role="status" className={`admin-toast toast-${actionNotice.type}`}>
          <span>{actionNotice.text}</span>
          <button aria-label="Dismiss notice" className="toast-close-btn" onClick={() => setActionNotice(null)}>
            ✕
          </button>
        </div>
      )}

      {exporting&&<ExportDialog kind={exporting} total={exporting==="students"?leadsTotal:conversationsTotal}
        period={(()=>{const r=exporting==="students"?leadHostelFilters:chatRange;return exporting==="chats"&&chatRange.active?"Active in last 5 minutes":r.dateFrom?[...new Set([r.dateFrom,r.dateTo])].map((d)=>plainDay(d,true)).join(" – "):"All records"})()}
        privateAccess={permissions.private} busy={isExportingAll||isExportingLeads} close={()=>setExporting(null)}
        download={(fmt,masked)=>exporting==="students"?handleExportLeads(masked):exportChats(fmt,masked)}/>}
      <main key={activeTab} className="admin-main-scroll">
        {isLoading && (activeTab==="feedback"||activeTab==="documents") ? (
          <div className="admin-loading-state">
            <div className="admin-spinner"></div>
            <p>Loading dashboard data...</p>
          </div>
        ) : (
          <>
            {/* =========================================================================
                TAB 1: PROSPECTIVE LEADS & ADMISSIONS CONVERSION
                ========================================================================= */}
            {activeTab === "follow-ups" && <FollowUps adminKey={adminKey} actor={permissions.actor} initialToday={todayQueue}/>}
            {activeTab === "leads" && (
              <LeadsTab
                adminKey={adminKey}
                leads={leads}
                leadsTotal={leadsTotal}
                actor={permissions.actor}
                go={go}
                leadSearch={leadSearch}
                setLeadSearch={setLeadSearch}
                leadProgramFilter={leadProgramFilter}
                setLeadProgramFilter={setLeadProgramFilter}
                leadSourceFilter={leadSourceFilter}
                setLeadSourceFilter={setLeadSourceFilter}
                leadStatusFilter={leadStatusFilter}
                setLeadStatusFilter={setLeadStatusFilter}
                leadHostelFilters={leadHostelFilters}
                setLeadHostelFilters={setLeadHostelFilters}
                leadsRefreshedAt={leadsRefreshedAt}
                leadPage={leadPage}
                setLeadPage={setLeadPage}
                leadPageSize={leadPageSize}
                isExportingLeads={isExportingLeads}
                updatingLeadId={updatingLeadId}
                formatProgramInterest={formatProgramInterest}
                onRefresh={() =>
                  loadLeadsOnly(
                    adminKey,
                    leadPage,
                    leadPageSize,
                    leadSearch,
                    leadProgramFilter,
                    leadSourceFilter,
                    leadStatusFilter,
                    leadHostelFilters
                  )
                }
                onExportLeads={(!permissions.role||permissions.permissions?.includes("exports"))?()=>setExporting("students"):undefined} showReport={allowed("overview",permissions)}
                onUpdateLeadStatus={handleUpdateLeadStatus}
                onViewLeadChat={handleViewLeadChat}
                onOpenLiveStudentChat={handleOpenLiveStudentChat}
              />
            )}

            {/* =========================================================================
                TAB 2: STUDENT CHATS AUDIT & MODEL IMPROVEMENT
                ========================================================================= */}
            {activeTab === "chats" && (
              <div className="tab-pane-container chats-pane">
                <div className="crm-line crm-wrap">
                  <Dates value={chatRange} onChange={r=>{setChatRange({...chatRange,...r,active:false});setCurrentPage(1);setSelectedConvId(null)}}/>
                  <div className="crm-flex crm-pick">
                    <SitePicker adminKey={adminKey} value={chatRange.website||""}
                      onChange={website=>{setChatRange({...chatRange,website});setCurrentPage(1)}}/>
                    <select className="admin-select" aria-label="Chosen language" value={chatRange.language||""}
                      onChange={e=>{setChatRange({...chatRange,language:e.target.value});setCurrentPage(1)}}>
                      <option value="">All languages</option>
                      {LANGUAGES.map(l=><option key={l.code} value={l.code}>{l.name}</option>)}
                    </select>
                    <button type="button" className="crm-quiet" aria-pressed={!!chatRange.active} onClick={()=>{setChatRange({...period(),active:!chatRange.active});setCurrentPage(1)}}>Active · 5 min</button>
                  </div>
                </div>
                <div className="admin-toolbar-card">
                  <div className="toolbar-filters">
                    <div className="admin-search-wrap">
                      <input
                        type="text"
                        className="admin-input-search"
                        aria-label="Search chats by question, answer, topic, mobile number or session ID"
                        placeholder="Search topic, mobile or session ID"
                        value={chatSearch}
                        onChange={(e) => {
                          setChatSearch(e.target.value);
                          setCurrentPage(1);
                        }}
                      />
                      {chatSearch && (
                        <button
                          type="button"
                          aria-label="Clear search"
                          className="search-clear-btn"
                          onClick={() => {
                            setChatSearch("");
                            setCurrentPage(1);
                          }}
                        >
                          ✕
                        </button>
                      )}
                    </div>

                    <div className="filter-chips-list">
                      <button
                        type="button"
                        aria-pressed={feedbackFilter === "all"}
                        className={`filter-chip ${feedbackFilter === "all" ? "active" : ""}`}
                        onClick={() => {
                          setFeedbackFilter("all");
                          setCurrentPage(1);
                        }}
                      >
                        All chats ({conversationsTotal})
                      </button>
                      <button
                        type="button"
                        aria-pressed={feedbackFilter === "positive"}
                        className={`filter-chip ${feedbackFilter === "positive" ? "active" : ""}`}
                        onClick={() => {
                          setFeedbackFilter("positive");
                          setCurrentPage(1);
                        }}
                      >
                        Helpful
                      </button>
                      <button
                        type="button"
                        aria-pressed={feedbackFilter === "negative"}
                        className={`filter-chip ${feedbackFilter === "negative" ? "active" : ""}`}
                        onClick={() => {
                          setFeedbackFilter("negative");
                          setCurrentPage(1);
                        }}
                      >
                        Not helpful
                      </button>
                      <button
                        type="button"
                        aria-pressed={feedbackFilter === "none"}
                        className={`filter-chip ${feedbackFilter === "none" ? "active" : ""}`}
                        onClick={() => {
                          setFeedbackFilter("none");
                          setCurrentPage(1);
                        }}
                      >
                        No feedback
                      </button>
                    </div>
                  </div>

                  <div className="toolbar-actions">
                    <button
                      className="admin-btn-primary"
                      style={permissions.role&&!permissions.permissions?.includes("exports")?{display:"none"}:undefined} disabled={isExportingAll || conversationsTotal === 0}
                      onClick={()=>setExporting("chats")}
                      title="Export the filtered messages"
                    >
                      {isExportingAll ? "Preparing…" : "Export chats"}
                    </button>
                  </div>
                </div>

                {/* Dual Pane Audit Workspace */}
                <div className={`chat-audit-layout ${selectedConvId ? "has-selection" : ""}`}>
                  {/* Left Column: Conversation List */}
                  <div className="chat-audit-sidebar">
                    <div className="sidebar-head">
                      <span>Conversations ({conversations.length} of {conversationsTotal})</span>
                      <button
                        className="btn-link-action"
                        onClick={() =>
                          loadConversationsOnly(adminKey, currentPage, pageSize, chatSearch, feedbackFilter)
                        }
                        title="Refresh conversations list"
                      >
                        ↻ Refresh
                      </button>
                    </div>

                    {conversations.length === 0 ? (
                      <div className="sidebar-empty">
                        <p>No chats match these filters.</p>
                      </div>
                    ) : (
                      <div className="sidebar-scroll-list">
                        {conversations.map((c) => {
                          const isSelected = selectedConvId === c.id;
                          return (
                            <button
                              type="button"
                              key={c.id}
                              className={`conv-list-item cv-item ${isSelected ? "selected" : ""}`}
                              aria-current={isSelected ? "true" : undefined}
                              onClick={() => handleSelectConversation(c.id)}
                            >
                              <span className={`cv-avatar ${c.student?.name ? "" : "is-unknown"}`} aria-hidden="true">
                                {initials(c.student?.name)}
                              </span>
                              <span className="cv-main">
                                <span className="cv-top">
                                  <strong className="cv-name">{c.student?.name || "Student (name not given)"}</strong>
                                  <time className="cv-time" dateTime={c.updated_at}
                                        title={formatAdminShortDateTime(c.updated_at)}>{chatWhen(c.updated_at)}</time>
                                </span>
                                <span className="cv-topic">{c.title || "Untitled conversation"}</span>
                                {c.last_message_preview && (
                                  <span className="cv-preview">{plainPreview(c.last_message_preview)}</span>
                                )}
                                <span className="cv-tags">
                                  {c.website&&<span className="cv-tag">{c.website}</span>}
                                  {c.student?.program && <span className="cv-tag">{c.student.program}</span>}
                                  {c.student?.marks && <span className="cv-tag">{c.student.marks}</span>}
                                  {c.student?.request && <span className="cv-tag is-req">{requestLabel(c.student.request)}</span>}
                                  <span className="cv-tag is-muted">{c.message_count} messages</span>
                                  {c.positive_feedback_count > 0 && <span className="cv-tag is-good">Helpful {c.positive_feedback_count}</span>}
                                  {c.negative_feedback_count > 0 && <span className="cv-tag is-bad">Not helpful {c.negative_feedback_count}</span>}
                                </span>
                              </span>
                            </button>
                          );
                        })}
                      </div>
                    )}

                    {/* Pagination Bar */}
                    <div className="sidebar-pagination">
                      <div className="page-nav-btns">
                        <button
                          className="admin-btn-secondary btn-icon"
                          aria-label="Previous page"
                          disabled={currentPage <= 1}
                          onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                        >
                          ←
                        </button>
                        <span className="page-number-text">
                          {currentPage} / {totalPages}
                        </span>
                        <button
                          className="admin-btn-secondary btn-icon"
                          aria-label="Next page"
                          disabled={currentPage >= totalPages}
                          onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
                        >
                          →
                        </button>
                      </div>

                      <div className="page-size-selector">
                        <span>Show:</span>
                        <select
                          className="admin-select select-compact"
                          aria-label="Chats per page"
                          value={pageSize}
                          onChange={(e) => {
                            setPageSize(Number(e.target.value));
                            setCurrentPage(1);
                          }}
                        >
                          <option value={25}>25</option>
                          <option value={50}>50</option>
                          <option value={100}>100</option>
                          <option value={1000}>All</option>
                        </select>
                      </div>
                    </div>
                  </div>

                  {/* Right Column: Full Conversation Transcript */}
                  <div className="chat-audit-content">
                    {isLoadingDetail ? (
                      <div className="admin-loading-state">
                        <div className="admin-spinner"></div>
                        <p>Loading full conversation thread...</p>
                      </div>
                    ) : selectedConvDetail ? (
                      <div className="transcript-box">
                            <button type="button" className="admin-mobile-back" onClick={() => {setSelectedConvId(null);navigate("chats")}}>
                              ← All chats
                            </button>
                            {/* Header: who the student is, then the actions (v4.15.1) */}
                            {(() => {
                              const st = selectedConvDetail.student || null;
                              const name = st?.name || matchedLead?.name || "";
                              const digits = (st?.phone||"").replace(/\D/g,"");
                              const dial=digits.length===10&&!st?.phone?.startsWith("+")?"91"+digits:digits;
                              const source=selectedConvDetail.messages.findLast(m=>m.role==="user"&&(m.metadata?.origin?.host??"Unknown")!=="Unknown")?.metadata?.origin;
                              const site=source?.host||selectedConvDetail.website;
                              const program = st?.program || matchedLead?.program_interest || "";
                              const marks = st?.marks || matchedLead?.score || "";
                              return (
                                <div className="cv-head">
                                  <div className="cv-student">
                                    <span className={`cv-avatar cv-avatar-lg ${name ? "" : "is-unknown"}`} aria-hidden="true">{initials(name)}</span>
                                    <div className="cv-student-info">
                                      <h3 className="cv-student-name">
                                        {name || "Student (name not given)"}
                                        {st?.is_parent && <span className="cv-tag">Parent</span>}
                                      </h3>
                                      {dial.length >= 10 && dial.length<=15 && (
                                        <div className="cv-contact">
                                          <a className="cv-contact-link" href={`tel:+${dial}`}>Call · {digits.length===10?prettyPhone(digits):"+"+dial}</a>
                                          <a className="cv-contact-link" href={`https://wa.me/${dial}`} target="_blank" rel="noopener noreferrer">WhatsApp</a>
                                        </div>
                                      )}
                                      <div className="cv-tags">
                                        {site&&<span className="cv-tag">{[site,source?.placement].filter(Boolean).join(" · ")}</span>}
                                        {st?.language&&<span className="cv-tag">{languageByCode(st.language)?.name||st.language}</span>}
                                        {program && <span className="cv-tag">{program}</span>}
                                        {marks && <span className="cv-tag">Marks {marks}</span>}
                                        {st?.scholarship_percent != null && <span className="cv-tag is-good">{st.scholarship_percent}% scholarship</span>}
                                        {st?.request && <span className="cv-tag is-req">{requestLabel(st.request)}</span>}
                                        {(st?.lead_status || matchedLead?.status) && (
                                          <span className={`cv-tag status-${st?.lead_status || matchedLead?.status}`}>Lead: {sentence(st?.lead_status || matchedLead?.status || "")}</span>
                                        )}
                                      </div>
                                      <div className="cv-meta">
                                        <span title={selectedConvDetail.title}>{selectedConvDetail.title}</span>
                                        <span aria-hidden="true">·</span>
                                        <span>{new Date(selectedConvDetail.created_at).toLocaleString("en-IN", { timeZone:"Asia/Kolkata", dateStyle: "medium", timeStyle: "short" })}</span>
                                        <span aria-hidden="true">·</span>
                                        <span>{selectedConvDetail.messages.length} messages</span>
                                      </div>
                                    </div>
                                  </div>
                                  <div className="cv-actions">
                                    <button type="button" className="admin-btn-primary" onClick={() => handleOpenLiveStudentChat(selectedConvDetail.id)}
                                            title="Open this chat exactly as the student sees it">Open as student</button>
                                    <button type="button" className="admin-btn-secondary" onClick={() => handleCopyFullTranscriptText(selectedConvDetail)}>
                                      {copiedTranscript ? "Copied" : "Copy chat"}
                                    </button>
                                    <details className="cv-more">
                                      <summary className="admin-btn-secondary">More</summary>
                                      <div className="cv-menu" role="menu">
                                        <button type="button" role="menuitem" onClick={() => handleCopyShareableChatLink(selectedConvDetail.id)}>Copy link to this chat</button>
                                        <button type="button" role="menuitem" onClick={handlePrintPdf}>Print / save as PDF</button>
                                        {permissions.private&&<button type="button" role="menuitem" onClick={() => handleExportSingleJson(selectedConvDetail)}>Download full JSON</button>}
                                        <button type="button" role="menuitem" onClick={() => handleCopyConvId(selectedConvDetail.id)}>
                                          {copiedChatId === selectedConvDetail.id ? "ID copied" : "Copy conversation ID"}
                                        </button>
                                        {(!permissions.role || permissions.role==="Super Admin") && <button type="button" role="menuitem" className="is-danger" onClick={() => handleDeleteConversation(selectedConvDetail.id)}>Review deletion</button>}
                                      </div>
                                    </details>
                                  </div>
                                </div>
                              );
                            })()}

                            {/* View Controls Sub-bar */}
                            <div className="transcript-sub-bar">
                              <div className="transcript-view-toggle">
                                <button
                                  className={`view-toggle-btn ${transcriptViewMode === "student" ? "active" : ""}`}
                                  onClick={() => setTranscriptViewMode("student")}
                                  title="Exact student view with Markdown tables, cards, avatars, and chips"
                                >
                                  Student View
                                </button>
                                <button
                                  className={`view-toggle-btn ${transcriptViewMode === "inspector" ? "active" : ""}`}
                                  onClick={() => setTranscriptViewMode("inspector")}
                                  title="Developer inspection view with telemetry and exemplar promotion"
                                >
                                  Inspector View
                                </button>
                              </div>
                              <div className="transcript-inline-search">
                                <span className="search-icon"></span>
                                <input
                                  type="text"
                                  placeholder="Search inside this dialogue..."
                                  value={transcriptFilterText}
                                  onChange={(e) => setTranscriptFilterText(e.target.value)}
                                  className="transcript-search-input"
                                />
                                {transcriptFilterText && (
                                  <button className="clear-search-btn" onClick={() => setTranscriptFilterText("")}>
                                    ×
                                  </button>
                                )}
                              </div>
                            </div>

                            {/* Dialogue Thread */}
                            <div className="transcript-scroll-area" ref={detailScrollRef}>
                              {filteredMessages.length === 0 ? (
                                <p className="transcript-empty-text">
                                  {transcriptFilterText
                                    ? `No messages matched "${transcriptFilterText}".`
                                    : "No messages recorded in this conversation."}
                                </p>
                              ) : (
                                filteredMessages.map((m) => {
                                  const isUser = m.role === "user";
                                  const messageDay=isoDay(0,Date.parse(m.created_at));
                                  const outside=chatRange.dateFrom&&(messageDay<chatRange.dateFrom||messageDay>chatRange.dateTo);

                                  if (transcriptViewMode === "student") {
                                    return (
                                      <div
                                        key={m.id}
                                        className={`transcript-bubble-wrap ${isUser ? "role-user" : "role-assistant"}`}
                                      >
                                        <div className={`transcript-avatar ${isUser ? "student-avatar" : "bot-avatar"}`} aria-hidden="true">
                                          {isUser ? initials(selectedConvDetail.student?.name || matchedLead?.name) : "SRU"}
                                        </div>
                                        <div className="transcript-bubble-box">
                                          <div className="transcript-bubble-meta">
                                            {outside&&<span className="cv-tag">Outside filter · {messageDay}</span>}
                                            <span className="sender-name">{isUser ? ((selectedConvDetail.student?.name || "").split(" ")[0] || "Student") : "SRU Buddy"}</span>
                                            {!isUser && <span className="bot-role-tag">AI Guide</span>}
                                            {m.model && <span className="msg-model-tag">{m.model}</span>}
                                            <span className="msg-time">
                                              {new Date(m.created_at).toLocaleTimeString("en-IN", {timeZone:"Asia/Kolkata",
                                                hour: "2-digit",
                                                minute: "2-digit",
                                              })}
                                            </span>
                                          </div>

                                          {/* Message Content with Markdown Support */}
                                          <div className={`transcript-bubble-content ${isUser ? "user-text" : "bot-markdown"}`}>
                                            {isUser ? (
                                              m.content
                                            ) : (
                                              <MarkdownContent content={m.content} />
                                            )}
                                          </div>

                                          {/* Visual Cards Rendered */}
                                          {!isUser && m.cards && m.cards.length > 0 && (
                                            <div className="transcript-cards-area">
                                              {m.cards.map((card, cIdx) => (
                                                <div key={cIdx} className="transcript-card-item">
                                                  <RenderCard card={card} />
                                                </div>
                                              ))}
                                            </div>
                                          )}

                                          {/* Visual Quick Response Chips Rendered */}
                                          {!isUser && m.suggestions && m.suggestions.length > 0 && (
                                            <div className="transcript-chips-area">
                                              <span className="chips-title">Quick Responses Shown:</span>
                                              <div className="chips-flex">
                                                {m.suggestions.map((chip, sIdx) => (
                                                  <span key={sIdx} className="transcript-chip-pill">
                                                    {chip}
                                                  </span>
                                                ))}
                                              </div>
                                            </div>
                                          )}

                                          {/* Grounded Sources */}
                                          {m.sources && m.sources.length > 0 && (
                                            <div className="msg-sources-box">
                                              <div className="sources-headline">
                                                Sources used ({m.sources.length}):
                                              </div>
                                              <div className="sources-tags-list">
                                                {m.sources.map((src, i) => (
                                                  <div key={i} className="source-citation-chip">
                                                                                                        <span className="src-title">{src.title}</span>
                                                    {src.page && <span className="src-page">(Page {src.page})</span>}
                                                    {src.department && (
                                                      <span className="src-dept">[{src.department}]</span>
                                                    )}
                                                  </div>
                                                ))}
                                              </div>
                                            </div>
                                          )}

                                          {/* User Feedback Alert */}
                                          {m.feedback && (
                                            <div
                                              className={`msg-feedback-alert ${
                                                m.feedback.rating === 1 ? "fb-positive" : "fb-negative"
                                              }`}
                                            >
                                              <span>
                                                {m.feedback.rating === 1
                                                  ? "Student rated helpful"
                                                  : "Student rated not helpful"}
                                              </span>
                                              {m.feedback.comment && (
                                                <span className="feedback-comment-quote">
                                                  — "{m.feedback.comment}"
                                                </span>
                                              )}
                                            </div>
                                          )}
                                        </div>
                                      </div>
                                    );
                                  }

                                  // Inspector / Telemetry View Mode
                                  return (
                                    <div
                                      key={m.id}
                                      className={`transcript-message-bubble ${isUser ? "role-user" : "role-assistant"}`}
                                    >
                                      <div className="msg-header-row">
                                        <span className="msg-role-badge">
                                          {isUser ? "Student" : "SRU Buddy"}
                                        </span>
                                        {m.model && <span className="msg-model-tag">{m.model}</span>}
                                        <span className="msg-timestamp">
                                          {new Date(m.created_at).toLocaleTimeString("en-IN", {timeZone:"Asia/Kolkata",
                                            hour: "2-digit",
                                            minute: "2-digit",
                                            second: "2-digit",
                                          })}
                                        </span>
                                      </div>

                                      <div className="msg-body-content inspector-content">
                                        <pre className="inspector-raw-text">{m.content}</pre>
                                      </div>

                                      {/* Grounded Sources */}
                                      {m.sources && m.sources.length > 0 && (
                                        <div className="msg-sources-box">
                                          <div className="sources-headline">
                                            Sources used ({m.sources.length}):
                                          </div>
                                          <div className="sources-tags-list">
                                            {m.sources.map((src, i) => (
                                              <div key={i} className="source-citation-chip">
                                                                                                <span className="src-title">{src.title}</span>
                                                {src.page && <span className="src-page">(Page {src.page})</span>}
                                                {src.department && (
                                                  <span className="src-dept">[{src.department}]</span>
                                                )}
                                              </div>
                                            ))}
                                          </div>
                                        </div>
                                      )}

                                      {/* User Feedback */}
                                      {m.feedback && (
                                        <div
                                          className={`msg-feedback-alert ${
                                            m.feedback.rating === 1 ? "fb-positive" : "fb-negative"
                                          }`}
                                        >
                                          <span>
                                            {m.feedback.rating === 1
                                              ? "Student rated helpful"
                                              : "Student rated not helpful"}
                                          </span>
                                          {m.feedback.comment && (
                                            <span className="feedback-comment-quote">
                                              — "{m.feedback.comment}"
                                            </span>
                                          )}
                                        </div>
                                      )}

                                      {/* Model Improvement Action on Assistant Responses */}
                                      {!isUser && (
                                        <div className="msg-exemplar-action">
                                          <button
                                            className="btn-exemplar-promote"
                                            disabled={promotingMessageId === m.id}
                                            onClick={() => handlePromoteExemplar(m, selectedConvDetail.messages)}
                                            title="Check the facts first. SRU Buddy will use this answer as a reference for similar questions (it does not retrain the model)."
                                          >
                                            {promotingMessageId === m.id
                                              ? "Saving…"
                                              : "Save as approved answer"}
                                          </button>
                                        </div>
                                      )}
                                    </div>
                                  );
                                })
                              )}
                            </div>
                          </div>
                    ) : (
                      <div className="admin-empty-state transcript-placeholder">
                        <h3>Choose a chat</h3>
                        <p>
                          Its questions, answers, sources and ratings open here.
                        </p>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            )}

            {/* =========================================================================
                TAB 3: OVERVIEW STATS & AI TRAINING GUIDE
                ========================================================================= */}
            {activeTab==="access"&&allowed("access",permissions)&&<StaffPanel adminKey={adminKey} identity={permissions} logout={handleLogout}/>}
            {activeTab==="security"&&<MySecurity adminKey={adminKey} identity={permissions} logout={handleLogout}/>}
            {activeTab==="assigned"&&<MyStudents adminKey={adminKey}/>}
            {activeTab==="overview"&&<Admissions mode="today" adminKey={adminKey} go={go}/>}
            {activeTab==="sources"&&<Admissions mode="sources" adminKey={adminKey} go={go}/>}
            {activeTab==="cleanup"&&<DataControls adminKey={adminKey} target={target} permissions={permissions}
              clearTarget={()=>setTarget("")} onRemoved={()=>{setLeads([]);setConversations([]);setSelectedConvDetail(null);setSelectedConvId(null);setFeedback([])}}/>}
            {activeTab==="documents"&&stats&&<details className="crm-panel crm-approved"><summary>Approved answers &amp; knowledge guide</summary>
              <OverviewTab stats={stats} adminKey={adminKey}/></details>}

            {activeTab === "documents" && (
              <DocumentsTab
                documents={documents}
                uploadSuccess={uploadSuccess}
                uploadTitle={uploadTitle}
                setUploadTitle={setUploadTitle}
                uploadType={uploadType}
                setUploadType={setUploadType}
                uploadDept={uploadDept}
                setUploadDept={setUploadDept}
                setUploadFile={setUploadFile}
                isUploading={isUploading}
                onUpload={handleUpload}
                onDeactivate={handleDeactivate}
              />
            )}

            {activeTab === "agent" && adminKey && <AgentControlTab adminKey={adminKey} />}
            {activeTab === "media" && adminKey && <CampusMediaTab adminKey={adminKey} />}

            {activeTab === "feedback" && <FeedbackTab feedback={feedback} adminKey={adminKey} onChat={id=>{go("chats",{span:period("All records")});void handleSelectConversation(id)}} />}
          </>
        )}
      </main>
      </div>
    </div>
  );
}
