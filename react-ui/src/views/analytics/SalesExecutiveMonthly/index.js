import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Autocomplete,
  Box,
  Button,
  Checkbox,
  CircularProgress,
  ListItemText,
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
  Typography
} from '@material-ui/core';
import { IconDownload } from '@tabler/icons';
import {
  exportExecutiveMonthly,
  getDealerSalesStatus,
  getExecutiveMonthly,
  uploadGstInvoices
} from '../../../services/dealerSalesService';
import { UploadRow } from '../../dms-uploads/DmsFeedUpload';
import { FEED_DEF, RETURNS_FEED_DEF, feedStatuses } from '../dealerSalesFeeds';
import { DMS_REPORTS } from '../../../ui-component/DmsReportLink';
import DealerMoves from './DealerMoves';

// Every invoice, cancelled ones marked — Fulfilled comes from it (months without it: the
// Order vs Fulfilment report, which misses invoices with no order behind them).
const GST_FEED_DEF = {
  feed: 'gst_invoices',
  label: 'GST Secondary Sales Tax Report',
  report: DMS_REPORTS.gst_invoices,
  accept: '.csv,.xlsx',
  upload: uploadGstInvoices,
  replacedText: 'Invoices already here updated (a cancelled one marked so), new ones added; all others kept.'
};

// Analytics → Sales Executive Monthly (Ebco; in Target Tracker's place). Per sales
// executive, each dealer's month (or several months, or all, added together) before GST: Net Ordered (by order date,
// rejected left out, less the returns of those orders)
// and Net Fulfilled — invoiced in the month less approved returns dated in it. Dealers go
// to the executive who owns their beat in Executive Beats. Rules:
// api/modules/sales/dealer_sales/executive_monthly.py.

const nf = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });
const money = (v) => (v === null || v === undefined ? '' : `₹${nf.format(v)}`);
const dateLabel = (iso) =>
  iso ? new Date(`${iso}T00:00:00`).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' }) : '—';
const errMsg = (e, fallback) => e?.response?.data?.msg || fallback;

const AMOUNTS = [
  { key: 'ordered', label: 'Net Ordered' },
  { key: 'net', label: 'Net Fulfilled' }
];

const Amount = ({ value, bold }) => (
  <TableCell align="right" sx={{ whiteSpace: 'nowrap', fontWeight: bold ? 600 : 400, color: value < 0 ? 'error.main' : undefined }}>
    {money(value)}
  </TableCell>
);

