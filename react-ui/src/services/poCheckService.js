import api from './api';

// PO Check (/api/po-check/*) — Ebco's SAP tax invoices, line by line. Admin only.

const data = (p) => p.then((res) => res.data);

// One or more invoice PDFs; a result per file ({ok, invoice_no, lines, replaced, ...} or {ok: false, error}).
export const uploadPoInvoices = (files) => {
  const fd = new FormData();
  Array.from(files).forEach((f) => fd.append('files', f));
  return data(api.post('po-check/upload', fd, { headers: { 'Content-Type': 'multipart/form-data' } }));
};

export const getPoCheckLines = () => data(api.get('po-check/lines'));

export const getPoCheckInvoices = () => data(api.get('po-check/invoices'));

export const exportPoCheck = () =>
  api.get('po-check/export', { responseType: 'blob' }).then((res) => {
    const disposition = res.headers['content-disposition'] || '';
    const match = /filename[^;=\n]*=(?:"?)([^";\n]*)/.exec(disposition);
    const href = window.URL.createObjectURL(res.data);
    const a = document.createElement('a');
    a.href = href;
    a.download = match ? match[1].trim() : 'Ebco_Invoiced_SKU_Discounts.xlsx';
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.URL.revokeObjectURL(href);
  });
