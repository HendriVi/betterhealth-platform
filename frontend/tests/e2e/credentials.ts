import { readFileSync } from "node:fs";
import { resolve } from "node:path";
const local = resolve(process.cwd(), "../.local/dev-credentials.json");
export const devPassword =
  process.env.BETTERHEALTH_DEV_PASSWORD ||
  (JSON.parse(readFileSync(local, "utf8")) as { development_password: string })
    .development_password;
if (!devPassword || devPassword.length < 12)
  throw new Error("Generated synthetic credentials required for browser tests");
