import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { Disclaimer, ROUTE_OF, Shell } from "./components/Layout";
import { Loading, Notice } from "./components/ui";
import { Account } from "./pages/Account";
import { Consent } from "./pages/Consent";
import { Landing } from "./pages/Landing";
import { MarketPage } from "./pages/Market";
import { PlannerPage } from "./pages/Planner";
import { ResearchPage } from "./pages/Research";
import { SectorsPage } from "./pages/Sectors";
import { WatchlistPage } from "./pages/Watchlist";
import { JournalPage } from "./pages/Journal";

const AdminPage = lazy(() => import("./pages/Admin").then((m) => ({ default: m.AdminPage })));

function Gate({ tab, children }: { tab: string; children: ReactNode }) {
  const { me } = useAuth();
  if (!me!.nav.includes(tab)) return <Notice tone="info">This part of the app is not available for your account.</Notice>;
  return <>{children}</>;
}

export function App() {
  const { me, loading, error } = useAuth();
  const { pathname } = useLocation();
  if (loading) return <div className="center-page"><Loading rows={3} /></div>;
  if (error) return <div className="center-page"><Notice tone="bad">{error} Check that the API is running, then reload.</Notice></div>;
  if (!me) return <Landing />;
  if (!me.consent) return <><Consent /><Disclaimer /></>;
  const first = ROUTE_OF[me.nav[0]] ?? "/market";
  return (
    <Shell>
      <ErrorBoundary resetKey={pathname}><Suspense fallback={<Loading />}>
        <Routes>
          <Route path="/" element={<Navigate to={me.nav.includes("Market") ? "/market" : first} replace />} />
          <Route path="/market" element={<Gate tab="Market"><MarketPage /></Gate>} />
          <Route path="/research" element={<Gate tab="Stock Research"><ResearchPage /></Gate>} />
          <Route path="/research/:symbol" element={<Gate tab="Stock Research"><ResearchPage /></Gate>} />
          <Route path="/sectors" element={<Gate tab="Sectors"><SectorsPage /></Gate>} />
          <Route path="/planner" element={<Gate tab="Trade Planner"><PlannerPage /></Gate>} />
          <Route path="/planner/:symbol" element={<Gate tab="Trade Planner"><PlannerPage /></Gate>} />
          <Route path="/journal" element={<Gate tab="Trade Journal"><JournalPage /></Gate>} />
          <Route path="/watchlist" element={<Gate tab="Watch List"><WatchlistPage /></Gate>} />
          <Route path="/admin" element={<Gate tab="Admin"><AdminPage /></Gate>} />
          <Route path="/account" element={<Account />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense></ErrorBoundary>
    </Shell>
  );
}
