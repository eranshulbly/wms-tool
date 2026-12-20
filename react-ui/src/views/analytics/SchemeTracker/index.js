import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  Grid,
  MenuItem,
  Paper,
  Tab,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Tabs,
  TextField,
  Typography,
} from '@material-ui/core';
import { IconDownload } from '@tabler/icons';
import { exportSlabReport, getDealerSalesStatus, getSlabReport } from '../../../services/dealerSalesService';
import { UploadRow } from '../../dms-uploads/DmsFeedUpload';
import { FEED_DEF, RETURNS_FEED_DEF, feedStatuses } from '../dealerSalesFeeds';

// Analytics → Dealer Slab Tracker (Ebco; in Scheme Tracker's place, same address). Each
// dealer's ORDER value before GST in Nov / Dec / Jan (by order date, rejected lines left
// out) against the slab scheme, one tab per salesperson — the beats they own in Executive
// Beats — and one for Unmapped. Rules: api/modules/sales/dealer_sales/slab.py.

const AS_OF = [
  { value: 'latest', label: 'Latest' },
  { value: '2026-11', label: 'End of November' },
  { value: '2026-12', label: 'End of December' },
  { value: '2027-01', label: 'End of January' },
];
const STATUS_COLOR = { Achieved: 'success', 'On track': 'info', Missed: 'error' };
const SLAB_KEYS = ['5L', '7.5L', '10L', '25L'];

const nf = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });
const money = (v) => (v === null || v === undefined || v === '' ? '' : `₹${nf.format(v)}`);
const dateLabel = (iso) =>
  iso ? new Date(`${iso}T00:00:00`).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' }) : '—';
const errMsg = (e, fallback) => e?.response?.data?.msg || fallback;

const Stat = ({ label, value }) => (
  <Grid item xs={6} md={3}>
    <Box sx={{ border: '1px solid #e3e8ef', borderRadius: 2, p: 1.5 }}>
      <Typography variant="caption" color="textSecondary">
        {label}
      </Typography>
      <Typography variant="h4">{value}</Typography>
    </Box>
  </Grid>
);

const MONTH_KEYS = ['2026-11', '2026-12', '2027-01'];
const MONTH_SHORT = { '2026-11': 'Nov', '2026-12': 'Dec', '2027-01': 'Jan' };
const MONTH_SHARE = { '2026-11': 30, '2026-12': 60, '2027-01': 100 };
const SO_FAR = { '2026-11': 'nov', '2026-12': 'to_dec', '2027-01': 'to_jan' };

const num = (h, key, sx) => ({ h, cell: (d) => money(d[key]), sx });
const shortCell = (h, get) => ({
  h,
  cell: (d) => (get(d) ? money(get(d)) : '✓'),
  sx: (d) => ({ color: get(d) ? undefined : 'success.main' }),
});
const slabCols = [
  {
    h: 'Slab',
    left: true,
    cell: (d) => d.slab_label,
    sx: (d) => ({ fontWeight: d.slab ? 600 : 400, color: d.slab ? undefined : 'text.secondary' }),
  },
  { h: 'Qualified In', left: true, cell: (d) => d.qualified_in || '—' },
];
const statusCol = {
  h: 'Scheme Status',
  left: true,
  cell: (d) => d.status && <Chip size="small" label={d.status} color={STATUS_COLOR[d.status.split(' (')[0]] || 'default'} />,
};

