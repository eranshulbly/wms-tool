import api from './api';

// Order Fulfilment API (/api/order-fulfilment/*) — Order Tracking, Ebco only: the server
// always acts on the Ebco company. Admin and the Ebco ops manager.

export const getOrderFulfilment = () => api.get('order-fulfilment/report').then((res) => res.data);

// Put an order on hold (it takes no stock, so others can use it) or release it.
export const setOrderHold = (orderId, hold) =>
  api.post('order-fulfilment/hold', { order_id: orderId, hold }).then((res) => res.data);

// Mark an order to fulfil (it takes what the stock gives it now, ahead of every other
// order, until DMS shows it billed) or unmark it.
export const setOrderMark = (orderId, mark) =>
  api.post('order-fulfilment/mark', { order_id: orderId, mark }).then((res) => res.data);
