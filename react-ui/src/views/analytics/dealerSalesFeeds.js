// The dealer-sales uploads (/api/dealer-sales), as the shared upload row
// (DmsFeedUpload.UploadRow) takes them — on Sales Executive Monthly, Order Fulfilment and
// the Dealer Slab Tracker.

import { uploadDealerSales, uploadSaleReturns } from '../../services/dealerSalesService';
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

// The status rows of one feed, out of /api/dealer-sales/status.
export const feedStatuses = (feeds, def) => feeds.filter((f) => f.feed === def.feed);
