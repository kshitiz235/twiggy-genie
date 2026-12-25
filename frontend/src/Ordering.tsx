import { useEffect, useRef, useState } from "react";
import * as api from "./api";
import { CartPanel } from "./CartPanel";
import { Chat } from "./Chat";
import { OrderTracker, STATUS_TEXT } from "./OrderTracker";
import { ProfileDialog } from "./ProfileDialog";
import { addEvent, type Turn } from "./turns";

interface Props {
  profile: api.Profile;
  onProfile: (profile: api.Profile) => void;
  onLogOut: () => void;
}

export function Ordering({ profile, onProfile, onLogOut }: Props) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [cart, setCart] = useState<api.Cart | null>(null);
  const [order, setOrder] = useState<api.Order | null>(null);
  const [busy, setBusy] = useState(false);
  const [showProfile, setShowProfile] = useState(false);
  const [notice, setNotice] = useState("");
  const lastStatus = useRef<api.OrderStatus | null>(null);

  useEffect(() => {
    Promise.all([api.getHistory(), api.getCart(), api.getLatestOrder()])
      .then(([history, savedCart, latest]) => {
        setTurns(history.map(({ role, text }) => ({ role, text, steps: [] })));
        setCart(savedCart);
        lastStatus.current = latest?.status ?? null;
        setOrder(latest);
      })
      .catch((problem: Error) => setNotice(problem.message));
  }, []);

  // Follow the current order. New statuses go to the tracker and into the chat.
  const orderId = order?.order_id;
  useEffect(() => {
    if (!orderId) return;
    const stop = new AbortController();
    (async () => {
      for await (const event of api.followOrder(orderId, stop.signal)) {
        if (stop.signal.aborted || event.type !== "order") return;
        const { status } = event.order;
        setOrder(event.order);
        if (lastStatus.current && lastStatus.current !== status) {
          setTurns((all) => [...all, { role: "update", text: STATUS_TEXT[status], steps: [] }]);
        }
        lastStatus.current = status;
      }
    })().catch(() => {}); // the tracker keeps the last known status
    return () => stop.abort();
  }, [orderId]);

  async function say(text: string) {
    setBusy(true);
    const position = turns.length + 1; // where Genie's reply will be
    setTurns([...turns, { role: "user", text, steps: [] }, { role: "assistant", text: "", steps: [] }]);
    const apply = (event: api.GenieEvent) =>
      setTurns((all) => all.map((turn, i) => (i === position ? addEvent(turn, event) : turn)));
    try {
      for await (const event of api.talkToGenie(text)) {
        apply(event);
        if (event.type === "cart") setCart(event.cart);
        if (event.type === "order") {
          lastStatus.current = event.order.status;
          setOrder(event.order);
        }
      }
    } catch (problem) {
      if ((problem as api.ApiError).status === 401) return onLogOut();
      apply({ type: "error", message: (problem as Error).message });
    } finally {
      setBusy(false);
    }
  }

  async function changeQuantity(dishId: string, quantity: number) {
    setNotice("");
    try {
      setCart(await api.setQuantity(dishId, quantity));
    } catch (problem) {
      setNotice((problem as Error).message);
    }
  }

  async function startAgain() {
    await api.newChat();
    setTurns([]);
  }

  return (
    <div className="ordering">
      <header className="top-bar">
        <span className="brand"><img src="/leaf.svg" alt="" width={28} height={28} />Twiggy</span>
        <nav>
          <button className="link" onClick={startAgain} disabled={busy || turns.length === 0}>New chat</button>
          <button className="link" onClick={() => setShowProfile(true)}>Profile</button>
          <button className="link" onClick={onLogOut}>Log out</button>
        </nav>
      </header>
      <Chat turns={turns} busy={busy} onSay={say} />
      <aside className="side">
        {notice && <p className="error" role="alert">{notice}</p>}
        <CartPanel cart={cart} busy={busy} onQuantity={changeQuantity} />
        {order && <OrderTracker order={order} />}
      </aside>
      {showProfile && (
        <ProfileDialog
          profile={profile}
          onClose={() => setShowProfile(false)}
          onSaved={async (saved) => {
            onProfile(saved);
            setShowProfile(false);
            setCart(await api.getCart()); // its warnings may have changed
          }}
        />
      )}
    </div>
  );
}
