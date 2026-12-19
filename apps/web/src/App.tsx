import { Navigate, Route, Routes } from "react-router";
import { RequireAuth } from "./features/auth/RequireAuth";
import { LandingPage } from "./features/landing/LandingPage";
import { ColumnLayout, RootLayout } from "./features/shell/Layouts";
import { lazyPage } from "./lib/lazyPage";

// Only the landing page and the auth guard ship in the main chunk. Every other page loads on
// demand, one chunk per route, and shared code is split out automatically. Sign-in is lazy too:
// its form pulls in Zod and React Hook Form, which a visitor reading the landing page never needs.
const SignInPage = lazyPage(() => import("./features/auth/SignInPage"), "SignInPage");
const HomePage = lazyPage(() => import("./features/shell/HomePage"), "HomePage");
const DropTab = lazyPage(() => import("./features/drop/DropTab"), "DropTab");
const CopilotPage = lazyPage(() => import("./features/copilot/CopilotPage"), "CopilotPage");
const ProfilePage = lazyPage(() => import("./features/profile/ProfilePage"), "ProfilePage");
const DevToolsPage = lazyPage(() => import("./features/dev/DevToolsPage"), "DevToolsPage");
const CreateRoomPage = lazyPage(
  () => import("./features/drop/CreateRoom/CreateRoomPage"),
  "CreateRoomPage",
);
const RoomPage = lazyPage(() => import("./features/drop/Room/RoomPage"), "RoomPage");
const CheckoutPage = lazyPage(
  () => import("./features/drop/Checkout/CheckoutPage"),
  "CheckoutPage",
);
const OrderPage = lazyPage(() => import("./features/drop/Order/OrderPage"), "OrderPage");
const MarshalPage = lazyPage(() => import("./features/marshal/MarshalPage"), "MarshalPage");
const FestPage = lazyPage(() => import("./features/fest/FestPage"), "FestPage");
const PassPage = lazyPage(() => import("./features/fest/PassPage"), "PassPage");
const ScannerPage = lazyPage(() => import("./features/fest/scan/ScannerPage"), "ScannerPage");
const FoodCourtPage = lazyPage(
  () => import("./features/fest/foodcourt/FoodCourtPage"),
  "FoodCourtPage",
);
const FestQueuePage = lazyPage(
  () => import("./features/fest/foodcourt/FestQueuePage"),
  "FestQueuePage",
);
const AroundPage = lazyPage(() => import("./features/fest/around/AroundPage"), "AroundPage");
const SceneEventPage = lazyPage(
  () => import("./features/fest/around/SceneEventPage"),
  "SceneEventPage",
);
const DineoutSlotsPage = lazyPage(
  () => import("./features/fest/around/DineoutSlotsPage"),
  "DineoutSlotsPage",
);
const SceneOrderPage = lazyPage(
  () => import("./features/fest/around/SceneOrderPage"),
  "SceneOrderPage",
);
const BookingsPage = lazyPage(() => import("./features/fest/BookingsPage"), "BookingsPage");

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
