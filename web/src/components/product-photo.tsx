"use client";
import { useLanguage } from "@/components/language";
import Image from "next/image";
import { ShoppingBag } from "lucide-react";
import { useState } from "react";

export function ProductPhoto({
  id,
  name,
  url,
}: {
  id: number;
  name: string;
  url?: string | null;
}) {
  const { t } = useLanguage();
  const [failed, setFailed] = useState(false);
  if (url && !failed)
    return (
      <Image
        unoptimized
        width={640}
        height={640}
        src={url}
        alt={name}
        loading="lazy"
        onError={() => setFailed(true)}
      />
    );
  if (id < 1 || id > 25) return <ShoppingBag size={42} />;
  const index = id - 1;
  return (
    <span
      role="img"
      aria-label={`${name} — ${t("AI-তৈরি demo ছবি")}`}
      className="catalog-photo"
      style={{
        backgroundPosition: `${(index % 5) * 25}% ${Math.floor(index / 5) * 25}%`,
      }}
    />
  );
}
