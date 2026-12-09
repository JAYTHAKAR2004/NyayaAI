import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "NyayaAI — Indian Legal Intelligence Platform",
  description:
    "An AI-powered Indian legal assistance platform to understand legal provisions, explore your options, and access constitutional knowledge.",
};

import { AuthProvider } from "@/context/AuthContext";

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full flex flex-col bg-[#F7F9FC] text-[#172B3A]">
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}
