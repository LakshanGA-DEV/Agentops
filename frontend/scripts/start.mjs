// Runs the production build. The standalone server does not carry the static files, so they are copied next to it.
import { cpSync, existsSync } from "node:fs";

const root = new URL("../", import.meta.url);
const standalone = new URL(".next/standalone/", root);
if (!existsSync(new URL("server.js", standalone))) {
  console.error("There is no build yet. Run: npm run build");
  process.exit(1);
}
cpSync(new URL(".next/static/", root), new URL(".next/static/", standalone), { recursive: true });
if (existsSync(new URL("public/", root))) cpSync(new URL("public/", root), new URL("public/", standalone), { recursive: true });
process.env.PORT ??= "3000";
process.env.HOSTNAME ??= "127.0.0.1";
await import(new URL("server.js", standalone).href);
