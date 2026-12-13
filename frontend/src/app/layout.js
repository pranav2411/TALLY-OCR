import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";
import UiDialogProvider from "@/components/UiDialogProvider";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata = {
  title: "Tally Live ERP — Live Tally, PO, SO, PI, Stock, Costing & OCR",
  description: "Standalone Tally Live ERP & OCR Invoice Suite",
  icons: {
    icon: "/logo.svg",
    shortcut: "/logo.svg",
  },
};

export default function RootLayout({ children }) {
  return (
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}>
      <body className="min-h-full flex flex-col bg-background text-foreground bg-swiss-grid">
        <UiDialogProvider>{children}</UiDialogProvider>
      </body>
    </html>
  );
}
