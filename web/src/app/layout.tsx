import type { Metadata } from "next";
import { Providers } from "@/components/providers";
import { Header } from "@/components/header";
import { Support } from "@/components/support";
import { Footer } from "@/components/footer";
import { LanguageProvider } from "@/components/language";
import { cookies } from "next/headers";
import { LANGUAGE_COOKIE, normalizeLanguage } from "@/lib/i18n";
import "./globals.css";
export async function generateMetadata(): Promise<Metadata> {
  const language = normalizeLanguage(
    (await cookies()).get(LANGUAGE_COOKIE)?.value,
  );
  return language === "en"
    ? {
        title: "Deshi Bazar | Your everyday shop",
        description:
          "Everyday favorites from Bangladesh, with English and Bangla AI support. KothaBot demo store.",
      }
    : {
        title: "দেশি বাজার | আপনার প্রতিদিনের দোকান",
        description:
          "বাংলার পছন্দের পণ্য, সঙ্গে বাংলায় AI সহায়তা। KothaBot demo store.",
      };
}
export default async function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  const language = normalizeLanguage(
    (await cookies()).get(LANGUAGE_COOKIE)?.value,
  );
  return (
    <html lang={language}>
      <body>
        <LanguageProvider initialLanguage={language}>
          <Providers>
            <Header />
            {children}
            <Footer />
            <Support />
          </Providers>
        </LanguageProvider>
      </body>
    </html>
  );
}
