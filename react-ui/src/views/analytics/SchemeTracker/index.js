import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Accordion,
  AccordionDetails,
  AccordionSummary,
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
import { IconChevronDown, IconDownload } from '@tabler/icons';
import { exportSlabReport, getDealerSalesStatus, getSlabReport } from '../../../services/dealerSalesService';
import { UploadRow } from '../../dms-uploads/DmsFeedUpload';
import { FEED_DEF, RETURNS_FEED_DEF, feedStatuses } from '../dealerSalesFeeds';

// Analytics → Dealer Slab Tracker (Ebco; in Scheme Tracker's place, same address). Each
// dealer's ORDER value before GST in Nov / Dec / Jan (by order date, rejected lines left
// out) against the slab scheme, one tab per salesperson — the beats they own in Executive
// Beats — and one for Unmapped. Rules: api/modules/sales/dealer_sales/slab.py.

const AS_OF = [
  { value: '', label: 'Latest' },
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

const ReportPanel = ({ rep, months }) => {
  const r = rep.report;
  const cell = (v) => <TableCell align="right">{money(v)}</TableCell>;
  return (
    <Accordion variant="outlined" sx={{ mb: 2, borderRadius: 2, '&:before': { display: 'none' } }}>
      <AccordionSummary expandIcon={<IconChevronDown size={18} />}>
        <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>
          Totals and checks
        </Typography>
        <Box sx={{ ml: 2 }}>
          {r.checks.every((c) => c.ok) ? (
            <Chip size="small" color="success" label="Totals add up" />
          ) : (
            <Chip size="small" color="error" label="Totals do not add up" />
          )}
        </Box>
      </AccordionSummary>
      <AccordionDetails>
        <Typography variant="subtitle2" gutterBottom>
          Per sheet (pre-GST)
        </Typography>
        <Table size="small" sx={{ mb: 2 }}>
          <TableHead>
            <TableRow>
              <TableCell>Sheet</TableCell>
              <TableCell align="right">Dealers</TableCell>
              {months.map((m) => (
                <TableCell key={m.month} align="right">
                  {m.label}
                </TableCell>
              ))}
            </TableRow>
          </TableHead>
          <TableBody>
            {rep.sheets.map((s) => (
              <TableRow key={s.name}>
                <TableCell>{s.name}</TableCell>
                <TableCell align="right">{s.count}</TableCell>
                {months.map((m) => (
                  <React.Fragment key={m.month}>{cell(s.totals[m.month])}</React.Fragment>
                ))}
              </TableRow>
            ))}
            <TableRow>
              <TableCell sx={{ fontWeight: 700 }}>Total, pre-GST</TableCell>
              <TableCell />
              {months.map((m) => (
                <TableCell key={m.month} align="right" sx={{ fontWeight: 700 }}>
                  {money(r.totals_pre_gst[m.month])}
                </TableCell>
              ))}
            </TableRow>
            {r.totals_with_gst && (
              <TableRow>
                <TableCell>Total, including GST</TableCell>
                <TableCell />
                {months.map((m) => (
                  <React.Fragment key={m.month}>{cell(r.totals_with_gst[m.month])}</React.Fragment>
                ))}
              </TableRow>
            )}
            {r.excluded.map((x) => (
              <TableRow key={x.dealer}>
                <TableCell sx={{ color: 'text.secondary' }}>Excluded: {x.dealer} (in no total)</TableCell>
                <TableCell />
                {months.map((m) => (
                  <TableCell key={m.month} align="right" sx={{ color: 'text.secondary' }}>
                    {money(x[m.month])}
                  </TableCell>
                ))}
              </TableRow>
            ))}
          </TableBody>
        </Table>

        <Grid container spacing={2}>
          <Grid item xs={12} md={6}>
            <Typography variant="subtitle2" gutterBottom>
              Dealers per qualified slab
            </Typography>
            <Box display="flex" gap={1} flexWrap="wrap" sx={{ mb: 2 }}>
              {Object.entries(r.slab_counts).map(([k, n]) => (
                <Chip key={k} size="small" variant="outlined" label={`${k}: ${n}`} />
              ))}
            </Box>
            <Typography variant="subtitle2" gutterBottom>
              Checks
            </Typography>
            {r.checks.map((c) => (
              <Typography key={c.month} variant="body2" color={c.ok ? 'textPrimary' : 'error'}>
                {months.find((m) => m.month === c.month)?.label}: sheets {money(c.sheets)} + excluded {money(c.excluded)} = all
                {r.net_ordered ? 'dealers' : 'non-rejected lines'} {money(c.all_lines)} {c.ok ? '✓' : '✗'}
              </Typography>
            ))}
            <Typography variant="body2">
              Fully billed orders checked: {r.billed_spot_check.orders}, off by more than ₹1:{' '}
              {r.billed_spot_check.off_by_more_than_1} (largest gap ₹{r.billed_spot_check.largest_gap})
            </Typography>
            <Typography variant="body2">Lines with GST rate assumed (SKU never billed): {r.assumed_gst_lines}</Typography>
            <Typography variant="body2">Orders up to: {dateLabel(rep.latest_order_date)}</Typography>
          </Grid>
          <Grid item xs={12} md={6}>
            <Typography variant="subtitle2" gutterBottom>
              Ordered in a scheme month, but every order rejected
            </Typography>
            {r.all_rejected.length ? (
              r.all_rejected.map((x) => (
                <Typography key={`${x.dealer}-${x.month}`} variant="body2">
                  {x.dealer} · {months.find((m) => m.month === x.month)?.label} · {money(x.value)} rejected
                </Typography>
              ))
            ) : (
              <Typography variant="body2" color="textSecondary">
                None
              </Typography>
            )}
            {r.beat_clashes.length > 0 && (
              <Alert severity="warning" sx={{ mt: 2 }}>
                Beats owned by two executives in Executive Beats (dealers go to the first):{' '}
                {r.beat_clashes.map((c) => `${c.beat} (${c.kept}, ${c.also})`).join('; ')}
              </Alert>
            )}
          </Grid>
        </Grid>
      </AccordionDetails>
    </Accordion>
  );
};

const SlabTracker = () => {
  const [rep, setRep] = useState(null);
  const [feeds, setFeeds] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [tab, setTab] = useState(0);
  const [search, setSearch] = useState('');
  const [exporting, setExporting] = useState(false);
  const [asOf, setAsOf] = useState('');

  const load = useCallback(() => {
    setLoading(true);
    setError('');
    Promise.all([getSlabReport(asOf), getDealerSalesStatus()])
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
    exportSlabReport(asOf)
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

  const head = [
    'Dealer',
    'Beat',
    ...(sheet?.unmapped ? ['District', 'Employee Name'] : []),
    'Nov Net Ordered',
    ...SLAB_KEYS.map((k) => `Nov Shortfall to ${k}`),
    'Slab',
    'Qualified In',
    'Dec Net Ordered',
    'Nov + Dec Net Ordered',
    'Target by Dec (60%)',
    'Shortfall by Dec',
    'Jan Net Ordered',
    'Nov to Jan Net Ordered',
    'Target by Jan (100%)',
    'Shortfall by Jan',
    'Scheme Status',
  ];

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

          <ReportPanel rep={rep} months={months} />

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
                        {head.map((h, i) => (
                          <TableCell
                            key={h}
                            align={i < (sheet.unmapped ? 4 : 2) || ['Slab', 'Qualified In', 'Scheme Status'].includes(h) ? 'left' : 'right'}
                            sx={{ fontWeight: 600, bgcolor: '#fff', whiteSpace: 'nowrap' }}
                          >
                            {h}
                          </TableCell>
                        ))}
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {dealers.map((d) => (
                        <TableRow key={d.dealer} hover>
                          <TableCell sx={{ fontWeight: 500 }}>{d.dealer}</TableCell>
                          <TableCell sx={{ color: 'text.secondary' }}>{d.beat || '—'}</TableCell>
                          {sheet.unmapped && (
                            <>
                              <TableCell sx={{ color: 'text.secondary' }}>{d.district || '—'}</TableCell>
                              <TableCell sx={{ color: 'text.secondary' }}>{d.employee || '—'}</TableCell>
                            </>
                          )}
                          <TableCell align="right" sx={{ fontWeight: 600 }}>
                            {money(d.nov)}
                          </TableCell>
                          {SLAB_KEYS.map((k) => (
                            <TableCell key={k} align="right" sx={{ color: d.nov_short[k] ? undefined : 'success.main' }}>
                              {d.nov_short[k] ? money(d.nov_short[k]) : '✓'}
                            </TableCell>
                          ))}
                          <TableCell sx={{ fontWeight: d.slab ? 600 : 400, color: d.slab ? undefined : 'text.secondary' }}>
                            {d.slab_label}
                          </TableCell>
                          <TableCell>{d.qualified_in || '—'}</TableCell>
                          <TableCell align="right">{money(d.dec)}</TableCell>
                          <TableCell align="right">{money(d.to_dec)}</TableCell>
                          <TableCell align="right">{money(d.dec_target)}</TableCell>
                          <TableCell align="right" sx={{ color: d.dec_short ? 'error.main' : undefined }}>
                            {money(d.dec_short)}
                          </TableCell>
                          <TableCell align="right">{money(d.jan)}</TableCell>
                          <TableCell align="right">{money(d.to_jan)}</TableCell>
                          <TableCell align="right">{money(d.jan_target)}</TableCell>
                          <TableCell align="right" sx={{ color: d.jan_short ? 'error.main' : undefined }}>
                            {money(d.jan_short)}
                          </TableCell>
                          <TableCell>
                            {d.status && <Chip size="small" label={d.status} color={STATUS_COLOR[d.status.split(' (')[0]] || 'default'} />}
                          </TableCell>
                        </TableRow>
                      ))}
                      {!dealers.length && (
                        <TableRow>
                          <TableCell colSpan={head.length} sx={{ color: 'text.secondary' }}>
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
