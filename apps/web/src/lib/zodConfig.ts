import { z } from "zod";

// The CSP forbids eval. This must load before any schema, so Zod never probes for its JIT.
z.config({ jitless: true });
