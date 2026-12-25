import { type FormEvent, useEffect, useRef, useState } from "react";
import type { Preview } from "./api";
import type { Step, Turn } from "./turns";

const EXAMPLES = [
  "Something spicy under ₹300 in 30 minutes",
  "A light Jain lunch",
  "Order 10 masala dosas for the office",
  "Kuch meetha chahiye, ₹150 ke andar",
];

const STEP_NAMES: Record<string, string> = {
  search_restaurants: "Searched restaurants",
  get_menu: "Read a menu",
  add_to_cart: "Changed the cart",
  view_cart: "Checked the cart",
  preview_order: "Prepared a preview",
  place_order: "Asked to place the order",
  track_order: "Checked the order",
  cancel_order: "Cancelled the order",
};

interface Props {
  turns: Turn[];
  busy: boolean;
  onSay: (text: string) => void;
}

export function Chat({ turns, busy, onSay }: Props) {
  const [draft, setDraft] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);

  // The braces matter: scrollIntoView returns a value in newer browsers, and React would try to
  // run whatever an effect returns.
  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [turns]);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (busy || !draft.trim()) return;
    onSay(draft.trim());
    setDraft("");
  }

  const lastReply = turns.findLastIndex((turn) => turn.role !== "update");

  return (
    <main className="chat">
      <div className="messages" role="log" aria-label="Chat with Genie">
        {turns.length === 0 && (
          <div className="empty-chat">
            <h1>What are you in the mood for?</h1>
            <div className="examples">
              {EXAMPLES.map((text) => (
                <button key={text} className="example" disabled={busy} onClick={() => onSay(text)}>{text}</button>
              ))}
            </div>
          </div>
        )}
        {turns.map((turn, i) => (
          <Message
            key={i} turn={turn}
            writing={busy && i === lastReply}
            canAnswer={!busy && i === lastReply}
            onSay={onSay}
            onChange={() => input.current?.focus()}
          />
        ))}
        <div ref={end} />
      </div>
      <form className="composer" onSubmit={submit}>
        <input
          ref={input} value={draft} maxLength={500} aria-label="Message Genie" placeholder="Message Genie"
          autoComplete="off" onChange={(e) => setDraft(e.target.value)}
        />
        <button className="button" disabled={busy || !draft.trim()}>Send</button>
      </form>
    </main>
  );
}

interface MessageProps {
  turn: Turn;
  writing: boolean;
  canAnswer: boolean;
  onSay: (text: string) => void;
  onChange: () => void;
}

function Message({ turn, writing, canAnswer, onSay, onChange }: MessageProps) {
  if (turn.role === "update") return <p className="update">{turn.text}</p>;
  return (
    <article className={`message ${turn.role}`}>
      {(turn.understood || turn.steps.length > 0) && <Trace turn={turn} />}
      {turn.text && <p className="bubble">{withBold(turn.text.trim())}</p>}
      {writing && !turn.text && <p className="thinking" role="status">Genie is working on it…</p>}
      {turn.preview && !writing && (
        <PreviewCard preview={turn.preview} canAnswer={canAnswer} onYes={() => onSay("Yes")} onChange={onChange} />
      )}
      {turn.error && <p className="error" role="alert">{turn.error}</p>}
    </article>
  );
}

/** Models like to write **bold**. Everything else stays plain text, so nothing can inject HTML. */
function withBold(text: string) {
  return text.split("**").map((part, i) => (i % 2 ? <strong key={i}>{part}</strong> : part));
}

function Trace({ turn }: { turn: Turn }) {
  return (
    <details className="trace">
      <summary>
        {turn.steps.length === 0
          ? "How Genie read this"
          : `${turn.steps.length} ${turn.steps.length === 1 ? "step" : "steps"}: ${describe(turn.steps.at(-1)!)}`}
      </summary>
      <ol>
        {turn.understood && (
          <li>
            Understood: {turn.understood}
            {turn.missing?.length ? `. Missing: ${turn.missing.join(", ").replaceAll("_", " ")}` : ""}
          </li>
        )}
        {turn.steps.map((step, i) => (
          <li key={i} className={step.ok === false ? "failed" : ""}>
            {describe(step)}
            <code>{step.name}({Object.entries(step.arguments).map(([k, v]) => `${k}: ${JSON.stringify(v)}`).join(", ")})</code>
          </li>
        ))}
      </ol>
    </details>
  );
}

function describe(step: Step) {
  const name = STEP_NAMES[step.name] ?? step.name;
  if (step.ok === undefined) return `${name}…`;
  return step.ok ? `${name}. ${step.summary}` : `Not allowed or not found. ${step.summary}`;
}

interface PreviewProps {
  preview: Preview;
  canAnswer: boolean;
  onYes: () => void;
  onChange: () => void;
}

function PreviewCard({ preview, canAnswer, onYes, onChange }: PreviewProps) {
  const { cart } = preview;
  return (
    <section className="preview" aria-label="Order preview">
      <h2>{cart.restaurant_name}</h2>
      <ul className="lines">
        {cart.items.map((item) => (
          <li key={item.dish_id}><span>{item.quantity} × {item.name}</span><span>₹{item.line_total}</span></li>
        ))}
        <li className="total"><span>Total</span><span>₹{cart.total}</span></li>
      </ul>
      <p className="hint">About {cart.eta_minutes} minutes, to {preview.delivery_address}</p>
      {cart.warnings.map((warning) => <p key={warning} className="warning">{warning}</p>)}
      {canAnswer && (
        <div className="actions">
          <button className="button" onClick={onYes}>Yes, order it</button>
          <button className="button secondary" onClick={onChange}>Change something</button>
        </div>
      )}
    </section>
  );
}
