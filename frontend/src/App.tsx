import { Outlet, Route, Routes } from "react-router-dom";
import { Sidebar } from "./components/Sidebar";
import { WorkspaceProvider } from "./context/WorkspaceContext";
import Ask from "./pages/Ask";
import ClaimCheck from "./pages/ClaimCheck";
import Compare from "./pages/Compare";
import Explain from "./pages/Explain";
import FigureSearch from "./pages/FigureSearch";
import Home from "./pages/Home";
import Library from "./pages/Library";
import Overview from "./pages/Overview";
import Profile from "./pages/Profile";
import Reader from "./pages/Reader";
import Review from "./pages/Review";
import Sources from "./pages/Sources";
import Trends from "./pages/Trends";
import WorkspaceWizard from "./pages/WorkspaceWizard";
import Workspaces from "./pages/Workspaces";

function Shell() {
  return (
    <WorkspaceProvider>
      <div className="app">
        <Sidebar />
        <main className="main"><Outlet /></main>
      </div>
    </WorkspaceProvider>
  );
}

function NotFound() {
  return <div className="empty"><h3>Page not found</h3></div>;
}

export default function App() {
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route path="/" element={<Home />} />
        <Route path="/workspaces" element={<Workspaces />} />
        <Route path="/workspaces/new" element={<WorkspaceWizard />} />
        <Route path="/w/:id" element={<Overview />} />
        <Route path="/w/:id/profile" element={<Profile />} />
        <Route path="/w/:id/library" element={<Library />} />
        <Route path="/w/:id/ask" element={<Ask />} />
        <Route path="/w/:id/sources" element={<Sources />} />
        <Route path="/w/:id/trends" element={<Trends />} />
        <Route path="/w/:id/review" element={<Review />} />
        <Route path="/w/:id/compare" element={<Compare />} />
        <Route path="/paper/:pid" element={<Reader />} />
        <Route path="/paper/:pid/explain" element={<Explain />} />
        <Route path="/figures" element={<FigureSearch />} />
        <Route path="/claims" element={<ClaimCheck />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
