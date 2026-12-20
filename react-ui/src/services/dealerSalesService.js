import api from './api';

// Dealer Monthly Sales API (/api/dealer-sales/*) — Analytics, Ebco only: the server always
// acts on the Ebco company. Admin only, except status and upload (also the Ebco ops manager,
// on Order Fulfilment).

const data = (p) => p.then((res) => res.data);

export const getDealerSalesStatus = () => data(api.get('dealer-sales/status'));

export const getDealerSales = () => data(api.get('dealer-sales/report'));

// (feed, file), as the shared upload row (DmsFeedUpload.UploadRow) calls it; one feed only.
export const uploadDealerSales = (feed, file) => {
  const fd = new FormData();
  fd.append('file', file);
  return data(api.post('dealer-sales/upload', fd, { headers: { 'Content-Type': 'multipart/form-data' } }));
};

// The DMS GST Secondary Sales Tax Report (every invoice, Active or Cancelled) — Sales
// Executive Monthly's Fulfilled.
export const uploadGstInvoices = (feed, file) => {
  const fd = new FormData();
  fd.append('file', file);
  return data(api.post('dealer-sales/invoices/upload', fd, { headers: { 'Content-Type': 'multipart/form-data' } }));
};

// The DMS Secondary Sale Return report, the same way (its own row, next to the orders').
export const uploadSaleReturns = (feed, file) => {
  const fd = new FormData();
  fd.append('file', file);
  return data(api.post('dealer-sales/returns/upload', fd, { headers: { 'Content-Type': 'multipart/form-data' } }));
};

// Dealer Slab Tracker: each dealer's pre-GST order value in the scheme months against the
// slabs, one sheet per salesperson (Executive Beats) and Unmapped, with the run report.
export const getSlabReport = () => data(api.get('dealer-sales/slab'));

// The same as an .xlsx (a sheet per salesperson, and Unmapped), saved in the browser.
export const exportSlabReport = () =>
  api.get('dealer-sales/slab/export', { responseType: 'blob' }).then((res) => {
    const disposition = res.headers['content-disposition'] || '';
    const match = /filename[^;=\n]*=(?:"?)([^";\n]*)/.exec(disposition);
    const href = window.URL.createObjectURL(res.data);
    const a = document.createElement('a');
    a.href = href;
    a.download = match ? match[1].trim() : 'Dealer_Slab_Tracker.xlsx';
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.URL.revokeObjectURL(href);
  });

// Each product's orders by month, order state and dealer (Dealer Monthly Sales → By product).
export const getDealerSalesProducts = () => data(api.get('dealer-sales/products'));

// Sales Executive Monthly: per executive, each dealer's pre-GST Ordered and Net Fulfilled
// (Fulfilled − Returns) in a month ('2026-12'; none: the latest), and the months with data.
export const getExecutiveMonthly = (month) =>
  data(api.get('dealer-sales/executive-monthly', { params: month ? { month } : {} }));

// The same as an .xlsx (a sheet per executive, and Unassigned; `se`: that executive's
// sheet only), saved in the browser.
export const exportExecutiveMonthly = (month, se) =>
  api
    .get('dealer-sales/executive-monthly/export', {
      params: { ...(month ? { month } : {}), ...(se ? { se } : {}) },
      responseType: 'blob'
    })
    .then((res) => {
    const disposition = res.headers['content-disposition'] || '';
    const match = /filename[^;=\n]*=(?:"?)([^";\n]*)/.exec(disposition);
    const href = window.URL.createObjectURL(res.data);
    const a = document.createElement('a');
    a.href = href;
    a.download = match ? match[1].trim() : 'Sales_Executive.xlsx';
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.URL.revokeObjectURL(href);
  });

// Dealers given by hand to another executive than their beat's owner (Sales Executive
// Monthly and Dealer Payments read them), the executives, and the Outlet Master's dealers.
export const getDealerExecutives = () => data(api.get('dealer-sales/dealer-executives'));

// seName: an executive, or null to remove it (the beat's owner has the dealer again)
export const setDealerExecutive = (outletId, seName) =>
  data(api.put('dealer-sales/dealer-executives', { outlet_id: outletId, se_name: seName }));
