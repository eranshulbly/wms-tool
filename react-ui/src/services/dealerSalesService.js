import api from './api';

// Dealer sales API (/api/dealer-sales/*) — Analytics, Ebco only: the server always
// acts on the Ebco company. Admin only, except status and upload (also the Ebco ops manager,
// on Order Fulfilment).

const data = (p) => p.then((res) => res.data);

export const getDealerSalesStatus = () => data(api.get('dealer-sales/status'));

// Every file the analytics reports read, with its last upload (file name, when, by whom).
export const getAnalyticsSources = () => data(api.get('dealer-sales/sources'));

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

// The DMS GST Report (each invoice's products, Active invoices only) — what Margin costs.
export const uploadGstInvoiceLines = (feed, file) => {
  const fd = new FormData();
  fd.append('file', file);
  return data(api.post('dealer-sales/invoice-lines/upload', fd, { headers: { 'Content-Type': 'multipart/form-data' } }));
};

// The DMS Secondary Sale Return report, the same way (its own row, next to the orders').
export const uploadSaleReturns = (feed, file) => {
  const fd = new FormData();
  fd.append('file', file);
  return data(api.post('dealer-sales/returns/upload', fd, { headers: { 'Content-Type': 'multipart/form-data' } }));
};

// Dealer Slab Tracker: each dealer's pre-GST order value in the scheme months against the
// slabs, one sheet per salesperson (Executive Beats) and Unmapped, with the run report.
// asOf: a scheme month ('2026-11') to see where dealers stood at its end; none for the latest.
export const getSlabReport = (asOf) => data(api.get('dealer-sales/slab', { params: asOf ? { as_of: asOf } : {} }));

// The same as an .xlsx (a sheet per salesperson, and Unmapped), saved in the browser.
export const exportSlabReport = (asOf) =>
  api.get('dealer-sales/slab/export', { responseType: 'blob', params: asOf ? { as_of: asOf } : {} }).then((res) => {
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


// Sales Executive Monthly: per executive, each dealer's pre-GST Ordered and Net Fulfilled
// (Fulfilled − Returns) in a month ('2026-12'; none: the latest), and the months with data.
// `period`: { from, to } (YYYY-MM-DD, those days), or a month string; none: the latest month.
const periodParams = (period) =>
  !period ? {} : typeof period === 'string' ? { month: period } : { from: period.from, to: period.to };

export const getExecutiveMonthly = (period) => data(api.get('dealer-sales/executive-monthly', { params: periodParams(period) }));

// Master Dashboard: month by month from `from` to `to` ('2026-09'; none: the last 12 months
// with data) — totals, trend and every dealer's month by month — and the months with data.
export const getMasterDashboard = (from, to) =>
  data(api.get('dealer-sales/master-dashboard', { params: { ...(from ? { from } : {}), ...(to ? { to } : {}) } }));

// The same as an .xlsx (a sheet per executive, and Unassigned; `se`: that executive's
// sheet only), saved in the browser.
export const exportExecutiveMonthly = (period, se) =>
  api
    .get('dealer-sales/executive-monthly/export', {
      params: { ...periodParams(period), ...(se ? { se } : {}) },
      responseType: 'blob'
    })
    .then((res) => {
    const disposition = res.headers['content-disposition'] || '';
    const match = /filename[^;=\n]*=(?:"?)([^";\n]*)/.exec(disposition);
    const href = window.URL.createObjectURL(res.data);
    const a = document.createElement('a');
    a.href = href;
    a.download = match ? match[1].trim() : 'DSR_Sale_Summary.xlsx';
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