const SalesExecutiveMonthly = () => {
  const [data, setData] = useState(null);
  const [month, setMonth] = useState(''); // what was loaded: '2026-12', '2026-11,2026-12' or 'all'
  const [pick, setPick] = useState([]); // the months ticked in the box
  const [se, setSe] = useState(''); // '' = every executive
  const [dealer, setDealer] = useState(null); // null = every dealer
  const [feeds, setFeeds] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [tab, setTab] = useState(0);
  const [search, setSearch] = useState('');
  const [exporting, setExporting] = useState(false);

  const load = useCallback((m) => {
    setLoading(true);
    setError('');
    Promise.all([getExecutiveMonthly(m), getDealerSalesStatus()])
      .then(([r, s]) => {
        setData(r);
        const got = r.report?.months || [];
        const all = (r.months || []).length > 1 && got.length === (r.months || []).length;
        setMonth(all ? 'all' : got.join(','));
        setPick(got);
        setFeeds(s.feeds || []);
      })
      .catch((e) => setError(errMsg(e, 'Could not load the report.')))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const doExport = () => {
    setExporting(true);
    setError('');
    exportExecutiveMonthly(month, (data?.report?.sheets || []).some((s) => s.name === se) ? se : '')
      .catch(() => setError('Could not download the Excel.'))
      .finally(() => setExporting(false));
  };

  const rep = data?.report;
  const allSheets = rep?.sheets || [];
  // The chosen executive (kept across months while they have a sheet), else all.
  const seOn = allSheets.some((s) => s.name === se) ? se : '';
  const seSheets = seOn ? allSheets.filter((s) => s.name === seOn) : allSheets;
  // The dealers to pick from (the executive's, when one is picked), and the chosen one
  // while it is in these months.
  const dealerNames = useMemo(
    () => [...new Set(seSheets.flatMap((s) => s.dealers.map((d) => d.dealer)))].sort((a, b) => a.localeCompare(b)),
    [seSheets]
  );
  const dealerOn = dealer && dealerNames.includes(dealer) ? dealer : null;
  // One dealer: each sheet it is on, cut to that dealer's row (its totals are the row's).
  const sheets = dealerOn
    ? seSheets
        .map((s) => ({ ...s, dealers: s.dealers.filter((d) => d.dealer === dealerOn) }))
        .filter((s) => s.dealers.length)
        .map((s) => ({ ...s, count: s.dealers.length, totals: { ordered: s.dealers[0].ordered, net: s.dealers[0].net } }))
    : seSheets;
  const sum = (key) => sheets.reduce((t, s) => t + (s.totals[key] || 0), 0);
  const totals = dealerOn ? { ordered: sum('ordered'), net: sum('net') } : seOn ? seSheets[0].totals : rep?.totals;
  const at = Math.min(tab, Math.max(sheets.length - 1, 0));
  const noGst = (rep?.fulfilled_from?.orders || []).map((m) => (data?.months || []).find((x) => x.month === m)?.label || m);
  const sheet = sheets[at];
  const dealers = useMemo(() => {
    const term = search.trim().toLowerCase();
    return (sheet?.dealers || []).filter((d) => !term || `${d.dealer} ${d.beat}`.toLowerCase().includes(term));
  }, [sheet, search]);

  return (
    <Box>
      <Typography variant="h3" gutterBottom>
        DSR Sale Summary
      </Typography>
      <Typography variant="body2" color="textSecondary" sx={{ mb: 2 }}>
        Each sales executive&apos;s dealers for a month — or several months, or all, added together — all before GST.
        Net Ordered: orders placed in the months (rejected lines, and unsupplied lines of Fulfilled orders, left out), the full order value, less the approved returns of
        those orders (matched by bill and product, whenever returned). Net Fulfilled: invoiced in them — the Active invoices of
        the GST Secondary Sales Tax Report — less approved sale returns dated in them. Dealers go to the executive who owns
        their beat in Executive Beats.
      </Typography>

      <Paper variant="outlined" sx={{ px: 2, mb: 2, borderRadius: 2 }}>
        <UploadRow def={FEED_DEF} statuses={feedStatuses(feeds, FEED_DEF)} onUploaded={() => load(month)} />
        <UploadRow def={RETURNS_FEED_DEF} statuses={feedStatuses(feeds, RETURNS_FEED_DEF)} onUploaded={() => load(month)} />
        <UploadRow def={GST_FEED_DEF} statuses={feedStatuses(feeds, GST_FEED_DEF)} onUploaded={() => load(month)} />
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
      {!loading && data && !rep && <Alert severity="info">No orders or returns uploaded yet — upload them above.</Alert>}

      {rep && !loading && (
        <>
          {noGst.length > 0 && (
            <Alert severity="warning" sx={{ mb: 2 }}>
              No GST Secondary Sales Tax Report for {noGst.join(', ')}: Fulfilled there is from the Order vs Fulfilment
              report, which misses invoices with no order behind them. Upload the GST report above.
            </Alert>
          )}
          <Box display="flex" alignItems="center" flexWrap="wrap" gap={1.5} sx={{ mb: 2 }}>
            <TextField
              select
              size="small"
              label="Months"
              value={pick}
              SelectProps={{
                multiple: true,
                renderValue: (v) => {
                  const avail = data.months || [];
                  if (v.length > 1 && v.length === avail.length) return 'All months';
                  if (v.length === 1) return (avail.find((m) => m.month === v[0]) || {}).label || v[0];
                  return `${v.length} months`;
                },
                onClose: () => {
                  const avail = (data.months || []).map((m) => m.month);
                  const chosen = avail.filter((m) => pick.includes(m));
                  if (!chosen.length) {
                    setPick(rep.months);
                    return;
                  }
                  const next = chosen.length > 1 && chosen.length === avail.length ? 'all' : chosen.join(',');
                  if (next !== month) {
                    setTab(0);
                    load(next);
                  }
                }
              }}
              onChange={(e) => {
                const v = e.target.value;
                const avail = (data.months || []).map((m) => m.month);
                if (v.includes('__all')) setPick(pick.length === avail.length ? [] : avail);
                else setPick(v);
              }}
              sx={{ minWidth: 200 }}
            >
              <MenuItem value="__all">
                <Checkbox size="small" checked={pick.length === (data.months || []).length} />
                <ListItemText primary="All months" />
              </MenuItem>
              {(data.months || []).map((m) => (
                <MenuItem key={m.month} value={m.month}>
                  <Checkbox size="small" checked={pick.includes(m.month)} />
                  <ListItemText primary={m.label} />
                </MenuItem>
              ))}
            </TextField>
            <TextField
              select
              size="small"
              label="Sales executive"
              value={seOn}
              onChange={(e) => {
                setTab(0);
                setSearch('');
                setSe(e.target.value);
              }}
              sx={{ minWidth: 200 }}
              SelectProps={{ displayEmpty: true }}
              InputLabelProps={{ shrink: true }}
            >
              <MenuItem value="">All</MenuItem>
              {allSheets.map((s) => (
                <MenuItem key={s.name} value={s.name}>
                  {s.name}
                </MenuItem>
              ))}
            </TextField>
            <Autocomplete
              size="small"
              sx={{ minWidth: 280 }}
              options={dealerNames}
              value={dealerOn}
              onChange={(_, v) => {
                setTab(0);
                setSearch('');
                setDealer(v);
              }}
              renderInput={(params) => (
                <TextField {...params} label="Dealer" placeholder="All dealers" InputLabelProps={{ shrink: true }} />
              )}
            />
            <Typography variant="body2" color="textSecondary">
              Orders up to {dateLabel(rep.orders_through)} · invoices up to {dateLabel(rep.fulfilled_through)} · returns up to{' '}
              {dateLabel(rep.returns_through)}
            </Typography>
            <Button
              variant="outlined"
              size="small"
              sx={{ ml: 'auto' }}
              onClick={doExport}
              disabled={exporting}
              startIcon={exporting ? <CircularProgress size={14} /> : <IconDownload size={14} />}
              title={seOn ? `${seOn}'s sheet only` : 'A sheet per executive (and Unassigned)'}
            >
              Download Excel
            </Button>
          </Box>

          <Paper variant="outlined" sx={{ borderRadius: 2, mb: 2 }}>
            <TableContainer>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell sx={{ fontWeight: 600 }}>
                      {rep.month_label} ({rep.period_label})
                    </TableCell>
                    {AMOUNTS.map((a) => (
                      <TableCell key={a.key} align="right" sx={{ fontWeight: 600 }}>
                        {a.label}
                      </TableCell>
                    ))}
                  </TableRow>
                </TableHead>
                <TableBody>
                  {sheets.map((s, i) => (
                    <TableRow key={s.name} hover selected={i === at} onClick={() => setTab(i)} sx={{ cursor: 'pointer' }}>
                      <TableCell sx={{ fontWeight: 600, color: s.unassigned ? 'warning.dark' : undefined }}>{s.name}</TableCell>
                      {AMOUNTS.map((a) => (
                        <Amount key={a.key} value={s.totals[a.key]} bold />
                      ))}
                    </TableRow>
                  ))}
                  {sheets.length > 1 && (
                    <TableRow>
                      <TableCell sx={{ fontWeight: 700 }}>Total</TableCell>
                      {AMOUNTS.map((a) => (
                        <Amount key={a.key} value={totals[a.key]} bold />
                      ))}
                    </TableRow>
                  )}
                </TableBody>
              </Table>
            </TableContainer>
          </Paper>

          <Paper variant="outlined" sx={{ borderRadius: 2 }}>
            <Tabs value={at} onChange={(_, v) => setTab(v)} variant="scrollable" scrollButtons="auto">
              {sheets.map((s) => (
                <Tab key={s.name} label={`${s.name} (${s.count})`} sx={{ textTransform: 'none' }} />
              ))}
            </Tabs>
            {sheet && (
              <Box sx={{ p: 2 }}>
                <Box display="flex" sx={{ mb: 1.5 }}>
                  {sheet.unassigned && (
                    <Typography variant="body2" color="textSecondary">
                      These dealers&apos; beats are in nobody&apos;s Executive Beats (Dealer Payments → Executive Beats).
                    </Typography>
                  )}
                  <TextField
                    size="small"
                    label="Search dealer"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    sx={{ ml: 'auto', minWidth: 260 }}
                  />
                </Box>
                <TableContainer sx={{ maxHeight: '64vh' }}>
                  <Table size="small" stickyHeader>
                    <TableHead>
                      <TableRow>
                        <TableCell sx={{ fontWeight: 600, bgcolor: '#fff' }}>Dealer</TableCell>
                        <TableCell sx={{ fontWeight: 600, bgcolor: '#fff' }}>Beat</TableCell>
                        {AMOUNTS.map((a) => (
                          <TableCell key={a.key} align="right" sx={{ fontWeight: 600, bgcolor: '#fff' }}>
                            {a.label}
                          </TableCell>
                        ))}
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {dealers.map((d) => (
                        <TableRow key={d.dealer} hover>
                          <TableCell>
                            {d.dealer}
                            {d.moved && (
                              <Typography component="span" variant="caption" color="primary" sx={{ ml: 1 }}>
                                moved
                              </Typography>
                            )}
                          </TableCell>
                          <TableCell>{d.beat || '—'}</TableCell>
                          {AMOUNTS.map((a) => (
                            <Amount key={a.key} value={d[a.key]} bold={a.key === 'net'} />
                          ))}
                        </TableRow>
                      ))}
                      {dealers.length === 0 && (
                        <TableRow>
                          <TableCell colSpan={2 + AMOUNTS.length}>
                            <Typography variant="body2" color="textSecondary">
                              {sheet.count ? 'No dealer matches the search.' : 'No orders, invoices or returns in these months.'}
                            </Typography>
                          </TableCell>
                        </TableRow>
                      )}
                    </TableBody>
                  </Table>
                </TableContainer>
              </Box>
            )}
          </Paper>
          <DealerMoves onChanged={() => load(month)} />
        </>
      )}
    </Box>
  );
};

export default SalesExecutiveMonthly;
