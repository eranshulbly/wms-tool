import React, { useCallback, useEffect, useState } from 'react';
import { Box, Paper, Typography } from '@material-ui/core';
import { Link as RouterLink } from 'react-router-dom';
import { getAnalyticsSources } from '../../services/dealerSalesService';
import poBuilderService from '../../services/poBuilderService';
import { FEEDS, BEAT_FEEDS } from '../dms-uploads/DmsFeedUpload';
import { DMS_REPORTS } from '../../ui-component/DmsReportLink';
import { FEED_DEF, RETURNS_FEED_DEF, GST_FEED_DEF, GST_LINES_FEED_DEF } from './dealerSalesFeeds';

// The files the analytics reports read, and TAT Check's (TAT_FILES). All are uploaded on
// Analytics → Upload Reports (UploadReports); each report page only lists its own, with the
// file name and when it was last uploaded (ReportFiles). Last uploads:
// GET /api/dealer-sales/sources.

// The SKU master as the shared upload row takes it: a new version, named after its file
// (the same upload as Admin → SKU Master Upload, which PO Builder prices from).
const SKU_MASTER_DEF = {
  feed: 'sku_master',
  label: 'SKU Master',
  report: DMS_REPORTS.sku_master,
  accept: '.csv,.xlsx,.xls',
  upload: (_feed, file) =>
    poBuilderService.uploadMaster(file, '', true).then((r) => ({ result: { counts: { SKU: r.master.row_count } } })),
  replacedText: 'Kept as a new SKU master version; Primary Order and TAT Check use it too.'
};

const byFeed = (list, feed) => list.find((f) => f.feed === feed);

// In the order they are shown. `use` notes what each is for (not shown on the page).
export const ANALYTICS_FILES = [
  { def: FEED_DEF, use: 'Orders: Net Ordered (and the products on each invoice, on days with no GST Report)' },
  { def: RETURNS_FEED_DEF, use: 'Approved sale returns' },
  { def: GST_FEED_DEF, use: 'Invoices: Net Fulfilled' },
  { def: GST_LINES_FEED_DEF, use: 'The products on each invoice, for Margin' },
  { def: byFeed(BEAT_FEEDS, 'outlets'), use: 'Beats, so each dealer’s executive' },
  { def: byFeed(FEEDS, 'grn'), use: 'Our purchase cost, for Margin' },
  { def: SKU_MASTER_DEF, use: 'GST rates and MRPs' }
];

// TAT Check's other files (the GRN is above): the same uploads as on TAT Check.
export const TAT_FILES = [
  { def: byFeed(FEEDS, 'inventory'), use: 'Stock, for TAT Check and SKU Location' },
  { def: byFeed(FEEDS, 'primary_orders'), use: 'DMS orders, for In PO' },
  { def: byFeed(FEEDS, 'dispatch_pending'), use: "Ebco's Pending and Dispatch sheets, for In PO" }
];

// Bizom's Cancelled Invoices report: not a feed (no last upload) — it cancels the Picking and
// Dispatch Ready invoices in it. Upload Reports shows it with its own row (CancelledInvoicesRow).
export const CANCELLED_INVOICES_FILE = {
  def: {
    feed: 'cancelled_invoices',
    label: 'Cancelled Invoices',
    report: { path: 'Bizom → Cancelled Invoices report', url: 'https://reports.bizom.in/reports/view/1999' }
  },
  cancels: true
};

// Upload Reports' sections, each file once: Order Tracking's (Order Fulfilment, and the
// Cancelled Invoices report of Upload IRN Invoices), then TAT Check's other files, then the
// analytics reports' other files.
const fileOf = (feed) => [...ANALYTICS_FILES, ...TAT_FILES].find((f) => f.def.feed === feed);
export const UPLOAD_SECTIONS = [
  { title: 'Order Tracking', files: [...['order_fulfilment', 'inventory'].map(fileOf), CANCELLED_INVOICES_FILE] },
  { title: 'TAT Check', files: ['grn', 'primary_orders', 'dispatch_pending', 'sku_master'].map(fileOf) },
  { title: 'Analytics', files: ['sale_returns', 'gst_invoices', 'gst_invoice_lines', 'outlets'].map(fileOf) }
];

// The files each report reads (keys of ANALYTICS_FILES' feeds).
export const REPORT_FILES = {
  masterDashboard: ['order_fulfilment', 'sale_returns', 'gst_invoices', 'gst_invoice_lines', 'outlets', 'grn', 'sku_master'],
  dsrSaleSummary: ['order_fulfilment', 'sale_returns', 'gst_invoices', 'outlets', 'sku_master'],
  slabTracker: ['order_fulfilment', 'sale_returns', 'outlets', 'sku_master']
};

export const fmtUploaded = (iso) => {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? iso
    : d.toLocaleString('en-IN', {
        timeZone: 'Asia/Kolkata',
        day: '2-digit',
        month: 'short',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit'
      });
};

export const useAnalyticsSources = () => {
  const [sources, setSources] = useState(null);
  const load = useCallback(() => {
    getAnalyticsSources()
      .then((r) => setSources(r.sources || []))
      .catch(() => setSources([]));
  }, []);
  useEffect(load, [load]);
  return [sources, load];
};

// A report page's files: each one's name and when it was last uploaded. Read only.
export const ReportFiles = ({ keys }) => {
  const [sources] = useAnalyticsSources();
  const label = (k) => ANALYTICS_FILES.find((f) => f.def.feed === k)?.def.label || k;
  return (
    <Paper variant="outlined" sx={{ px: 2, py: 1.5, mb: 2, borderRadius: 2 }}>
      <Box display="flex" justifyContent="space-between" alignItems="baseline" flexWrap="wrap" gap={1} sx={{ mb: 0.5 }}>
        <Typography variant="subtitle2">Files used</Typography>
        <Typography variant="caption" color="textSecondary">
          Upload them on{' '}
          <RouterLink to="/analytics/upload-reports" style={{ color: 'inherit' }}>
            Analytics → Upload Reports
          </RouterLink>
        </Typography>
      </Box>
      {keys.map((k) => {
        const s = (sources || []).find((x) => x.key === k);
        return (
          <Box
            key={k}
            display="flex"
            flexWrap="wrap"
            alignItems="baseline"
            gap={1.5}
            sx={{ py: 0.5, borderTop: '1px solid #eef0f3' }}
          >
            <Typography variant="body2" sx={{ fontWeight: 600, minWidth: 230 }}>
              {label(k)}
            </Typography>
            {sources === null ? (
              <Typography variant="body2" color="textSecondary">
                …
              </Typography>
            ) : s?.uploaded_on ? (
              <Typography variant="body2" sx={{ color: '#b91c1c', fontWeight: 600, whiteSpace: 'nowrap', ml: 'auto' }}>
                {fmtUploaded(s.uploaded_on)}
              </Typography>
            ) : (
              <Typography variant="body2" sx={{ color: '#b91c1c', fontWeight: 600 }}>
                Not uploaded yet
              </Typography>
            )}
          </Box>
        );
      })}
    </Paper>
  );
};
