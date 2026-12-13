import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { Spinner } from "./components/ui.jsx";
import NotFound from "./pages/NotFound.jsx";

// Two bundles: the public verify page (what a phone opens from a QR code) and the portal.
const VerifyPage = lazy(() => import("./pages/VerifyPage.jsx"));
const PortalLayout = lazy(() => import("./components/PortalLayout.jsx"));
const Dashboard = lazy(() => import("./pages/portal/Dashboard.jsx"));
const AuthorityPage = lazy(() => import("./pages/portal/AuthorityPage.jsx"));
const AuthorisationPage = lazy(() => import("./pages/portal/AuthorisationPage.jsx"));
const IssuerPage = lazy(() => import("./pages/portal/IssuerPage.jsx"));
const CredentialPage = lazy(() => import("./pages/portal/CredentialPage.jsx"));
const JoinPage = lazy(() => import("./pages/portal/JoinPage.jsx"));
const CredentialsPage = lazy(() => import("./pages/portal/CredentialsPage.jsx"));

function Loading() {
  return <div className="grid min-h-[60vh] place-items-center"><Spinner className="size-6" /></div>;
}

export default function App() {
  return (
    <Suspense fallback={<Loading />}>
      <Routes>
        <Route path="/" element={<Navigate to="/portal" replace />} />
        <Route path="/verify" element={<VerifyPage />} />
        <Route path="/portal" element={<PortalLayout />}>
          <Route index element={<Dashboard />} />
          <Route path="join" element={<JoinPage />} />
          <Route path="credentials" element={<CredentialsPage />} />
          <Route path="authorities/:id" element={<AuthorityPage />} />
          <Route path="authorisations/:tar" element={<AuthorisationPage />} />
          <Route path="issuers/:id" element={<IssuerPage />} />
          <Route path="credentials/:tar" element={<CredentialPage />} />
        </Route>
        <Route path="*" element={<NotFound />} />
      </Routes>
    </Suspense>
  );
}
