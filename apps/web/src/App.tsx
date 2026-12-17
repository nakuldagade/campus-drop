import { Navigate, Route, Routes } from "react-router";
import { RequireAuth } from "./features/auth/RequireAuth";
import { SignInPage } from "./features/auth/SignInPage";
import { CopilotPage } from "./features/copilot/CopilotPage";
import { DevToolsPage } from "./features/dev/DevToolsPage";
import { LandingPage } from "./features/landing/LandingPage";
import { CreateRoomPage } from "./features/drop/CreateRoom/CreateRoomPage";
import { CheckoutPage } from "./features/drop/Checkout/CheckoutPage";
import { DropTab } from "./features/drop/DropTab";
import { OrderPage } from "./features/drop/Order/OrderPage";
import { RoomPage } from "./features/drop/Room/RoomPage";
import { MarshalPage } from "./features/marshal/MarshalPage";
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
          <Route path="fest" element={<ComingSoon module="fest" />} />
          <Route element={<RequireAuth />}>
            <Route path="app" element={<HomePage />} />
            <Route path="drop" element={<DropTab />} />
            <Route path="copilot" element={<CopilotPage />} />
            <Route path="profile" element={<ProfilePage />} />
            {import.meta.env.DEV ? <Route path="dev/tools" element={<DevToolsPage />} /> : null}
          </Route>
        </Route>
        <Route element={<ColumnLayout tabs={false} />}>
          <Route element={<RequireAuth />}>
            <Route path="drop/new" element={<CreateRoomPage />} />
            <Route path="r/:code" element={<RoomPage />} />
            <Route path="r/:code/checkout" element={<CheckoutPage />} />
            <Route path="orders/:id" element={<OrderPage />} />
            <Route path="marshal" element={<MarshalPage />} />
          </Route>
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
