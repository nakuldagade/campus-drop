import { QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import type { ReactNode } from "react";
import { API_BASE_URL } from "@/lib/env";
import { createQueryClient } from "@/lib/queryClient";
import { makeRoom } from "@/test/m1";
import { server } from "@/test/msw";
import { keys, useRoomState } from "./api";

function wrapperFor() {
  const client = createQueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  return { client, wrapper };
}

describe("useRoomState", () => {
  afterEach(() => vi.useRealTimers());

  it("polls every 2500 ms with since=<last version>, keeps data on 204 and stops at PENDING_PAYMENT", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const seen: (string | null)[] = [];
    let status: "DRAFT" | "PENDING_PAYMENT" = "DRAFT";
    server.use(
      http.get(`${API_BASE_URL}/rooms/7K3QMD/state`, ({ request }) => {
        const since = new URL(request.url).searchParams.get("since");
        seen.push(since);
        if (since === "3" && status === "DRAFT" && seen.length === 2)
          return new HttpResponse(null, { status: 204, headers: { "X-Room-Version": "3" } });
        if (seen.length >= 3) status = "PENDING_PAYMENT";
        return HttpResponse.json(
          makeRoom({ version: seen.length >= 3 ? 4 : 3, status }),
        );
      }),
    );
    const { wrapper, client } = wrapperFor();
    const { result } = renderHook(() => useRoomState("7K3QMD"), { wrapper });

    await waitFor(() => expect(result.current.data?.version).toBe(3));
    expect(seen).toEqual([null]); // first fetch has no since

    await act(() => vi.advanceTimersByTimeAsync(2400));
    expect(seen).toHaveLength(1); // not before 2500 ms
    await act(() => vi.advanceTimersByTimeAsync(200));
    await waitFor(() => expect(seen).toEqual([null, "3"]));
    expect(client.getQueryData(keys.roomState("7K3QMD"))).toMatchObject({ version: 3 }); // 204 kept it

    await act(() => vi.advanceTimersByTimeAsync(2600));
    await waitFor(() => expect(result.current.data?.status).toBe("PENDING_PAYMENT"));
    expect(seen).toEqual([null, "3", "3"]);

    const calls = seen.length;
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(seen).toHaveLength(calls); // polling has stopped
  });
});
