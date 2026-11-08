"use client";
import { useLanguage } from "./language";

export function LanguageSwitch() {
  const { language, setLanguage } = useLanguage();
  return (
    <div className="language-switch" role="group" aria-label="Website language">
      <button
        type="button"
        lang="en"
        aria-pressed={language === "en"}
        onClick={() => setLanguage("en")}
      >
        English
      </button>
      <button
        type="button"
        lang="bn"
        aria-pressed={language === "bn"}
        onClick={() => setLanguage("bn")}
      >
        বাংলা
      </button>
    </div>
  );
}