// The table's columns: as at a month's end, the months up to it, the orders so far and the
// shortfall to every slab at that month's share; else the whole scheme.
const tableColumns = (unmapped, asOf) => {
  const dim = () => ({ color: 'text.secondary' });
  const cols = [
    { h: 'Dealer', left: true, cell: (d) => d.dealer, sx: () => ({ fontWeight: 500 }) },
    { h: 'Beat', left: true, cell: (d) => d.beat || '—', sx: dim },
    ...(unmapped
      ? [
          { h: 'District', left: true, cell: (d) => d.district || '—', sx: dim },
          { h: 'Employee Name', left: true, cell: (d) => d.employee || '—', sx: dim },
        ]
      : []),
  ];
  const bold = () => ({ fontWeight: 600 });
  if (asOf) {
    const upto = MONTH_KEYS.slice(0, MONTH_KEYS.indexOf(asOf) + 1);
    return [
      ...cols,
      ...upto.map((m) => num(`${MONTH_SHORT[m]} Net Ordered`, MONTH_SHORT[m].toLowerCase(), upto.length === 1 ? bold : undefined)),
      ...(upto.length > 1 ? [num(`Net Ordered up to ${MONTH_SHORT[asOf]}`, SO_FAR[asOf], bold)] : []),
      ...SLAB_KEYS.map((k) => shortCell(`Shortfall to ${k} (${MONTH_SHARE[asOf]}%)`, (d) => d.short[asOf][k])),
      ...slabCols,
      statusCol,
    ];
  }
  const red = (key) => (d) => ({ color: d[key] ? 'error.main' : undefined });
  return [
    ...cols,
    num('Nov Net Ordered', 'nov', bold),
    ...SLAB_KEYS.map((k) => shortCell(`Nov Shortfall to ${k}`, (d) => d.nov_short[k])),
    ...slabCols,
    num('Dec Net Ordered', 'dec'),
    num('Nov + Dec Net Ordered', 'to_dec'),
    num('Target by Dec (60%)', 'dec_target'),
    num('Shortfall by Dec', 'dec_short', red('dec_short')),
    num('Jan Net Ordered', 'jan'),
    num('Nov to Jan Net Ordered', 'to_jan'),
    num('Target by Jan (100%)', 'jan_target'),
    num('Shortfall by Jan', 'jan_short', red('jan_short')),
    statusCol,
  ];
};

