import type { Metadata } from "next";
import { Inter } from "next/font/google";
import "./globals.css";

const inter = Inter({
  subsets: ["latin"],
  display: "swap",
  variable: "--font-inter",
});

export const metadata: Metadata = {
  title: "Hotspot Detective | Jaipur Urban Heat Analysis",
  description: "Autonomous Urban Heat Island Diagnostic Tool for Jaipur Municipal Corporation",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className={inter.variable}>
      <body className="antialiased h-screen flex flex-col bg-[#F7F6F3] text-[#16181D]">
        {children}
      </body>
    </html>
  );
}
