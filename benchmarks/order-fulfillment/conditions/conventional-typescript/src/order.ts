export interface Order {
  id: string;
  status: string;
  held: boolean;
  remaining: number;
}

export function ship(order: Order, quantity: number) {
  if (order.held || quantity > order.remaining) return 409;
  return { ...order, remaining: order.remaining - quantity, status: order.remaining === quantity ? "Shipped" : "Packed" };
}
