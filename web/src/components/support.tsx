"use client";
import { useLanguage } from "@/components/language";
import { useEffect, useRef, useState } from "react";
import {
  Headphones,
  MessageCircle,
  Mic,
  PhoneOff,
  Send,
  X,
} from "lucide-react";
import { api, errorText } from "@/lib/api";
import { readEvents } from "@/lib/sse";
import type { Room } from "livekit-client";
import { usePathname } from "next/navigation";
import { isStaffPath } from "@/lib/auth-scope";
import { SupportPhone } from "./support-phone";

type Message = { who: "agent" | "customer"; text: string };
type Card = { action_id: string; summary_bn: string; summary_en: string };
export function Support() {
  const pathname = usePathname();
  return isStaffPath(pathname) ? null : <SupportWidget />;
}
function SupportWidget() {
  const { t, language } = useLanguage();
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [active, setActive] = useState(false);
  const [busy, setBusy] = useState(false);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [card, setCard] = useState<Card | null>(null);
  const [call, setCall] = useState("idle");
  const [voiceLines, setVoiceLines] = useState<Record<string, string>>({});
  const room = useRef<Room | null>(null);
  const audio = useRef<HTMLDivElement>(null);
  const log = useRef<HTMLDivElement>(null);
  const controller = useRef<AbortController | null>(null);
  const running = useRef(false);
  useEffect(() => {
    log.current?.scrollTo({
      top: log.current.scrollHeight,
      behavior: "smooth",
    });
  }, [messages, card, voiceLines]);
  useEffect(
    () => () => {
      controller.current?.abort();
      void room.current?.disconnect();
    },
    [],
  );
  async function startChat() {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setError("");
    try {
      const data = await api<{ greeting_bn: string; greeting_en: string }>(
        "/chat/sessions",
        {
          method: "POST",
        },
      );
      setMessages([
        {
          who: "agent",
          text: language === "en" ? data.greeting_en : data.greeting_bn,
        },
      ]);
      setActive(true);
      setCard(null);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
      running.current = false;
    }
  }
  async function send(event: React.FormEvent) {
    event.preventDefault();
    if (!text.trim() || running.current) return;
    if (room.current) {
      try {
        await room.current.localParticipant.sendText(text, {
          topic: "lk.chat",
        });
        setVoiceLines((v) => ({
          ...v,
          [crypto.randomUUID()]: `${t("আপনি")}: ${text}`,
        }));
        setText("");
      } catch (e) {
        setError(errorText(e));
      }
      return;
    }
    running.current = true;
    setBusy(true);
    setError("");
    setCard(null);
    const input = text.trim();
    setText("");
    setMessages((m) => [
      ...m,
      { who: "customer", text: input },
      { who: "agent", text: "" },
    ]);
    controller.current = new AbortController();
    let reply = "";
    let completed = false;
    const update = (value: string) =>
      setMessages((m) => [...m.slice(0, -1), { who: "agent", text: value }]);
    try {
      const response = await fetch("/chat/messages", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: input }),
        credentials: "same-origin",
        signal: controller.current.signal,
      });
      if (!response.ok) {
        const data = await response.json();
        if (
          [401, 429].includes(response.status) &&
          data.code !== "RATE_LIMITED"
        )
          setActive(false);
        throw new Error(
          (language === "en" ? data.say_en : data.say_bn) ||
            t("চ্যাট চালু করা যাচ্ছে না।"),
        );
      }
      if (!response.body) throw new Error("কোনো উত্তর পাওয়া যায়নি।");
      for await (const { event, data } of readEvents(response.body)) {
        if (event === "token") {
          reply += String(data.text || "");
          update(reply);
        }
        if (event === "confirm")
          setCard({
            action_id: String(data.action_id),
            summary_bn: String(data.summary_bn),
            summary_en: String(data.summary_en || data.summary_bn),
          });
        if (event === "done") {
          completed = true;
          update(String(data.text || reply));
        }
        if (event === "error")
          setError(
            String(
              (language === "en" ? data.say_en : data.say_bn) ||
                t("চ্যাট চালু করা যাচ্ছে না।"),
            ),
          );
      }
      if (!completed)
        throw new Error(
          "উত্তর আসার সময় সংযোগ বিচ্ছিন্ন হয়েছে। আবার চেষ্টা করুন।",
        );
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
      running.current = false;
    }
  }
  async function decide(decision: "confirm" | "cancel") {
    if (!card || running.current) return;
    running.current = true;
    setBusy(true);
    setError("");
    try {
      const data = await api<{ reply_bn: string }>(
        `/chat/actions/${card.action_id}/${decision}`,
        { method: "POST" },
      );
      setMessages((m) => [
        ...m,
        {
          who: "customer",
          text:
            decision === "confirm"
              ? t("জি, নিশ্চিত করছি।")
              : t("না, পরিবর্তন করবেন না।"),
        },
        { who: "agent", text: t(data.reply_bn) },
      ]);
      setCard(null);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
      running.current = false;
    }
  }
  async function endChat() {
    setBusy(true);
    try {
      await api("/chat/end", { method: "POST" });
      setActive(false);
      setCard(null);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  async function startCall() {
    if (running.current) return;
    running.current = true;
    setCall("connecting");
    setError("");
    setVoiceLines({});
    try {
      const { Room, RoomEvent, Track } = await import("livekit-client");
      const token = await api<{ url: string; token: string }>(
        "/api/voice/token",
        { method: "POST" },
      );
      const connection = new Room({
        audioCaptureDefaults: {
          echoCancellation: true,
          noiseSuppression: true,
        },
      });
      room.current = connection;
      connection.on(RoomEvent.TrackSubscribed, (track) => {
        if (track.kind === Track.Kind.Audio)
          audio.current?.appendChild(track.attach());
      });
      connection.on(RoomEvent.TrackUnsubscribed, (track) =>
        track.detach().forEach((el) => el.remove()),
      );
      connection.on(RoomEvent.Disconnected, () => {
        room.current = null;
        setCall("idle");
        audio.current?.replaceChildren();
      });
      connection.registerTextStreamHandler(
        "lk.transcription",
        async (reader, info) => {
          const value = await reader.readAll();
          const id =
            reader.info.attributes?.["lk.segment_id"] || reader.info.id;
          setVoiceLines((v) => ({
            ...v,
            [id]: `${info.identity.startsWith("customer") ? t("আপনি") : t("কথাবট")}: ${value}`,
          }));
        },
      );
      await connection.connect(token.url, token.token);
      await connection.startAudio();
      await connection.localParticipant.setMicrophoneEnabled(true);
      setCall("connected");
    } catch (e) {
      await room.current?.disconnect();
      room.current = null;
      setCall("idle");
      setError(errorText(e));
    } finally {
      running.current = false;
    }
  }
  return (
    <>
      <div ref={audio} />
      {open && (
        <section className="support-panel" aria-label={t("কথাবট সহায়তা")}>
          <div className="support-header">
            <span className="support-avatar">
              <Headphones size={23} />
            </span>
            <div>
              <strong>{t("কথাবট")}</strong>
              <small>{t("দেশি বাজারের AI সহকারী")}</small>
            </div>
            <button
              className="icon-button"
              aria-label={t("সহায়তা ছোট করুন")}
              onClick={() => setOpen(false)}
            >
              <X size={20} />
            </button>
          </div>
          <div className="support-log" ref={log} role="log" aria-live="polite">
            {call !== "idle" ? (
              <>
                <div className="call-indicator">
                  <Mic size={30} />
                  <p>
                    {call === "connecting"
                      ? t("কল সংযুক্ত হচ্ছে…")
                      : t("বলুন, আমি শুনছি…")}
                  </p>
                  <small>{t("মাইক্রোফোন চালু · চাইলে নিচে টাইপ করুন")}</small>
                </div>
                {Object.entries(voiceLines).map(([id, line]) => (
                  <p className="bubble agent" key={id}>
                    {line}
                  </p>
                ))}
              </>
            ) : (
              <>
                {!messages.length && (
                  <div className="support-welcome">
                    <SupportPhone />
                    <MessageCircle size={35} />
                    <h3>{t("কীভাবে সাহায্য করতে পারি?")}</h3>
                    <p>
                      {" "}
                      {t(
                        "অর্ডারের খবর নিন, পরিবর্তন করুন বা দোকান সম্পর্কে জিজ্ঞেস করুন।",
                      )}{" "}
                    </p>
                    <small>{t("আমি AI সহকারী। বাংলায় কথা বলতে পারেন।")}</small>
                  </div>
                )}
                {messages.map((m, i) => (
                  <p key={i} className={`bubble ${m.who}`}>
                    {m.text || t("একটু দেখছি…")}
                  </p>
                ))}
                {card && (
                  <div className="confirm-card">
                    <strong>{t("পরিবর্তনটি মিলিয়ে নিন")}</strong>
                    <p>
                      {language === "en" ? card.summary_en : card.summary_bn}
                    </p>
                    <button
                      disabled={busy}
                      className="button"
                      onClick={() => decide("confirm")}
                    >
                      {" "}
                      {t("হ্যাঁ, নিশ্চিত করুন")}{" "}
                    </button>
                    <button
                      disabled={busy}
                      className="text-button"
                      onClick={() => decide("cancel")}
                    >
                      {" "}
                      {t("না, বাতিল করুন")}{" "}
                    </button>
                  </div>
                )}
              </>
            )}
            {error && (
              <div className="notice error" role="alert">
                {t(error)}
              </div>
            )}
          </div>
          {call !== "idle" ? (
            <button
              className="hangup"
              onClick={() => {
                void room.current?.disconnect();
              }}
              disabled={call === "connecting"}
            >
              <PhoneOff size={17} /> {t("কল শেষ করুন")}{" "}
            </button>
          ) : !active ? (
            <div className="support-options">
              <button className="button" onClick={startChat} disabled={busy}>
                <MessageCircle size={17} /> {t("চ্যাট শুরু করুন")}{" "}
              </button>
              <button className="secondary" onClick={startCall} disabled={busy}>
                <Mic size={17} /> {t("ভয়েস কলে কথা বলুন")}{" "}
              </button>
              <small>{t("কল ও চ্যাট আলাদা কথোপকথন।")}</small>
            </div>
          ) : (
            <button
              className="text-button end-chat"
              disabled={busy}
              onClick={endChat}
            >
              {" "}
              {t("এই কথোপকথন শেষ করুন")}{" "}
            </button>
          )}
          {((active && call === "idle") || call === "connected") && (
            <form className="chat-input" onSubmit={send}>
              <input
                aria-label={t("আপনার বার্তা")}
                value={text}
                onChange={(e) => setText(e.target.value)}
                maxLength={500}
                placeholder={t("বাংলায় লিখুন…")}
                disabled={busy}
              />
              <button
                aria-label={t("বার্তা পাঠান")}
                disabled={busy || !text.trim()}
              >
                <Send size={20} />
              </button>
            </form>
          )}
        </section>
      )}
      <button
        className="support-launcher"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
      >
        <Headphones size={21} />
        <span>{open ? t("সহায়তা") : t("কথা বলুন")}</span>
        <span className="online-dot" />
      </button>
    </>
  );
}
