import type { Metadata } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";
import type { ReactNode } from "react";
import { AuthNavbar } from "@/features/auth/auth-navbar";
import { AuthProvider } from "@/features/auth/auth-provider";
import "./globals.css";

const inter = Inter({
  subsets: ["latin"],
  display: "swap",
  variable: "--font-inter",
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ["latin"],
  display: "swap",
  variable: "--font-jetbrains-mono",
});

export const metadata: Metadata = {
  title: "DocIntel Auth",
  description: "Authentication portal for DocIntel.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={`${inter.variable} ${jetbrainsMono.variable} antialiased`}>
      <body className="docintel-canvas flex min-h-dvh flex-col font-sans text-ink">
        <AuthProvider>
          <AuthNavbar />
          <main className="mx-auto flex w-full max-w-5xl flex-1 items-center justify-center px-3 py-6 sm:px-6 sm:py-10">
            {children}
          </main>
        </AuthProvider>
      </body>
    </html>
  );
}
