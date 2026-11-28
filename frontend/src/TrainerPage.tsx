import { Fragment, useEffect, useRef, useState, type ReactNode } from "react";
import { api, ApiError } from "./api";
import { IconApple, IconArrowRight, IconCalendar, IconChat, IconDumbbell, IconSparkle } from "./components";
import { confirmDialog, haptic } from "./telegram";
import type { ChatMessage } from "./types";

const SUGGESTIONS: { text: string; icon: ReactNode }[] = [
  { text: "Bugun kechqurun nima yesam bo'ladi?", icon: <IconChat /> },
  { text: "Uyda bajariladigan mashg'ulot rejasi tuzib ber", icon: <IconDumbbell /> },
  { text: "Qorin yog'ini qanday ketkazaman?", icon: <IconApple /> },
  { text: "Bugungi ovqatlanishimni baholab ber", icon: <IconCalendar /> },
];

/** **qalin** va "- " ro'yxatni xavfsiz (innerHTML'siz) ko'rsatadi */
function RichText({ text }: { text: string }) {
  const inline = (line: string): ReactNode[] =>
    line.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
      part.startsWith("**") && part.endsWith("**") ? <b key={i}>{part.slice(2, -2)}</b> : <Fragment key={i}>{part}</Fragment>,
    );
  const blocks: ReactNode[] = [];
  let list: string[] = [];
  const flush = () => {
    if (list.length) blocks.push(<ul key={`l${blocks.length}`}>{list.map((li, i) => <li key={i}>{inline(li)}</li>)}</ul>);
    list = [];
  };
  text.split("\n").forEach((raw) => {
    const line = raw.trimEnd();
    const m = line.match(/^\s*(?:[-*•]|\d+[.)])\s+(.*)$/);
    if (m) { list.push(m[1]); return; }
    flush();
    if (line.trim()) blocks.push(<p key={`p${blocks.length}`}>{inline(line)}</p>);
  });
  flush();
  return <>{blocks}</>;
}

export function TrainerPage() {
  const [messages, setMessages] = useState<ChatMessage[] | null>(null);
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    api.chatHistory().then(setMessages).catch(() => setMessages([]));
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, sending]);

  // Matn maydoni 1-5 qatorgacha o'zi kattalashadi
  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 120)}px`;
  }, [text]);

  async function send(question: string) {
    const q = question.trim();
    if (!q || sending) return;
    haptic.tap();
    setError("");
    setText("");
    const temp: ChatMessage = { id: -Date.now(), role: "user", content: q, created_at: new Date().toISOString() };
    setMessages((m) => [...(m ?? []), temp]);
    setSending(true);
    try {
      const res = await api.chatSend(q);
      setMessages((m) => [...(m ?? []).filter((x) => x.id !== temp.id), res.question, res.reply]);
      haptic.success();
    } catch (e) {
      haptic.error();
      setError(e instanceof ApiError ? e.message : "Javob olib bo'lmadi");
    } finally {
      setSending(false);
    }
  }

  async function clear() {
    if (!(await confirmDialog("Suhbat tarixi o'chirilsinmi?"))) return;
    await api.chatClear().catch(() => undefined);
    setMessages([]);
  }

  return (
    <div className="chat">
      <div className="header">
        <h1>Trener</h1>
        {messages && messages.length > 0 && (
          <button className="text-btn" onClick={clear}>Tozalash</button>
        )}
      </div>

      {messages === null ? (
        <div className="skeleton" style={{ height: 120 }} />
      ) : messages.length === 0 ? (
        <div className="chat-intro">
          <div className="coach-card">
            <img className="coach-photo" src="/hero-coach.jpg" alt="" aria-hidden decoding="async" />
            <div className="coach-text">
              <div className="coach-title"><IconSparkle /> AI trener</div>
              <p>Ovqatlanish, mashg'ulot va maqsadingiz bo'yicha shaxsiy maslahatlar beradi.</p>
            </div>
          </div>
          <div className="chat-suggest">
            {SUGGESTIONS.map((s) => (
              <button key={s.text} className="suggest" onClick={() => send(s.text)}>
                <span className="suggest-icon">{s.icon}</span>
                {s.text}
              </button>
            ))}
          </div>
        </div>
      ) : (
        <div className="chat-list">
          {messages.map((m) => (
            <div key={m.id} className={`bubble ${m.role}`}>
              {m.role === "assistant" ? <RichText text={m.content} /> : m.content}
            </div>
          ))}
          {sending && (
            <div className="bubble assistant typing"><span /><span /><span /></div>
          )}
        </div>
      )}
      {error && <div className="chat-error">{error}</div>}
      <div ref={bottomRef} />

      <form className="chat-input" onSubmit={(e) => { e.preventDefault(); send(text); }}>
        <textarea
          ref={inputRef}
          rows={1}
          value={text}
          maxLength={2000}
          placeholder="Savolingizni yozing..."
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && window.matchMedia("(pointer: fine)").matches) {
              e.preventDefault();
              send(text);
            }
          }}
        />
        <button type="submit" className="chat-send" disabled={!text.trim() || sending} aria-label="Yuborish">
          <IconArrowRight />
        </button>
      </form>
    </div>
  );
}
