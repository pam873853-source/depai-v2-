import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { useApp } from "./hooks/useApp";
import AppLayout from "./layouts/AppLayout";
import AuthPage from "./pages/AuthPage";
import ChatPage from "./pages/ChatPage";
import ProjectsPage from "./pages/ProjectsPage";
import FilesPage from "./pages/FilesPage";
import ModelsPage from "./pages/ModelsPage";
import SettingsPage from "./pages/SettingsPage";
import ProfilePage from "./pages/ProfilePage";
import AdminPage from "./pages/AdminPage";
import MaintenancePage from "./pages/MaintenancePage";
import MaintenanceScreen from "./components/MaintenanceScreen";
import { useMaintenance } from "./hooks/useMaintenance";
import { Logo } from "./components/Logo";
import Toasts from "./components/Toasts";

const WorkspacePage = lazy(() => import("./pages/WorkspacePage"));

export default function App() {
  const { user } = useApp();
  const m = useMaintenance();
  // Mode maintenance: selain owner/admin, semua halaman diganti halaman maintenance
  if (m.enabled && !m.admin) return <><MaintenanceScreen m={m} /><Toasts /></>;
  if (user === undefined) {
    return (
      <div className="h-full grid place-items-center">
        <Logo className="h-9 w-9 animate-pulse" />
      </div>
    );
  }
  return (
    <>
      <Routes>
        {!user ? (
          <>
            <Route path="/login" element={<AuthPage mode="login" />} />
            <Route path="/register" element={<AuthPage mode="register" />} />
            <Route path="*" element={<Navigate to="/login" replace />} />
          </>
        ) : (
          <Route element={<AppLayout />}>
            <Route path="/" element={<ChatPage />} />
            <Route path="/c/:id" element={<ChatPage />} />
            <Route path="/projects" element={<ProjectsPage />} />
            <Route path="/projects/:id" element={<Suspense fallback={<div className="h-full grid place-items-center"><Logo className="h-8 w-8 animate-pulse" /></div>}><WorkspacePage /></Suspense>} />
            <Route path="/files" element={<FilesPage />} />
            <Route path="/models" element={<ModelsPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="/profile" element={<ProfilePage />} />
            <Route path="/admin" element={<AdminPage />} />
            <Route path="/admin/maintenance" element={<MaintenancePage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        )}
      </Routes>
      <Toasts />
    </>
  );
}
