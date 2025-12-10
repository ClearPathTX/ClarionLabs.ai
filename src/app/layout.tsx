import type { Metadata } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";
import "./globals.css";
import { Navigation } from "@/components/Navigation";
import { Footer } from "@/components/Footer";

const inter = Inter({
  variable: "--font-inter",
  subsets: ["latin"],
});

const jetbrainsMono = JetBrains_Mono({
  variable: "--font-jetbrains",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "ClarionLabs.AI | AI-Powered Marketing Analytics for Behavioral Health",
  description:
    "Transform your Google Ads data into actionable insights with AI-powered analytics designed specifically for behavioral health facilities.",
  keywords: [
    "marketing analytics",
    "behavioral health",
    "rehab marketing",
    "Google Ads optimization",
    "AI analytics",
    "treatment center marketing",
    "ClarionLabs",
  ],
  openGraph: {
    title: "ClarionLabs.AI | AI-Powered Marketing Analytics",
    description:
      "Transform your Google Ads data into actionable insights with AI-powered analytics.",
    type: "website",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body
        className={`${inter.variable} ${jetbrainsMono.variable} antialiased bg-background text-foreground`}
      >
        <Navigation />
        <main className="min-h-screen pt-16">{children}</main>
        <Footer />
      </body>
    </html>
  );
}
