import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  Grid,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from '@material-ui/core';
import { IconDownload } from '@tabler/icons';
import { exportSchemeReport, getDealerSalesStatus, getSchemeReport } from '../../../services/dealerSalesService';
import { UploadRow } from '../../dms-uploads/DmsFeedUpload';
import { FEED_DEF } from '../DealerMonthlySales';

// Analytics → Scheme Tracker (Ebco): every dealer against a dealer scheme's slabs, from the
// DMS Order vs Fulfilment report (the same upload as Dealer Monthly Sales). A dealer
// qualifies on what is billed before GST, by billing date; each month must reach its share
// of the slab on its own (sales/dealer_sales/scheme.py). Payment terms are not checked.

const STATUS = {
  on_track: { label: 'On track', color: 'success', hint: 'Every month so far has reached its share of the slab' },
  almost: { label: 'Almost there', color: 'warning', hint: 'Short this month by a quarter of its share or less' },
  push: { label: 'Push', color: 'info', hint: 'Can still make a slab, but short this month' },
  out: { label: 'Missed a month', color: 'default', hint: 'A month that is over missed its share of even the lowest slab' },
};

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const monthLabel = (m) => `${MONTHS[Number(m.slice(5, 7)) - 1]}-${m.slice(2, 4)}`;
const nf = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });
const money = (v) => (v ? `₹${nf.format(v)}` : '—');
const lakh = (v) => `₹${new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 }).format(v / 100000)} L`;
const dateLabel = (iso) =>
  iso ? new Date(`${iso}T00:00:00`).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: '2-digit' }) : '—';
const errMsg = (e, fallback) => e?.response?.data?.msg || fallback;

