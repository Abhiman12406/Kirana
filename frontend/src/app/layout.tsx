import type { Metadata } from "next";
import {
  Noto_Sans_Devanagari,
  Plus_Jakarta_Sans,
} from "next/font/google";
import {
  PageTransition,
  ScrollProgressBar,
} from "@/components/motion/PageTransition";
import "./globals.css";

const plusJakarta = Plus_Jakarta_Sans({
  variable: "--font-sans",
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
});

const notoDevanagari = Noto_Sans_Devanagari({
  variable: "--font-devanagari",
  subsets: ["devanagari"],
  weight: ["400", "500", "600", "700"],
});

export const metadata: Metadata = {
  title: "KiranaPay: Supplier Invoices & Approvals",
  description:
    "Supplier bill checking, bank verification, test-mode payouts, and Hindi/Marathi/English logs for local shops.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${plusJakarta.variable} ${notoDevanagari.variable} h-full antialiased`}
    >
      <body className="min-h-full bg-[var(--bg-canvas)] text-[var(--ink-primary)] font-sans flex flex-col">
        <ScrollProgressBar />
        <PageTransition>{children}</PageTransition>
      </body>
    </html>
  );
}
