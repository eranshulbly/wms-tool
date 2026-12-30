// The dealer-sales uploads (/api/dealer-sales), as the shared upload row
// (DmsFeedUpload.UploadRow) takes them — on Sales Executive Monthly, Order Fulfilment and
// the Dealer Slab Tracker.

import { uploadDealerSales, uploadSaleReturns, uploadGstInvoices, uploadGstInvoiceLines } from '../../services/dealerSalesService';
import { DMS_REPORTS } from '../../ui-component/DmsReportLink';

export const FEED_DEF = {
  feed: 'order_fulfilment',
  label: 'Order vs Fulfilment',
  report: DMS_REPORTS.order_fulfilment,
  accept: '.csv,.xlsx',
  upload: uploadDealerSales,
  replacedText: 'Orders already here updated, new ones added; all other orders kept.'
};

export const RETURNS_FEED_DEF = {
  feed: 'sale_returns',
  label: 'Secondary Sale Returns',
  report: DMS_REPORTS.sale_returns,
  accept: '.csv,.xlsx',
  upload: uploadSaleReturns,
  replacedText: 'Returns already here updated, new ones added; all other returns kept.'
};

// Every invoice, cancelled ones marked — Fulfilled comes from it (months without it: the
// Order vs Fulfilment report, which misses invoices with no order behind them).
export const GST_FEED_DEF = {
  feed: 'gst_invoices',
  label: 'GST Secondary Sales Tax Report',
  report: DMS_REPORTS.gst_invoices,
  accept: '.csv,.xlsx',
  upload: uploadGstInvoices,
  replacedText: 'Invoices already here updated (a cancelled one marked so), new ones added; all others kept.'
};

// Each invoice's products — Margin costs every bill from it on the days it covers.
export const GST_LINES_FEED_DEF = {
  feed: 'gst_invoice_lines',
  label: 'GST Report',
  report: DMS_REPORTS.gst_invoice_lines,
  accept: '.csv,.xlsx',
  upload: uploadGstInvoiceLines,
  replacedText: 'Bills already here updated, new ones added; all others kept.'
};

// The status rows of one feed, out of /api/dealer-sales/status.
export const feedStatuses = (feeds, def) => feeds.filter((f) => f.feed === def.feed);
