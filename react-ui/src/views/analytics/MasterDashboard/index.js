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
import BlacklistMark from '../../../ui-component/BlacklistMark';
import Chart from './ApexChart';
import { ReportFiles, REPORT_FILES } from '../reportFiles';

// Analytics → Master Dashboard (admin, Ebco). Net Ordered, Net Fulfilled and Margin,
// before GST, month by month (a table), per dealer and per DSR — the DSR Sale Summary's numbers for
// each month (api/modules/sales/dealer_sales/dashboard.py). An executive or a dealer picked
// above narrows every number, chart and table on the page.

const nf = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });
const money = (v) => (v === null || v === undefined ? '' : `₹${nf.format(v)}`);
const pct = (v) => (v === null || v === undefined ? '–' : `${(v * 100).toFixed(1)}%`);
// ₹ in lakh / crore for chart axes, where full figures do not fit.
const short = (v) => {
  const a = Math.abs(v);
  if (a >= 1e7) return `₹${(v / 1e7).toFixed(1)} Cr`;
  if (a >= 1e5) return `₹${(v / 1e5).toFixed(1)} L`;
  if (a >= 1e3) return `₹${(v / 1e3).toFixed(0)} K`;
  return `₹${nf.format(v)}`;
};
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
  { key: 'ordered', label: 'Net Ordered' },
  { key: 'net', label: 'Net Fulfilled' },
  { key: 'margin', label: 'Margin' },
  { key: 'margin_pct', label: 'Margin %' }
];

// Fixed series colours (categorical slots 1–2, in order): a series keeps its colour.
const SERIES = [
  { key: 'ordered', label: 'Net Ordered', color: '#257de0' },
  { key: 'net', label: 'Net Fulfilled', color: '#f47230' }
];
const MARGIN_COLOR = '#257de0';

const baseChart = (labels) => ({
  chart: { toolbar: { show: false }, zoom: { enabled: false }, fontFamily: 'inherit' },
  xaxis: { categories: labels },
  yaxis: { labels: { formatter: short } },
  grid: { borderColor: '#eeeeee', strokeDashArray: 3 },
  dataLabels: { enabled: false },
  legend: { position: 'top', horizontalAlign: 'left' }
});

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

  const labels = trend.map((m) => {
    const [y, mo] = m.month.split('-');
    return `${new Date(Number(y), Number(mo) - 1, 1).toLocaleString('en-IN', { month: 'short' })} '${y.slice(2)}`;
  });

  const amountsChart = {
    options: {
      ...baseChart(labels),
      colors: SERIES.map((s) => s.color),
      stroke: { width: 2, curve: 'straight' },
      markers: { size: 4, strokeColors: '#ffffff', strokeWidth: 2 },
      dataLabels: {
        enabled: true,
        formatter: short,
        offsetY: -6,
        style: { fontSize: '11px', fontWeight: 500 },
        background: { enabled: true, borderWidth: 0, opacity: 0.9, padding: 3 }
      },
      tooltip: { shared: true, y: { formatter: money } }
    },
    series: SERIES.map((s) => ({ name: s.label, data: trend.map((m) => Math.round(m[s.key])) }))
  };

  const marginChart = {
    options: {
      ...baseChart(labels),
      colors: [MARGIN_COLOR],
      plotOptions: { bar: { columnWidth: '40%', borderRadius: 4, dataLabels: { position: 'top' } } },
      dataLabels: {
        enabled: true,
        formatter: short,
        offsetY: -20,
        style: { fontSize: '12px', fontWeight: 500, colors: ['#364152'] }
      },
      tooltip: {
        y: {
          formatter: (v, { dataPointIndex }) => `${money(v)} (${pct(trend[dataPointIndex]?.margin_pct)} of costed sales)`
        }
      },
      legend: { show: false }
    },
    series: [{ name: 'Margin', data: trend.map((m) => Math.round(m.margin)) }]
  };

  const monthOptions = [...months].reverse(); // oldest first
  const scope = [se, dealer?.dealer].filter(Boolean).join(' · ') || 'All dealers';

  return (
    <Box>
      <Typography variant="h3" gutterBottom>
        Master Dashboard
      </Typography>
      <Typography variant="body2" color="textSecondary" sx={{ mb: 2 }}>
        Before GST. Net Ordered is by order date, less the approved returns of those orders; Net Fulfilled is invoiced in
        the month less the approved returns dated in it. The same numbers as DSR Sale Summary, month by month.
      </Typography>

      <ReportFiles keys={REPORT_FILES.masterDashboard} />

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
          No orders, invoices or returns uploaded yet. Upload them on Analytics → Upload Reports.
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
            <Tile label="Net Ordered" value={money(totals.ordered)} note={`${scope}, ${dash.period_label}`} />
            <Tile label="Net Fulfilled" value={money(totals.net)} note={totals.ordered ? `${pct(totals.net / totals.ordered)} of net ordered` : ''} />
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
              <Box display="flex" flexWrap="wrap" gap={2} sx={{ mb: 2 }}>
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 2, flex: '2 1 480px', minWidth: 0 }}>
                  <Typography variant="h5">Net Ordered and Net Fulfilled by month</Typography>
                  <Chart type="line" height={300} options={amountsChart.options} series={amountsChart.series} />
                </Paper>
                <Paper variant="outlined" sx={{ p: 2, borderRadius: 2, flex: '1 1 320px', minWidth: 0 }}>
                  <Typography variant="h5">Margin by month</Typography>
                  <Chart type="bar" height={300} options={marginChart.options} series={marginChart.series} />
                </Paper>
              </Box>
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
                      <TableCell>{d.dealer}<BlacklistMark name={d.dealer} /></TableCell>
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
