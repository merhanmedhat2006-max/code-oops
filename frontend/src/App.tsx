import { Routes, Route } from "react-router-dom";
import Landing from "./pages/Landing";
import Login from "./pages/Login";
import Repositories from "./pages/Repositories";
import AnalysisProgress from "./pages/AnalysisProgress";
import Dashboard from "./pages/Dashboard";
import Findings from "./pages/Findings";
import ProjectMap from "./pages/ProjectMap";
import History from "./pages/History";
import Chat from "./pages/Chat";

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/login" element={<Login />} />

      {/* REAL GitHub analysis */}
      <Route path="/repositories" element={<Repositories />} />
      <Route path="/repo/:owner/:repo/analyzing" element={<AnalysisProgress />} />
      <Route path="/repo/:owner/:repo/dashboard" element={<Dashboard />} />
      <Route path="/repo/:owner/:repo/findings" element={<Findings />} />
      <Route path="/repo/:owner/:repo/map" element={<ProjectMap />} />
      <Route path="/repo/:owner/:repo/history" element={<History />} />
      <Route path="/repo/:owner/:repo/chat" element={<Chat />} />

      {/* DEMO (static data, no keys, separate backend routes) */}
      <Route path="/demo" element={<Repositories demo />} />
      <Route path="/demo/repo/:repo/analyzing" element={<AnalysisProgress />} />
      <Route path="/demo/repo/:repo/dashboard" element={<Dashboard />} />
      <Route path="/demo/repo/:repo/findings" element={<Findings />} />
      <Route path="/demo/repo/:repo/map" element={<ProjectMap />} />
      <Route path="/demo/repo/:repo/history" element={<History />} />
      <Route path="/demo/repo/:repo/chat" element={<Chat />} />
    </Routes>
  );
}