const SlabTracker = () => {
  const [rep, setRep] = useState(null);
  const [feeds, setFeeds] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [tab, setTab] = useState(0);
  const [search, setSearch] = useState('');
  const [exporting, setExporting] = useState(false);
  const [asOf, setAsOf] = useState('latest');

  const load = useCallback(() => {
    setLoading(true);
    setError('');
    Promise.all([getSlabReport(asOf === 'latest' ? '' : asOf), getDealerSalesStatus()])
      .then(([r, s]) => {
        setRep(r);
        setFeeds(s.feeds || []);
      })
      .catch((e) => setError(errMsg(e, 'Could not load the tracker.')))
      .finally(() => setLoading(false));
  }, [asOf]);

  useEffect(() => {
    load();
  }, [load]);

  const doExport = () => {
    setExporting(true);
    setError('');
    exportSlabReport(asOf === 'latest' ? '' : asOf)
      .catch(() => setError('Could not download the Excel.'))
      .finally(() => setExporting(false));
  };

  const sheets = rep?.sheets || [];
  const sheet = sheets[Math.min(tab, Math.max(sheets.length - 1, 0))];
  const months = rep?.months || [];
  const dealers = useMemo(() => {
    const term = search.trim().toLowerCase();
    return (sheet?.dealers || []).filter(
      (d) => !term || `${d.dealer} ${d.beat} ${d.district} ${d.employee}`.toLowerCase().includes(term)
    );
  }, [sheet, search]);

  const cols = tableColumns(sheet?.unmapped, rep?.as_of);

  return (
    <Box>
      <Typography variant="h3" gutterBottom>
        Dealer Slab Tracker
      </Typography>
      <Typography variant="body2" color="textSecondary" sx={{ mb: 2 }}>
        Each dealer&apos;s Net Ordered before GST, by order month, worked out as on DSR Sale Summary — orders less
        rejected lines and the unsupplied lines of Fulfilled orders, less the returns of those orders — against the slabs of ₹5L, ₹7.5L,
        ₹10L and ₹25L: 30% of a slab ordered by the end of November, 60% by the end of December and 100% by the end of
        January, on the orders so far — what a dealer orders over one month&apos;s share counts towards the next. A dealer
        qualifies at whichever of these it first reaches, and is tracked at the highest slab it is on course for; one that
        falls short at a checkpoint drops to the slab it did reach there, and may still qualify later. Dealers are under the same executive as on DSR Sale Summary: the owner of their
        latest beat in Executive Beats, unless moved to another executive there.
      </Typography>

      <Paper variant="outlined" sx={{ px: 2, mb: 2, borderRadius: 2 }}>
        <UploadRow def={FEED_DEF} statuses={feedStatuses(feeds, FEED_DEF)} onUploaded={load} />
        <UploadRow def={RETURNS_FEED_DEF} statuses={feedStatuses(feeds, RETURNS_FEED_DEF)} onUploaded={load} />
      </Paper>

      {error && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {error}
        </Alert>
      )}
      {loading && (
        <Box py={4} textAlign="center">
          <CircularProgress size={24} />
        </Box>
      )}

      {rep && !loading && (
        <>
          <Box display="flex" alignItems="center" flexWrap="wrap" gap={1} sx={{ mb: 2 }}>
            <TextField
              select
              size="small"
              label="As at"
              value={asOf}
              onChange={(e) => setAsOf(e.target.value)}
              sx={{ minWidth: 180, mr: 1 }}
            >
              {AS_OF.map((o) => (
                <MenuItem key={o.value} value={o.value}>
                  {o.label}
                </MenuItem>
              ))}
            </TextField>
            <Typography variant="body2" color="textSecondary">
              Orders up to {dateLabel(rep.latest_order_date)} ·{' '}
              {months.map((m) => `${m.label} ${Math.round(m.share * 100)}%${m.finished ? ' (over)' : ''}`).join(' · ')}
            </Typography>
            <Button
              variant="outlined"
              size="small"
              sx={{ ml: 'auto' }}
              onClick={doExport}
              disabled={exporting}
              startIcon={exporting ? <CircularProgress size={14} /> : <IconDownload size={14} />}
              title="A sheet per salesperson, and Unmapped"
            >
              Download Excel
            </Button>
          </Box>

          <Paper variant="outlined" sx={{ borderRadius: 2 }}>
            <Tabs value={Math.min(tab, Math.max(sheets.length - 1, 0))} onChange={(_, v) => setTab(v)} variant="scrollable" scrollButtons="auto">
              {sheets.map((s) => (
                <Tab key={s.name} label={`${s.name} (${s.count})`} />
              ))}
            </Tabs>
            {sheet && (
              <Box sx={{ p: 2 }}>
                <Grid container spacing={1.5} sx={{ mb: 2 }}>
                  {months.map((m) => (
                    <Stat key={m.month} label={`${m.label} Net Ordered (pre-GST)`} value={money(sheet.totals[m.month]) || '₹0'} />
                  ))}
                  <Stat label="Dealers" value={sheet.count} />
                </Grid>
                <Box display="flex" sx={{ mb: 1.5 }}>
                  <TextField
                    size="small"
                    label={sheet.unmapped ? 'Search dealer, district or employee' : 'Search dealer or beat'}
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    sx={{ ml: 'auto', minWidth: 260 }}
                  />
                </Box>
                <TableContainer sx={{ maxHeight: '64vh' }}>
                  <Table size="small" stickyHeader>
                    <TableHead>
                      <TableRow>
                        {cols.map((c) => (
                          <TableCell key={c.h} align={c.left ? 'left' : 'right'} sx={{ fontWeight: 600, bgcolor: '#fff', whiteSpace: 'nowrap' }}>
                            {c.h}
                          </TableCell>
                        ))}
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {dealers.map((d) => (
                        <TableRow key={d.dealer} hover>
                          {cols.map((c) => (
                            <TableCell key={c.h} align={c.left ? 'left' : 'right'} sx={c.sx ? c.sx(d) : undefined}>
                              {c.cell(d)}
                            </TableCell>
                          ))}
                        </TableRow>
                      ))}
                      {!dealers.length && (
                        <TableRow>
                          <TableCell colSpan={cols.length} sx={{ color: 'text.secondary' }}>
                            {sheet.count ? 'No dealer matches.' : 'No dealer with orders in Nov, Dec or Jan.'}
                          </TableCell>
                        </TableRow>
                      )}
                    </TableBody>
                  </Table>
                </TableContainer>
              </Box>
            )}
          </Paper>
        </>
      )}
    </Box>
  );
};

export default SlabTracker;
