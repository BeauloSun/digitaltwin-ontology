import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Manju · Semantic workspace",
  description: "Explore, model, and present the resources in a Manju semantic twin.",
  icons: {
    icon: "/favicon.svg",
    shortcut: "/favicon.svg",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
