"use client";
import {
  createContext,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import {
  LANGUAGE_COOKIE,
  formatDate,
  formatMoney,
  localizedName,
  translate,
  type Language,
} from "@/lib/i18n";

const LanguageContext = createContext<{
  language: Language;
  setLanguage: (value: Language) => void;
} | null>(null);
export function LanguageProvider({
  children,
  initialLanguage,
}: {
  children: ReactNode;
  initialLanguage: Language;
}) {
  const [language, updateLanguage] = useState<Language>(initialLanguage);
  useEffect(() => {
    document.documentElement.lang = language;
    document.title =
      language === "en"
        ? "Deshi Bazar | Your everyday shop"
        : "দেশি বাজার | আপনার প্রতিদিনের দোকান";
  }, [language]);
  function setLanguage(value: Language) {
    document.cookie = `${LANGUAGE_COOKIE}=${value}; Path=/; Max-Age=31536000; SameSite=Lax`;
    document.documentElement.lang = value;
    updateLanguage(value);
  }
  return (
    <LanguageContext.Provider value={{ language, setLanguage }}>
      {children}
    </LanguageContext.Provider>
  );
}
export function useLanguage() {
  const context = useContext(LanguageContext);
  if (!context) throw new Error("Missing language provider");
  return {
    ...context,
    t: (source: string) => translate(source, context.language),
    money: (value: number) => formatMoney(value, context.language),
    dateTime: (value: string) => formatDate(value, context.language),
    productName: (value: { name_bn: string; name_en: string }) =>
      localizedName(value, context.language),
    productDescription: (value: {
      description_bn: string | null;
      description_en: string | null;
    }) =>
      (context.language === "bn"
        ? value.description_bn
        : value.description_en) ||
      translate("আপনার প্রতিদিনের জন্য বাছাই করা পণ্য।", context.language),
  };
}
