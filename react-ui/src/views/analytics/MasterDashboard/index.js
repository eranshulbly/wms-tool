import React, { useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Autocomplete,
  Box,
  CircularProgress,
  MenuItem,
  Paper,
  Tab,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TableSortLabel,
  Tabs,
  TextField,
  Typography
} from '@material-ui/core';
import { getMasterDashboard } from '../../../services/dealerSalesService';

// Analytics → Master Dashboard (admin, Ebco). Ordered, Fulfilled, Returns, Net and Margin,
// before GST, month by month (a table), per dealer and per DSR — the DSR Sale Summary's numbers for
// each month (api/modules/sales/dealer_sales/dashboard.py). An executive or a dealer picked
// above narrows every number, chart and table on the page.

const nf = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });
const money = (v) => (v === null || v === undefined ? '' : `₹${nf.format(v)}`);
const pct = (v) => (v === null || v === undefined ? '–' : `${(v * 100).toFixed(1)}%`);
const errMsg = (e, fallback) => e?.response?.data?.msg || fallback;

const KEYS = ['ordered', 'fulfilled', 'returns', 'net', 'margin', 'costed', 'uncosted'];
const blank = () => Object.fromEntries(KEYS.map((k) => [k, 0]));
const finish = (v) => ({ ...v, margin_pct: v.costed > 0 ? v.margin / v.costed : null });
const sum = (rows) => {
  const t = blank();
  rows.forEach((r) => KEYS.forEach((k) => (t[k] += r[k] || 0)));
  return finish(t);
};

const COLUMNS = [
  { key: 'ordered', label: 'Ordered' },
  { key: 'fulfilled', label: 'Fulfilled' },
  { key: 'returns', label: 'Returns' },
  { key: 'net', label: 'Net (Fulfilled − Returns)' },
  { key: 'margin', label: 'Margin' },
  { key: 'margin_pct', label: 'Margin %' }
];

const Tile = ({ label, value, note }) => (
  <Paper variant="outlined" sx={{ p: 2, borderRadius: 2, flex: '1 1 160px', minWidth: 160 }}>
    <Typography variant="body2" color="textSecondary">
      {label}
    </Typography>
    <Typography variant="h3" sx={{ mt: 0.5, whiteSpace: 'nowrap' }}>
      {value}
    </Typography>
    {note && (
      <Typography variant="caption" color="textSecondary">
        {note}
      </Typography>
    )}
  </Paper>
);

const Cells = ({ row, bold }) =>
  COLUMNS.map((c) => (
    <TableCell
      key={c.key}
      align="right"
      sx={{ whiteSpace: 'nowrap', fontWeight: bold ? 600 : 400, color: row[c.key] < 0 ? 'error.main' : undefined }}
    >
      {c.key === 'margin_pct' ? pct(row[c.key]) : money(row[c.key])}
    </TableCell>
  ));

const SortHead = ({ columns, sort, setSort, first }) => (
  <TableHead>
    <TableRow>
      {first}
      {columns.map((c) => (
        <TableCell key={c.key} align="right" sx={{ whiteSpace: 'nowrap' }}>
          <TableSortLabel
            active={sort.key === c.key}
            direction={sort.key === c.key ? sort.dir : 'desc'}
            onClick={() => setSort({ key: c.key, dir: sort.key === c.key && sort.dir === 'desc' ? 'asc' : 'desc' })}
          >
            {c.label}
          </TableSortLabel>
        </TableCell>
      ))}
    </TableRow>
  </TableHead>
);

const sorted = (rows, sort) =>
  [...rows].sort((a, b) => {
    const x = a[sort.key] ?? -Infinity;
    const y = b[sort.key] ?? -Infinity;
    return sort.dir === 'desc' ? y - x : x - y;
  });

