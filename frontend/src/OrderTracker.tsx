import type { Order, OrderStatus } from "./api";

const STAGES: [OrderStatus, string][] = [
  ["PLACED", "Placed"], ["ACCEPTED", "Accepted"], ["PREPARING", "Being cooked"],
  ["OUT_FOR_DELIVERY", "On the way"], ["DELIVERED", "Delivered"],
];

export const STATUS_TEXT: Record<OrderStatus, string> = {
  PLACED: "Your order is placed.",
  ACCEPTED: "The restaurant accepted your order.",
  PREPARING: "Your food is being cooked. The order can no longer be cancelled.",
  OUT_FOR_DELIVERY: "Your food is on the way.",
  DELIVERED: "Delivered. Enjoy your meal!",
  CANCELLED: "Your order was cancelled.",
};

export function OrderTracker({ order }: { order: Order }) {
  const current = STAGES.findIndex(([status]) => status === order.status);
  return (
    <section className="card" aria-label="Latest order">
      <div className="card-title"><h2>Latest order</h2><strong className="price">₹{order.total}</strong></div>
      <p className="hint">{order.restaurant_name}, {order.order_id}</p>
      {order.status === "CANCELLED" ? (
        <p>{STATUS_TEXT.CANCELLED}</p>
      ) : (
        <ol className="stages">
          {STAGES.map(([status, name], i) => (
            <li
              key={status} className={i < current ? "past" : i === current ? "now" : ""}
              aria-current={i === current ? "step" : undefined}
            >{name}</li>
          ))}
        </ol>
      )}
    </section>
  );
}
