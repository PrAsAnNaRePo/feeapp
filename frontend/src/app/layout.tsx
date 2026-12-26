import type { Metadata } from "next";
import localFont from "next/font/local";
import { Providers } from "./providers";
import "./globals.css";

const sentient = localFont({
  src: "./fonts/Sentient-Variable.woff2",
  variable: "--font-sentient",
  weight: "200 700",
  display: "swap",
});

export const metadata: Metadata = {
  title: { default: "FeeLink", template: "%s · FeeLink" },
  description: "Fee collection for tuition centers",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={sentient.variable}>
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
