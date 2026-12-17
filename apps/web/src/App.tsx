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
import { AroundPage } from "./features/fest/around/AroundPage";
import { DineoutSlotsPage } from "./features/fest/around/DineoutSlotsPage";
import { SceneEventPage } from "./features/fest/around/SceneEventPage";
import { SceneOrderPage } from "./features/fest/around/SceneOrderPage";
import { BookingsPage } from "./features/fest/BookingsPage";
import { FestPage } from "./features/fest/FestPage";
import { FestQueuePage } from "./features/fest/foodcourt/FestQueuePage";
import { FoodCourtPage } from "./features/fest/foodcourt/FoodCourtPage";
import { PassPage } from "./features/fest/PassPage";
import { ScannerPage } from "./features/fest/scan/ScannerPage";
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
          <Route element={<RequireAuth />}>
            <Route path="app" element={<HomePage />} />
            <Route path="drop" element={<DropTab />} />
            <Route path="copilot" element={<CopilotPage />} />
            <Route path="profile" element={<ProfilePage />} />
            <Route path="fest" element={<FestPage />} />
            <Route path="fest/pass" element={<PassPage />} />
            <Route path="fest/scan" element={<ScannerPage />} />
            <Route path="fest/food" element={<FoodCourtPage />} />
            <Route path="fest/queue" element={<FestQueuePage />} />
            <Route path="fest/around" element={<AroundPage />} />
            <Route path="fest/around/events/:id" element={<SceneEventPage />} />
            <Route path="fest/around/tables/:id" element={<DineoutSlotsPage />} />
            <Route path="fest/events/orders/:id" element={<SceneOrderPage />} />
            <Route path="fest/bookings" element={<BookingsPage />} />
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
