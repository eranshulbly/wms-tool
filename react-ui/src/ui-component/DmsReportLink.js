import React from 'react';
import PropTypes from 'prop-types';
import { Link } from '@material-ui/core';

// The DMS (Bizom) reports the uploads come from: the menu path to find each one, a
// direct link to it, and the date range to pick before exporting, where one matters.
// One list, so a moved report is fixed here rather than on every page that names it.
export const DMS_REPORTS = {
  inventory: {
    path: 'DMS → Analytics → Inventory Report',
    url: 'https://reports.bizom.in/reports/view/4549',
  },
  grn: {
    path: 'DMS → Analytics → GRN Approved Status Report Sku-wise',
    url: 'https://reports.bizom.in/reports/view/4073',
    range: 'Last 30 Days',
  },
  // Uploads are incremental (orders in the file updated, others kept), so 30 days is enough.
  order_fulfilment: {
    path: 'DMS → Analytics → Order vs Fulfilment Report',
    url: 'https://reports.bizom.in/reports/view/6344',
    range: 'Last 30 Days',
  },
  // Uploads merge (returns in the file updated, others kept), so 30 days is enough.
  sale_returns: {
    path: 'DMS → Analytics → Secondary Sale Return Report',
    url: 'https://reports.bizom.in/reports/view/21046',
    range: 'Last 30 Days',
  },
  // Uploads merge (invoices in the file updated, a cancelled one marked so, others kept),
  // so 30 days is enough.
  gst_invoices: {
    path: 'DMS → Analytics → GST Secondary Sales Tax Report',
    url: 'https://reports.bizom.in/reports/view/3909',
    range: 'Last 30 Days',
  },
  // Each invoice's products, for Margin. Uploads merge (bills in the file updated, others
  // kept); on the days a file covers, Margin costs bills from it only.
  gst_invoice_lines: {
    path: 'DMS → Analytics → GST Report',
    url: 'https://reports.bizom.in/reports/view/3944',
    range: 'Last 30 Days',
  },
  // Uploads merge (orders in the file updated, others kept), so 30 days is enough.
  primary_orders: {
    path: 'DMS → Analytics → Primary Standard Order Report with SKU Details',
    url: 'https://reports.bizom.in/reports/view/15152',
    range: 'Last 30 Days',
  },
  sku_master: {
    path: 'DMS → Analytics → Category Wise SKU Master',
    url: 'https://reports.bizom.in/reports/view/21905',
  },
};

// "DMS → Analytics → GRN … · https://reports.bizom.in/reports/view/4073 (Last 30 Days)" —
// the path as before, plus the full report address as a link (new tab) and the date
// range to choose.
const DmsReportLink = ({ report }) => (
  <>
    {report.path}
    {report.url && (
      <>
        {' · '}
        <Link href={report.url} target="_blank" rel="noopener noreferrer" underline="always"
          onClick={(e) => e.stopPropagation()} sx={{ wordBreak: 'break-all' }}>
          {report.url}
        </Link>
      </>
    )}
    {report.range ? ` (${report.range})` : ''}
  </>
);

DmsReportLink.propTypes = {
  report: PropTypes.shape({ path: PropTypes.string, url: PropTypes.string, range: PropTypes.string }).isRequired,
};

export default DmsReportLink;
