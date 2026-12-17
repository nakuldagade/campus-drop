// @vitest-environment node
import vectors from "../../../../../api/fest/tests/vectors/pass_vectors.json";
import type { VerifyKeyOut } from "@/lib/api";
import { verifyPass } from "./verifyPass";

const keys = vectors.verify_keys as VerifyKeyOut[];
const { token, payload } = vectors.valid;
const inside = payload.vf + 60;

describe("verifyPass with the backend's vectors", () => {
  it("accepts a genuine pass and returns its payload", async () => {
    expect(await verifyPass(token, keys, "trinity-2027", inside)).toEqual({ ok: true, payload });
  });

  it("rejects a tampered signature", async () => {
    expect(await verifyPass(vectors.tampered.token, keys, "trinity-2027", inside)).toEqual({
      ok: false,
      reason: vectors.tampered.reason,
    });
  });

  it.each([
    ["an unknown key", token, [], "trinity-2027", inside, "unknown_key"],
    ["another event", token, keys, "other", inside, "wrong_event"],
    ["too early", token, keys, "trinity-2027", payload.vf - 1, "not_yet_valid"],
    ["expired", token, keys, "trinity-2027", payload.vu + 1, "expired"],
    ["junk", "CDP1.zz.!!", keys, "trinity-2027", inside, "bad_signature"],
  ])("rejects %s", async (_name, t, k, slug, now, reason) => {
    expect(await verifyPass(t, k, slug, now)).toEqual({ ok: false, reason });
  });
});