const SchemeTracker = () => {
  const [report, setReport] = useState(null);
  const [feeds, setFeeds] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [show, setShow] = useState(['on_track', 'almost', 'push']);
  const [search, setSearch] = useState('');
  const [exporting, setExporting] = useState(false);

  const doExport = () => {
    setExporting(true);
    setError('');
    exportSchemeReport(report?.scheme?.key)
      .catch(() => setError('Could not export the scheme.'))
      .finally(() => setExporting(false));
  };

  const load = useCallback(() => {
    setLoading(true);
    setError('');
    Promise.all([getSchemeReport(), getDealerSalesStatus()])
      .then(([r, s]) => {
        setReport(r);
        setFeeds(s.feeds || []);
      })
      .catch((e) => setError(errMsg(e, 'Could not load the scheme.')))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const scheme = report?.scheme;
  const all = useMemo(() => report?.dealers || [], [report]);
  const counts = useMemo(() => {
    const c = {};
    all.forEach((d) => {
      c[d.status] = (c[d.status] || 0) + 1;
    });
    return c;
  }, [all]);
  const bySlab = useMemo(() => {
    const c = {};
    all.forEach((d) => {
      if (d.slab) c[d.slab.amount] = (c[d.slab.amount] || 0) + 1;
    });
    return c;
  }, [all]);
  const dealers = useMemo(() => {
    const term = search.trim().toLowerCase();
    return all.filter(
      (d) => show.includes(d.status) && (!term || `${d.outlet_name} ${d.district}`.toLowerCase().includes(term))
    );
  }, [all, show, search]);
  const toggle = (k) => setShow((s) => (s.includes(k) ? s.filter((x) => x !== k) : [...s, k]));
  const curLabel = report?.current_month ? monthLabel(report.current_month) : null;

  return (
    <Box>
      <Typography variant="h3" gutterBottom>
        Scheme Tracker
      </Typography>
      <Typography variant="body2" color="textSecondary" sx={{ mb: 2 }}>
        Which dealers a scheme&apos;s slabs already cover, and which are a little short this month, so they can be pushed
        to buy more. Counts what is billed before GST, by billing date, from the DMS Order vs Fulfilment report. Each month
        must reach its share of the slab on its own. Payment terms are not checked.
      </Typography>

      <Paper variant="outlined" sx={{ px: 2, mb: 2, borderRadius: 2 }}>
        <UploadRow def={FEED_DEF} statuses={feeds} onUploaded={load} />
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

      {scheme && !loading && (
        <>
          <Paper variant="outlined" sx={{ p: 2, mb: 2, borderRadius: 2 }}>
            <Box display="flex" flexWrap="wrap" alignItems="baseline" gap={1} sx={{ mb: 1.5 }}>
              <Typography variant="h4">{scheme.name}</Typography>
              <Typography variant="body2" color="textSecondary">
                {dateLabel(scheme.start)} to {dateLabel(scheme.end)} · monthly share{' '}
                {scheme.months.map((m) => `${monthLabel(m.month)} ${Math.round(m.share * 100)}%`).join(', ')}
                {curLabel ? ` · month under way: ${curLabel}` : ''} · billed up to {dateLabel(report.last_billed_date)}
              </Typography>
            </Box>
            <Grid container spacing={1.5}>
              {scheme.slabs.map((s) => (
                <Grid item xs={6} md={3} key={s.amount}>
                  <Box sx={{ border: '1px solid #e3e8ef', borderRadius: 2, p: 1.5, height: '100%' }}>
                    <Typography variant="h4">{lakh(s.amount)}</Typography>
                    <Typography variant="body2" color="textSecondary">
                      {s.reward}
                    </Typography>
                    <Typography variant="subtitle2" sx={{ mt: 1 }}>
                      {bySlab[s.amount] || 0} dealer{bySlab[s.amount] === 1 ? '' : 's'} on track
                    </Typography>
                  </Box>
                </Grid>
              ))}
            </Grid>
          </Paper>

          <Paper variant="outlined" sx={{ p: 2, borderRadius: 2 }}>
            <Box display="flex" gap={1} flexWrap="wrap" alignItems="center" sx={{ mb: 2 }}>
              {Object.entries(STATUS).map(([k, s]) => (
                <Chip
                  key={k}
                  title={s.hint}
                  label={`${s.label} (${counts[k] || 0})`}
                  color={show.includes(k) ? (s.color === 'default' ? 'primary' : s.color) : 'default'}
                  variant={show.includes(k) ? 'filled' : 'outlined'}
                  onClick={() => toggle(k)}
                />
              ))}
              <TextField
                size="small"
                label="Search dealer"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                sx={{ ml: 'auto', minWidth: 220 }}
              />
              <Button
                variant="outlined"
                size="small"
                onClick={doExport}
                disabled={exporting || !all.length}
                startIcon={exporting ? <CircularProgress size={14} /> : <IconDownload size={14} />}
                title="Every dealer, all statuses, as an Excel file"
              >
                Export
              </Button>
            </Box>
            <TableContainer sx={{ maxHeight: '68vh' }}>
              <Table size="small" stickyHeader>
                <TableHead>
                  <TableRow>
                    {['Dealer', 'District'].map((h) => (
                      <TableCell key={h} sx={{ fontWeight: 600, bgcolor: '#fff' }}>
                        {h}
                      </TableCell>
                    ))}
                    {scheme.months.map((m) => (
                      <TableCell
                        key={m.month}
                        align="right"
                        sx={{ fontWeight: 600, bgcolor: m.month === report.current_month ? '#eef4ff' : '#fff' }}
                      >
                        {monthLabel(m.month)}
                      </TableCell>
                    ))}
                    {['Total', 'On track for', 'Next slab', `Still to bill${curLabel ? ` in ${curLabel}` : ''}`, 'Open orders', 'Status'].map(
                      (h) => (
                        <TableCell key={h} align={h === 'Status' ? 'left' : 'right'} sx={{ fontWeight: 600, bgcolor: '#fff' }}>
                          {h}
                        </TableCell>
                      )
                    )}
                  </TableRow>
                </TableHead>
                <TableBody>
                  {dealers.map((d) => {
                    const st = STATUS[d.status];
                    return (
                      <TableRow key={d.outlet_id} hover>
                        <TableCell sx={{ fontWeight: 500 }}>{d.outlet_name}</TableCell>
                        <TableCell sx={{ color: 'text.secondary' }}>{d.district}</TableCell>
                        {d.billed.map((v, i) => (
                          <TableCell
                            key={scheme.months[i].month}
                            align="right"
                            sx={{ bgcolor: scheme.months[i].month === report.current_month ? '#f5f8ff' : undefined }}
                          >
                            {money(v)}
                          </TableCell>
                        ))}
                        <TableCell align="right" sx={{ fontWeight: 600 }}>
                          {money(d.total)}
                        </TableCell>
                        <TableCell align="right">{d.slab ? `${lakh(d.slab.amount)} · ${d.slab.reward}` : '—'}</TableCell>
                        <TableCell align="right">{d.next ? lakh(d.next.amount) : '—'}</TableCell>
                        <TableCell align="right" sx={{ fontWeight: 600 }}>
                          {d.next ? `${money(d.next.need)} of ${money(d.next.share)}` : '—'}
                        </TableCell>
                        <TableCell align="right" title="Accepted, not yet billed — before GST">
                          {money(d.open_orders)}
                        </TableCell>
                        <TableCell>
                          <Chip
                            size="small"
                            label={d.status === 'out' && d.missed ? `Missed ${monthLabel(d.missed)}` : st.label}
                            color={st.color}
                            title={st.hint}
                          />
                        </TableCell>
                      </TableRow>
                    );
                  })}
                  {!dealers.length && (
                    <TableRow>
                      <TableCell colSpan={scheme.months.length + 8} sx={{ color: 'text.secondary' }}>
                        {all.length ? 'No dealer matches.' : 'No orders yet — upload the DMS Order vs Fulfilment report above.'}
                      </TableCell>
                    </TableRow>
                  )}
                </TableBody>
              </Table>
            </TableContainer>
          </Paper>
        </>
      )}
    </Box>
  );
};

export default SchemeTracker;
