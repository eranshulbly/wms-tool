import api from './api';

// Order Fulfilment API (/api/order-fulfilment/*) — Order Tracking, Ebco only: the server
// always acts on the Ebco company. Admin and the Ebco ops manager.

export const getOrderFulfilment = () => api.get('order-fulfilment/report').then((res) => res.data);
