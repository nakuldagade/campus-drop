import { Navigate, Route, Routes } from "react-router";
import { RequireAuth } from "./features/auth/RequireAuth";
import { SignInPage } from "./features/auth/SignInPage";
import { DevToolsPage } from "./features/dev/DevToolsPage";
import { LandingPage } from "./features/landing/LandingPage";
import { ProfilePage } from "./features/profile/ProfilePage";
import { ComingSoon } from "./features/shell/ComingSoon";
import { HomePage } from "./features/shell/HomePage";
import { ColumnLayout, RootLayout } from "./features/shell/Layouts";

export default function App() {
  return (
    <Routes>
      <Route element={<RootLayout />}>
        <Route index element={<LandingPage />} />
        <Route element={<ColumnLayout tabs={false} />}>
          <Route path="signin" element={<SignInPage />} />
        </Route>
        <Route element={<ColumnLayout />}>
          <Route path="drop" element={<ComingSoon module="drop" />} />
          <Route path="copilot" element={<ComingSoon module="copilot" />} />
          <Route path="fest" element={<ComingSoon module="fest" />} />
          <Route element={<RequireAuth />}>
            <Route path="app" element={<HomePage />} />
            <Route path="profile" element={<ProfilePage />} />
            {import.meta.env.DEV ? <Route path="dev/tools" element={<DevToolsPage />} /> : null}
          </Route>
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
