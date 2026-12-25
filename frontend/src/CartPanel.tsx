import type { Cart } from "./api";

interface Props {
  cart: Cart | null;
  busy: boolean;
  onQuantity: (dishId: string, quantity: number) => void;
}

export function CartPanel({ cart, busy, onQuantity }: Props) {
  const count = cart?.items.reduce((sum, item) => sum + item.quantity, 0) ?? 0;
  return (
    <section className={count ? "card" : "card empty"} aria-label="Cart">
      <div className="card-title">
        <h2>Your cart</h2>
        {cart && count > 0 && <strong className="price">₹{cart.total}</strong>}
      </div>
      {!cart || count === 0 ? (
        <p className="hint">Nothing here yet. Tell Genie what you want.</p>
      ) : (
        <>
          <p className="hint">{cart.restaurant_name}, about {cart.eta_minutes} minutes</p>
          <ul className="lines">
            {cart.items.map((item) => (
              <li key={item.dish_id}>
                <span>{item.name}<br /><span className="hint">₹{item.unit_price} each</span></span>
                <span className="stepper">
                  <button
                    aria-label={`One less ${item.name}`} disabled={busy}
                    onClick={() => onQuantity(item.dish_id, item.quantity - 1)}
                  >−</button>
                  <span aria-live="polite">{item.quantity}</span>
                  <button
                    aria-label={`One more ${item.name}`} disabled={busy || item.quantity >= 50}
                    onClick={() => onQuantity(item.dish_id, item.quantity + 1)}
                  >+</button>
                </span>
              </li>
            ))}
          </ul>
          {cart.warnings.map((warning) => <p key={warning} className="warning">{warning}</p>)}
        </>
      )}
    </section>
  );
}
