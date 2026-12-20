import { z } from "zod";

// The CSP forbids eval, so Zod must never probe for its JIT. Every schema in the app imports `z`
// from here, so this runs before the first schema is built. It also lets Zod load only with the
// screens that use it, instead of at startup.
z.config({ jitless: true });

export { z };
