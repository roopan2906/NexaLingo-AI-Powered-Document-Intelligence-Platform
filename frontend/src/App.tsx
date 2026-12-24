import { Navigate, Route, Routes } from "react-router-dom";
import ProtectedRoute from "./components/ProtectedRoute";
import AppLayout from "./layouts/AppLayout";
import Analytics from "./pages/Analytics";
import Chat from "./pages/Chat";
import Comparison from "./pages/Comparison";
import Dashboard from "./pages/Dashboard";
import DocumentDetail from "./pages/DocumentDetail";
import Documents from "./pages/Documents";
import Extraction from "./pages/Extraction";
import { Login, Register } from "./pages/Auth";
import Reports from "./pages/Reports";
import SearchPage from "./pages/Search";
import SettingsPage from "./pages/Settings";
import Summarizer from "./pages/Summarizer";
import Upload from "./pages/Upload";

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/register" element={<Register />} />
      <Route element={<ProtectedRoute />}>
        <Route element={<AppLayout />}>
          <Route index element={<Dashboard />} />
          <Route path="documents" element={<Documents />} />
          <Route path="documents/:id" element={<DocumentDetail />} />
          <Route path="upload" element={<Upload />} />
          <Route path="summarizer" element={<Summarizer />} />
          <Route path="chat" element={<Chat />} />
          <Route path="search" element={<SearchPage />} />
          <Route path="compare" element={<Comparison />} />
          <Route path="extraction" element={<Extraction />} />
          <Route path="analytics" element={<Analytics />} />
          <Route path="reports" element={<Reports />} />
          <Route path="settings" element={<SettingsPage />} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
