import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import { ToastProvider } from "@/components/ui";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "AgentOps", template: "%s | AgentOps" },
  description: "Evaluate, observe and compare AI agents with evidence you can repeat.",
};
export const viewport: Viewport = { themeColor: "#03030b", colorScheme: "dark" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" data-theme="neon" data-motion="system" data-density="comfortable">
      <body><ToastProvider>{children}</ToastProvider></body>
    </html>
  );
}
