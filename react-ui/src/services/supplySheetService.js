import api from './api';

/**
 * Dealers who have at least one Invoiced order for a warehouse/company.
 * Used to populate the dealer multi-select on the supply sheet page.
 */
export const getSupplySheetDealers = (warehouseId, companyId) =>
  api
    .get('supply-sheet/dealers', { params: { warehouse_id: warehouseId, company_id: companyId } })
    .then((res) => res.data);

/**
 * All transport routes — for the optional route selector.
 */
export const getSupplySheetRoutes = () =>
  api.get('supply-sheet/routes').then((res) => res.data);

/**
 * Dealers belonging to a specific route who also have Invoiced orders.
 */
export const getRouteDealers = (routeId, warehouseId, companyId) =>
  api
    .get(`supply-sheet/routes/${routeId}/dealers`, {
      params: { warehouse_id: warehouseId, company_id: companyId },
    })
    .then((res) => res.data);

/**
 * Generate the supply sheet PDF.
 * Returns a Blob that can be used to create an object URL for preview/download.
 *
 * @param {object} payload  { warehouse_id, company_id, dealer_ids: [] }
 * @returns {Promise<Blob>}
 */
export const generateSupplySheet = (payload) =>
  api
    .post('supply-sheet/generate', payload, { responseType: 'blob' })
    .then((res) => res.data);

/**
 * Upload IRN'd invoice PDFs. Each one closes its order's picking (the order moves to
 * Dispatch Ready). One result per file:
 * { file, ok, status: 'closed' | 'already', invoice } or { file, ok: false, msg }.
 */
export const uploadIrnInvoices = (files, expectedInvoice) => {
  const formData = new FormData();
  files.forEach((f) => formData.append('files', f));
  // Uploaded against one waiting invoice: the server refuses a PDF of any other invoice.
  if (expectedInvoice) formData.append('expected_invoice', expectedInvoice);
  return api
    .post('supply-sheet/irn-upload', formData, { headers: { 'Content-Type': 'multipart/form-data' } })
    .then((res) => res.data);
};

/**
 * Bizom's Cancelled Invoices report (CSV or Excel). Its invoices still in Picking are
 * cancelled; one result per invoice:
 * { invoice_number, order_number, dealer, status, outcome, msg },
 * outcome: 'cancelled' | 'already' | 'not_changed' | 'not_found'.
 */
export const uploadCancelledInvoices = (file) => {
  const formData = new FormData();
  formData.append('file', file);
  return api
    .post('supply-sheet/cancelled-invoices', formData, { headers: { 'Content-Type': 'multipart/form-data' } })
    .then((res) => res.data);
};

/** Per-invoice supply sheets, newest first; search matches invoice, order or dealer. */
export const getInvoiceSheets = (search) =>
  api.get('supply-sheet/invoice-sheets', { params: search ? { search } : {} }).then((res) => res.data);

/** One invoice's supply sheet PDF, with the filename the server gives it. */
export const downloadInvoiceSheet = (id) =>
  api.get(`supply-sheet/invoice-sheets/${id}/pdf`, { responseType: 'blob' }).then((res) => {
    const disposition = res.headers['content-disposition'] || '';
    const match = /filename[^;=\n]*=(?:"?)([^";\n]*)/.exec(disposition);
    return { blob: res.data, filename: match ? match[1].trim() : `supply_sheet_${id}.pdf` };
  });

/** Invoices whose picklist has been downloaded, waiting for their IRN'd copy. */
export const getAwaitingIrn = (search) =>
  api.get('supply-sheet/awaiting-irn', { params: search ? { search } : {} }).then((res) => res.data);

/** Dealers with Dispatch Ready invoices that are on no supply sheet yet. */
export const getPendingSheetDealers = () =>
  api.get('supply-sheet/pending-dealers').then((res) => res.data);

/** One dealer's invoices waiting for a supply sheet. */
export const getPendingSheetInvoices = (dealerKey) =>
  api.get('supply-sheet/pending-invoices', { params: { dealer_key: dealerKey } }).then((res) => res.data);

/**
 * The dealer's supply sheet for the chosen invoices, as { blob, filename, sheetNumber };
 * cases: { potential_order_id: cases typed for that invoice }.
 * preview=true changes nothing; otherwise the sheet is numbered and the orders dispatched.
 */
export const makeDealerSheet = (potentialOrderIds, cases, preview) =>
  api
    .post(
      'supply-sheet/dealer-sheet',
      { potential_order_ids: potentialOrderIds, cases, preview: !!preview },
      { responseType: 'blob' }
    )
    .then((res) => {
      const disposition = res.headers['content-disposition'] || '';
      const match = /filename[^;=\n]*=(?:"?)([^";\n]*)/.exec(disposition);
      return {
        blob: res.data,
        filename: match ? match[1].trim() : 'supply_sheet.pdf',
        sheetNumber: res.headers['x-sheet-number'] || null
      };
    });
