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

/** Supply Sheet Return: recent sheets with invoices that can come back (parties, invoices, cases). */
export const getReturnSheets = () => api.get('supply-sheet/return/sheets').then((res) => res.data);

/**
 * Record invoices of one sheet that were not delivered: items [{ supply_sheet_id, cases }].
 * Their orders go back to Dispatch Ready, so they are listed again for a later supply sheet.
 */
export const recordSheetReturn = (items) => api.post('supply-sheet/return', { items }).then((res) => res.data);

/** Supply Sheet History: every invoice put on a supply sheet on the IST days from..to (YYYY-MM-DD). */
export const getSheetHistory = (from, to, search) =>
  api.get('supply-sheet/history', { params: { from, to, search: search || undefined } }).then((res) => res.data);

/** The latest supply sheet returns recorded. */
export const getRecentSheetReturns = () => api.get('supply-sheet/return/recent').then((res) => res.data);

const fileFrom = (res, fallback) => {
  const disposition = res.headers['content-disposition'] || '';
  const match = /filename[^;=\n]*=(?:"?)([^";\n]*)/.exec(disposition);
  return match ? match[1].trim() : fallback;
};

// ── Supply Sheet: one route's waiting invoices onto a sheet ──────────────────

/** { routes: active routes with their waiting invoices, unrouted: dealers with waiting invoices on no route }. */
export const getRoutePending = () => api.get('supply-sheet/route-pending').then((res) => res.data);

/** One route's invoices waiting for a supply sheet. */
export const getRouteInvoices = (routeId) =>
  api.get('supply-sheet/route-invoices', { params: { route_id: routeId } }).then((res) => res.data);

/**
 * The route's supply sheet for the chosen invoices, as { blob, filename, sheetNumber };
 * cases: { potential_order_id: cases typed for that invoice }.
 * preview=true changes nothing; otherwise the sheet is numbered and the orders dispatched.
 */
export const makeRouteSheet = (routeId, potentialOrderIds, cases, preview) =>
  api
    .post(
      'supply-sheet/route-sheet',
      { route_id: routeId, potential_order_ids: potentialOrderIds, cases, preview: !!preview },
      { responseType: 'blob' }
    )
    .then((res) => ({
      blob: res.data,
      filename: fileFrom(res, 'supply_sheet.pdf'),
      sheetNumber: res.headers['x-sheet-number'] || null
    }));

// ── Routes: which dealers go on which route ──────────────────────────────────

/** { routes: [{route_id, name, is_active, dealer_count}], last_mapping, unrouted_count }. */
export const getRoutes = () => api.get('supply-sheet/routes').then((res) => res.data);

export const createRoute = (name) => api.post('supply-sheet/routes', { name }).then((res) => res.data);

/** changes: { name } to rename, { is_active } to (in)activate. */
export const updateRoute = (routeId, changes) =>
  api.patch(`supply-sheet/routes/${routeId}`, changes).then((res) => res.data);

/** { route, dealers: [{dealer_id, name, gstin, town}] }. */
export const getRouteDealers = (routeId) => api.get(`supply-sheet/routes/${routeId}/dealers`).then((res) => res.data);

/** Refused with 409 code 'on_other_route' (from_route) unless move=true. */
export const addRouteDealer = (routeId, dealerId, move) =>
  api.post(`supply-sheet/routes/${routeId}/dealers`, { dealer_id: dealerId, move: !!move }).then((res) => res.data);

export const removeRouteDealer = (routeId, dealerId) =>
  api.delete(`supply-sheet/routes/${routeId}/dealers/${dealerId}`).then((res) => res.data);

/** Dealers by name or GSTIN, each with the route it is on (route_name '' = none). */
export const searchRouteDealers = (q) =>
  api.get('supply-sheet/route-dealer-search', { params: { q } }).then((res) => res.data);

export const getUnroutedDealers = () => api.get('supply-sheet/unrouted-dealers').then((res) => res.data);

export const getRouteHistory = () => api.get('supply-sheet/route-history').then((res) => res.data);

/** The whole current mapping as Excel: { blob, filename }. */
export const downloadRouteMapping = () =>
  api
    .get('supply-sheet/route-mapping', { responseType: 'blob' })
    .then((res) => ({ blob: res.data, filename: fileFrom(res, 'route_mapping.xlsx') }));

/**
 * Upload a route mapping. confirm=false: checked only, nothing changes
 * ({ rows, removed, summary }). confirm=true: the whole mapping REPLACED by the file's.
 */
export const uploadRouteMapping = (file, confirm) => {
  const formData = new FormData();
  formData.append('file', file);
  if (confirm) formData.append('confirm', '1');
  return api
    .post('supply-sheet/route-mapping', formData, { headers: { 'Content-Type': 'multipart/form-data' } })
    .then((res) => res.data);
};

// ── Cities: every dealer in a city goes on its route (transporter), unless set on its own ──

/** { cities: [{ city, route_id, route_name, outlets, dealers, own_route_dealers }] }. */
export const getRouteCities = () => api.get('supply-sheet/route-cities').then((res) => res.data);

/** Give a city a route; routeId null: no route. */
export const setCityRoute = (city, routeId) =>
  api.put('supply-sheet/route-cities', { city, route_id: routeId || null }).then((res) => res.data);

/**
 * Upload a City | Transporter file. confirm=false: checked only, nothing changes
 * ({ rows, removed, summary }). confirm=true: the whole city mapping REPLACED by the file's.
 */
export const uploadCityMapping = (file, confirm) => {
  const formData = new FormData();
  formData.append('file', file);
  if (confirm) formData.append('confirm', '1');
  return api
    .post('supply-sheet/route-city-mapping', formData, { headers: { 'Content-Type': 'multipart/form-data' } })
    .then((res) => res.data);
};
