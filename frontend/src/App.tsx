import { lazy, Suspense, useEffect, useState } from "react";
import ChatPage from "./pages/ChatPage";
import { setChannel } from "./services/api";
import "./index.css";
import { safeSession } from "./utils/safeStorage";
import { CHAT_HOME, followConsole, isCrmHost, movedConsole } from "./utils/consoleAddress";
import { applySurface, isAdminRoute, isWidgetMode } from "./utils/surface";

const AdminPage = lazy(() => import("./pages/AdminPage"));

function staffMode(): boolean {
  try {
    if (isAdminRoute()) {
      safeSession.setItem("sru_staff_mode", "1");
      return true;
    }
    return safeSession.getItem("sru_staff_mode") === "1";
  } catch {
    return false;
  }
}

function App() {
  const widget = isWidgetMode();
  const [isStaff, setIsStaff] = useState<boolean>(staffMode);
  const [view, setView] = useState<"chat" | "admin">(() =>
    isAdminRoute() ? "admin" : "chat"
  );

  useEffect(() => {
    const moved = () => {
      if (!isWidgetMode() && isAdminRoute()) followConsole(movedConsole(window.location, import.meta.env.BASE_URL), isAdminRoute);
    };
    moved();
    const onHash = () => {
      moved();
      if (isAdminRoute()) {
        setIsStaff(staffMode());
        applySurface("admin");
        setView("admin");
      }
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const backToChat = () => {
    if (isCrmHost()) {
      window.open(CHAT_HOME, "_blank", "noopener");      // the console stays open, and signed in
      return;
    }
    if (window.location.hash) {
      history.replaceState(null, "", window.location.pathname + window.location.search);
    }
    applySurface("page");
    setView("chat");
  };

  if (widget) {
    setChannel("widget");
    return <ChatPage variant="widget" />;
  }

  return view === "admin" ? (
    <Suspense fallback={null}>
      <AdminPage onBackToChat={backToChat} />
    </Suspense>
  ) : (
    <ChatPage
      onOpenAdmin={
        isStaff
          ? () => {
              applySurface("admin");
              setView("admin");
            }
          : undefined
      }
    />
  );
}

export default App;
