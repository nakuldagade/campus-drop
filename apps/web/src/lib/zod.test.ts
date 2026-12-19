import { z } from "./zod";

describe("zod config", () => {
  it("turns off Zod's eval-based fast path (the CSP forbids eval)", () => {
    expect(z.core.globalConfig.jitless).toBe(true);
  });
});
