import React, { useCallback, useEffect, useState } from 'react';
import { Box, Paper, Typography } from '@material-ui/core';
import { Link as RouterLink } from 'react-router-dom';
import { getAnalyticsSources } from '../../services/dealerSalesService';
import poBuilderService from '../../services/poBuilderService';
import { FEEDS, BEAT_FEEDS } from '../dms-uploads/DmsFeedUpload';
import { DMS_REPORTS } from '../../ui-component/DmsReportLink';
import { FEED_DEF, RETURNS_FEED_DEF, GST_FEED_DEF } from './dealerSalesFeeds';

// The files the analytics reports read. All are uploaded on Analytics → Upload Reports
// (UploadReports); each report page only lists its own, with the file name and when it
// was last uploaded (ReportFiles). Last uploads: GET /api/dealer-sales/sources.

// The SKU master as the shared upload row takes it: a new version, named after its file
// (the same upload as Admin → SKU Master Upload, which PO Builder prices from).
const SKU_MASTER_DEF = {
  feed: 'sku_master',
  label: 'SKU Master',
  report: DMS_REPORTS.sku_master,
  accept: '.csv,.xlsx,.xls',
  upload: (_feed, file) =>
    poBuilderService.uploadMaster(file, '', true).then((r) => ({ result: { counts: { SKU: r.master.row_count } } })),
  replacedText: 'Kept as a new SKU master version; PO Builder and TAT Check use it too.'
};

const byFeed = (list, feed) => list.find((f) => f.feed === feed);

// In the order they are shown, with what each is for.
export const ANALYTICS_FILES = [
  { def: FEED_DEF, use: 'Orders: Net Ordered, the products on each invoice' },
  { def: RETURNS_FEED_DEF, use: 'Approved sale returns' },
  { def: GST_FEED_DEF, use: 'Invoices: Net Fulfilled' },
  { def: byFeed(BEAT_FEEDS, 'outlets'), use: 'Beats, so each dealer’s executive' },
  { def: byFeed(FEEDS, 'grn'), use: 'Our purchase cost, for Margin' },
  { def: SKU_MASTER_DEF, use: 'GST rates and MRPs' }
];

// The files each report reads (keys of ANALYTICS_FILES' feeds).
export const REPORT_FILES = {
  masterDashboard: ['order_fulfilment', 'sale_returns', 'gst_invoices', 'outlets', 'grn', 'sku_master'],
  dsrSaleSummary: ['order_fulfilment', 'sale_returns', 'gst_invoices', 'outlets', 'grn', 'sku_master'],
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

// A report page's files: name, file name and when it was last uploaded. Read only.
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
              <>
                <Typography variant="body2" sx={{ fontFamily: 'monospace', fontSize: '0.8rem', flex: '1 1 260px', minWidth: 0, wordBreak: 'break-all' }}>
                  {s.filename || '—'}
                </Typography>
                <Typography variant="body2" sx={{ color: '#b91c1c', fontWeight: 600, whiteSpace: 'nowrap' }}>
                  {fmtUploaded(s.uploaded_on)}
                </Typography>
              </>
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