const MasterDashboard = () => {
  const [months, setMonths] = useState([]); // newest first
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [dash, setDash] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [se, setSe] = useState(''); // '' = every DSR
  const [dealer, setDealer] = useState(null); // null = every dealer
  const [tab, setTab] = useState(0);
  const [dealerSort, setDealerSort] = useState({ key: 'net', dir: 'desc' });
  const [seSort, setSeSort] = useState({ key: 'net', dir: 'desc' });

  const load = (f, t) => {
    setLoading(true);
    setError('');
    getMasterDashboard(f, t)
      .then((res) => {
        setMonths(res.months || []);
        setDash(res.dashboard);
        if (res.dashboard) {
          setFrom(res.dashboard.months[0]);
          setTo(res.dashboard.months[res.dashboard.months.length - 1]);
        }
      })
      .catch((e) => setError(errMsg(e, 'Could not load the dashboard.')))
      .finally(() => setLoading(false));
  };

  useEffect(() => load(), []);

  const changeRange = (f, t) => {
    if (f > t) [f, t] = [t, f];
    setFrom(f);
    setTo(t);
    load(f, t);
  };

  const executives = useMemo(() => [...new Set((dash?.dealers || []).map((d) => d.executive))].sort(), [dash]);

  // Dealers in view: the DSR and dealer picked above.
  const inView = useMemo(
    () =>
      (dash?.dealers || []).filter((d) => (!se || d.executive === se) && (!dealer || d.dealer === dealer.dealer)),
    [dash, se, dealer]
  );

  const trend = useMemo(
    () =>
      (dash?.trend || []).map((m, i) => ({
        month: m.month,
        label: m.label,
        ...sum(inView.map((d) => d.months[i]))
      })),
    [dash, inView]
  );
  const totals = useMemo(() => sum(trend), [trend]);

  const seRows = useMemo(() => {
    const by = {};
    inView.forEach((d) => (by[d.executive] = by[d.executive] || []).push(d));
    return Object.entries(by).map(([name, rows]) => ({ name, dealers: rows.length, ...sum(rows) }));
  }, [inView]);

  const monthOptions = [...months].reverse(); // oldest first
  const scope = [se, dealer?.dealer].filter(Boolean).join(' · ') || 'All dealers';

  return (
    <Box>
      <Typography variant="h3" gutterBottom>
        Master Dashboard
      </Typography>
      <Typography variant="body2" color="textSecondary" sx={{ mb: 2 }}>
        Before GST. Ordered is by order date, less the approved returns of those orders; Fulfilled is invoiced in the
        month; Returns are approved returns dated in the month. The same numbers as DSR Sale Summary, month by month.
      </Typography>

      {error && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {error}
        </Alert>
      )}

      {loading && !dash && (
        <Box display="flex" justifyContent="center" sx={{ py: 6 }}>
          <CircularProgress />
        </Box>
      )}

      {!loading && !dash && !error && (
        <Alert severity="info">
          No orders, invoices or returns uploaded yet. Upload them on DSR Sale Summary.
        </Alert>
      )}

      {dash && (
        <>
          <Box display="flex" flexWrap="wrap" alignItems="center" gap={1.5} sx={{ mb: 2 }}>
            <TextField select size="small" label="From" value={from} sx={{ minWidth: 150 }} onChange={(e) => changeRange(e.target.value, to)}>
              {monthOptions.map((m) => (
                <MenuItem key={m.month} value={m.month}>
                  {m.label}
                </MenuItem>
              ))}
            </TextField>
            <TextField select size="small" label="To" value={to} sx={{ minWidth: 150 }} onChange={(e) => changeRange(from, e.target.value)}>
              {monthOptions.map((m) => (
                <MenuItem key={m.month} value={m.month}>
                  {m.label}
                </MenuItem>
              ))}
            </TextField>
            <TextField
              select
              size="small"
              label="DSR"
              value={se}
              SelectProps={{ displayEmpty: true }}
              InputLabelProps={{ shrink: true }}
              sx={{ minWidth: 180 }}
              onChange={(e) => {
                setSe(e.target.value);
                setDealer(null);
              }}
            >
              <MenuItem value="">All DSRs</MenuItem>
              {executives.map((s) => (
                <MenuItem key={s} value={s}>
                  {s}
                </MenuItem>
              ))}
            </TextField>
            <Autocomplete
              size="small"
              sx={{ minWidth: 300 }}
              options={(dash.dealers || []).filter((d) => !se || d.executive === se)}
              getOptionLabel={(d) => d.dealer}
              isOptionEqualToValue={(a, b) => a.dealer === b.dealer}
              value={dealer}
              onChange={(_, v) => setDealer(v)}
              renderInput={(p) => <TextField {...p} label="Dealer" placeholder="All dealers" />}
            />
            {loading && <CircularProgress size={20} />}
          </Box>

          <Box display="flex" flexWrap="wrap" gap={1.5} sx={{ mb: 2 }}>
            <Tile label="Ordered" value={money(totals.ordered)} note={`${scope}, ${dash.period_label}`} />
            <Tile label="Fulfilled" value={money(totals.fulfilled)} note={totals.ordered ? `${pct(totals.fulfilled / totals.ordered)} of ordered` : ''} />
            <Tile label="Returns" value={money(totals.returns)} note={totals.fulfilled ? `${pct(totals.returns / totals.fulfilled)} of fulfilled` : ''} />
            <Tile label="Net (Fulfilled − Returns)" value={money(totals.net)} />
            <Tile
              label="Margin"
              value={money(totals.margin)}
              note={`${pct(totals.margin_pct)} of costed sales${totals.uncosted ? ` · ${money(totals.uncosted)} uncosted` : ''}`}
            />
          </Box>

          <Paper variant="outlined" sx={{ px: 2, mb: 2, borderRadius: 2 }}>
            <Tabs value={tab} onChange={(_, v) => setTab(v)}>
              <Tab label="Month-wise" />
              <Tab label={`Dealer-wise (${inView.length})`} />
              <Tab label="DSR-wise" />
            </Tabs>
          </Paper>

          {tab === 0 && (
            <>
              <TableContainer component={Paper} variant="outlined" sx={{ borderRadius: 2 }}>
                <Table size="small">
                  <TableHead>
                    <TableRow>
                      <TableCell>Month</TableCell>
                      {COLUMNS.map((c) => (
                        <TableCell key={c.key} align="right" sx={{ whiteSpace: 'nowrap' }}>
                          {c.label}
                        </TableCell>
                      ))}
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {[...trend].reverse().map((m) => (
                      <TableRow key={m.month} hover>
                        <TableCell sx={{ whiteSpace: 'nowrap' }}>{m.label}</TableCell>
                        <Cells row={m} />
                      </TableRow>
                    ))}
                    <TableRow>
                      <TableCell sx={{ fontWeight: 600 }}>Total</TableCell>
                      <Cells row={totals} bold />
                    </TableRow>
                  </TableBody>
                </Table>
              </TableContainer>
            </>
          )}

          {tab === 1 && (
            <TableContainer component={Paper} variant="outlined" sx={{ borderRadius: 2, maxHeight: 640 }}>
              <Table size="small" stickyHeader>
                <SortHead
                  columns={COLUMNS}
                  sort={dealerSort}
                  setSort={setDealerSort}
                  first={
                    <>
                      <TableCell>Dealer</TableCell>
                      <TableCell>DSR</TableCell>
                    </>
                  }
                />
                <TableBody>
                  {sorted(inView, dealerSort).map((d) => (
                    <TableRow
                      key={d.dealer}
                      hover
                      sx={{ cursor: 'pointer' }}
                      onClick={() => {
                        setDealer(d);
                        setTab(0);
                      }}
                    >
                      <TableCell>{d.dealer}</TableCell>
                      <TableCell sx={{ whiteSpace: 'nowrap' }}>{d.executive}</TableCell>
                      <Cells row={d} />
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              <Typography variant="caption" color="textSecondary" component="div" sx={{ p: 1 }}>
                Click a dealer to see its month by month.
              </Typography>
            </TableContainer>
          )}

          {tab === 2 && (
            <TableContainer component={Paper} variant="outlined" sx={{ borderRadius: 2 }}>
              <Table size="small">
                <SortHead
                  columns={COLUMNS}
                  sort={seSort}
                  setSort={setSeSort}
                  first={
                    <>
                      <TableCell>DSR</TableCell>
                      <TableCell align="right">Dealers</TableCell>
                    </>
                  }
                />
                <TableBody>
                  {sorted(seRows, seSort).map((s) => (
                    <TableRow
                      key={s.name}
                      hover
                      sx={{ cursor: 'pointer' }}
                      onClick={() => {
                        setSe(s.name);
                        setDealer(null);
                        setTab(0);
                      }}
                    >
                      <TableCell sx={{ whiteSpace: 'nowrap' }}>{s.name}</TableCell>
                      <TableCell align="right">{s.dealers}</TableCell>
                      <Cells row={s} />
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              <Typography variant="caption" color="textSecondary" component="div" sx={{ p: 1 }}>
                Click a DSR to see their month by month.
              </Typography>
            </TableContainer>
          )}
        </>
      )}
    </Box>
  );
};

export default MasterDashboard;
