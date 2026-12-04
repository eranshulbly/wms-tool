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
