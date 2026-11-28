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

// Every dealer against a scheme's slabs (Scheme Tracker); the first scheme when no key.
export const getSchemeReport = (key) => data(api.get('dealer-sales/scheme', { params: key ? { key } : {} }));

// The Scheme Tracker as an .xlsx (every dealer, all statuses), saved in the browser.
export const exportSchemeReport = (key) =>
  api.get('dealer-sales/scheme/export', { params: key ? { key } : {}, responseType: 'blob' }).then((res) => {
    const disposition = res.headers['content-disposition'] || '';
    const match = /filename[^;=\n]*=(?:"?)([^";\n]*)/.exec(disposition);
    const href = window.URL.createObjectURL(res.data);
    const a = document.createElement('a');
    a.href = href;
    a.download = match ? match[1].trim() : 'Scheme_Tracker.xlsx';
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.URL.revokeObjectURL(href);
  });

// Each product's orders by month, order state and dealer (Dealer Monthly Sales → By product).
export const getDealerSalesProducts = () => data(api.get('dealer-sales/products'));
