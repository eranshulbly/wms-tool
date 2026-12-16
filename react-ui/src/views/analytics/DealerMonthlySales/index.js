import React, { Fragment, useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Autocomplete,
  Box,
  Chip,
  CircularProgress,
  MenuItem,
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
import { IconChevronDown, IconChevronRight } from '@tabler/icons';
import { getDealerSales, getDealerSalesProducts, getDealerSalesStatus, uploadDealerSales, uploadSaleReturns } from '../../../services/dealerSalesService';
import { UploadRow } from '../../dms-uploads/DmsFeedUpload';
import { DMS_REPORTS } from '../../../ui-component/DmsReportLink';
import ProductTable from './ProductTable';

// Analytics → Dealer Monthly Sales (Ebco): each dealer's orders by month, in every order
// state, from the DMS Order vs Fulfilment report uploaded here. A month is the order's
// month (Order Date). The amounts are before GST: Fulfilled is DMS's Amount_Without_GST,
// Ordered is DMS's Order Amount less GST (the server works it out, dealer_sales/service.py).
// A dealer's row adds up the states picked; open it for each state on its own.
// By product: each SKU the same way, for every dealer or one (ProductTable.js).

// Also the upload on the Scheme Tracker page (same report, same table).
export const FEED_DEF = {
  feed: 'order_fulfilment',
  label: 'Order vs Fulfilment',
  report: DMS_REPORTS.order_fulfilment,
  accept: '.csv,.xlsx',
  upload: uploadDealerSales,
  replacedText: 'Orders already here updated, new ones added; all other orders kept.',
};

// Uploaded next to it wherever it is (here, Order Fulfilment, Dealer Slab Tracker).
export const RETURNS_FEED_DEF = {
  feed: 'sale_returns',
  label: 'Secondary Sale Returns',
  report: DMS_REPORTS.sale_returns,
  accept: '.csv,.xlsx',
  upload: uploadSaleReturns,
  replacedText: 'Returns already here updated, new ones added; all other returns kept.',
};

// The status rows of one feed, out of /api/dealer-sales/status.
export const feedStatuses = (feeds, def) => feeds.filter((f) => f.feed === def.feed);

// Quantities only by product: units of different products do not add up per dealer.
const MEASURES = [
  { key: 'ordered', label: 'Order amount' },
  { key: 'fulfilled', label: 'Fulfilled amount' },
  { key: 'orders', label: 'Number of orders' },
  { key: 'ordered_qty', label: 'Quantity ordered', productOnly: true },
  { key: 'fulfilled_qty', label: 'Quantity fulfilled', productOnly: true },
];

const nf = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const monthLabel = (m) => `${MONTHS[Number(m.slice(5, 7)) - 1]}-${m.slice(2, 4)}`;
const dateLabel = (iso) => (iso ? new Date(`${iso}T00:00:00`).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: '2-digit' }) : '');
const show = (v) => (v ? nf.format(v) : '—');
const errMsg = (e, fallback) => e?.response?.data?.msg || fallback;

// {state: {month: value}} for one dealer (or all), the measure picked.
const byStateMonth = (cells, measure) => {
  const out = {};
  cells.forEach((c) => {
    out[c.state] = out[c.state] || {};
    out[c.state][c.month] = (out[c.state][c.month] || 0) + c[measure];
  });
  return out;
};

const sumRow = (grid, states, months) => {
  const row = {};
  months.forEach((m) => {
    row[m] = states.reduce((a, s) => a + ((grid[s] || {})[m] || 0), 0);
  });
  row.total = months.reduce((a, m) => a + row[m], 0);
  return row;
};

const DealerMonthlySales = () => {
  const [report, setReport] = useState(null);
  const [products, setProducts] = useState(null);
  const [view, setView] = useState('dealer'); // 'dealer' | 'product'
  const [dealerId, setDealerId] = useState(null); // By product: one dealer's products
  const [feeds, setFeeds] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [measure, setMeasure] = useState('ordered');
  const [picked, setPicked] = useState(null); // state keys; null = all
  const [search, setSearch] = useState('');
  const [open, setOpen] = useState({});

  const load = useCallback(() => {
    setLoading(true);
    setError('');
    Promise.all([getDealerSales(), getDealerSalesStatus(), getDealerSalesProducts()])
      .then(([r, s, p]) => {
        setReport(r);
        setFeeds(s.feeds || []);
        setProducts(p);
      })
      .catch((e) => setError(errMsg(e, 'Could not load the dealer sales.')))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const months = useMemo(() => report?.months || [], [report]);
  const allStates = useMemo(() => report?.states || [], [report]);
  const states = useMemo(() => picked || allStates.map((s) => s.key), [picked, allStates]);
  const changeView = (v) => {
    setView(v);
    if (v === 'dealer' && MEASURES.find((m) => m.key === measure)?.productOnly) setMeasure('ordered');
  };
  const dealerOptions = useMemo(
    () =>
      Object.entries(products?.dealers || {})
        .map(([id, d]) => ({ id, label: d.district ? `${d.outlet_name} (${d.district})` : d.outlet_name }))
        .sort((a, b) => a.label.localeCompare(b.label)),
    [products]
  );
  const toggleState = (key) => {
    const next = states.includes(key) ? states.filter((s) => s !== key) : [...states, key];
    setPicked(allStates.map((s) => s.key).filter((s) => next.includes(s)));
  };

  // Each dealer with its grid and the row the picked states add up to, largest first.
  const dealers = useMemo(() => {
    const term = search.trim().toLowerCase();
    return (report?.dealers || [])
      .filter((d) => !term || `${d.outlet_name} ${d.district} ${d.outlet_id}`.toLowerCase().includes(term))
      .map((d) => {
        const grid = byStateMonth(d.cells, measure);
        return { ...d, grid, row: sumRow(grid, states, months) };
      })
      .filter((d) => d.row.total)
      .sort((a, b) => b.row.total - a.row.total || a.outlet_name.localeCompare(b.outlet_name));
  }, [report, measure, states, months, search]);

  const allGrid = useMemo(() => byStateMonth(dealers.flatMap((d) => d.cells), measure), [dealers, measure]);
  const allRow = sumRow(allGrid, states, months);
  const stateLabel = Object.fromEntries(allStates.map((s) => [s.key, s.label]));

  const StateRows = ({ grid, id }) =>
    states.map((s) => {
      const r = sumRow(grid, [s], months);
      return (
        <TableRow key={`${id}-${s}`} sx={{ bgcolor: '#fafbfc' }}>
          <TableCell sx={{ pl: 6, color: 'text.secondary' }} colSpan={2}>
            {stateLabel[s] || s}
          </TableCell>
          {months.map((m) => (
            <TableCell key={m} align="right" sx={{ color: 'text.secondary' }}>
              {show(r[m])}
            </TableCell>
          ))}
          <TableCell align="right" sx={{ color: 'text.secondary' }}>
            {show(r.total)}
          </TableCell>
        </TableRow>
      );
    });

  const Row = ({ id, name, sub, grid, row, bold }) => (
    <Fragment>
      <TableRow hover onClick={() => setOpen((o) => ({ ...o, [id]: !o[id] }))} sx={{ cursor: 'pointer' }}>
        <TableCell sx={{ fontWeight: bold ? 700 : 500 }}>
          <Box display="flex" alignItems="center" gap={0.5}>
            {open[id] ? <IconChevronDown size={14} /> : <IconChevronRight size={14} />}
            {name}
          </Box>
        </TableCell>
        <TableCell sx={{ color: 'text.secondary' }}>{sub}</TableCell>
        {months.map((m) => (
          <TableCell key={m} align="right" sx={{ fontWeight: bold ? 700 : 400 }}>
            {show(row[m])}
          </TableCell>
        ))}
        <TableCell align="right" sx={{ fontWeight: 700 }}>
          {show(row.total)}
        </TableCell>
      </TableRow>
      {open[id] && <StateRows grid={grid} id={id} />}
    </Fragment>
  );

  return (
    <Box>
      <Typography variant="h3" gutterBottom>
        Dealer Monthly Sales
      </Typography>
      <Typography variant="body2" color="textSecondary" sx={{ mb: 2 }}>
        Each dealer&apos;s or each product&apos;s orders by month, in every order state, from the DMS Order vs Fulfilment
        report. A month is the order&apos;s month (Order Date); amounts are before GST. Click a dealer for each
        state on its own, or a product for the dealers that ordered it.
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

      <Paper variant="outlined" sx={{ p: 2, borderRadius: 2 }}>
        <Box display="flex" gap={2} flexWrap="wrap" alignItems="center" sx={{ mb: 2 }}>
          <TextField select size="small" label="View" value={view} onChange={(e) => changeView(e.target.value)} sx={{ minWidth: 140 }}>
            <MenuItem value="dealer">By dealer</MenuItem>
            <MenuItem value="product">By product</MenuItem>
          </TextField>
          <TextField select size="small" label="Show" value={measure} onChange={(e) => setMeasure(e.target.value)} sx={{ minWidth: 180 }}>
            {MEASURES.filter((m) => view === 'product' || !m.productOnly).map((m) => (
              <MenuItem key={m.key} value={m.key}>
                {m.label}
              </MenuItem>
            ))}
          </TextField>
          <TextField
            size="small"
            label={view === 'product' ? 'Search product' : 'Search dealer'}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            sx={{ minWidth: 220 }}
          />
          {view === 'product' && (
            <Autocomplete
              size="small"
              options={dealerOptions}
              value={dealerOptions.find((o) => o.id === dealerId) || null}
              onChange={(e, o) => setDealerId(o ? o.id : null)}
              isOptionEqualToValue={(o, v) => o.id === v.id}
              renderInput={(params) => <TextField {...params} label="Dealer" placeholder="All dealers" />}
              sx={{ minWidth: 280 }}
            />
          )}
          <Box display="flex" gap={1} flexWrap="wrap" alignItems="center">
            <Typography variant="caption" color="textSecondary">
              States:
            </Typography>
            {allStates.map((s) => (
              <Chip
                key={s.key}
                size="small"
                label={s.label}
                color={states.includes(s.key) ? 'primary' : 'default'}
                variant={states.includes(s.key) ? 'filled' : 'outlined'}
                onClick={() => toggleState(s.key)}
              />
            ))}
          </Box>
          {report?.date_from && (
            <Typography variant="caption" color="textSecondary" sx={{ ml: 'auto' }}>
              Orders {dateLabel(report.date_from)} to {dateLabel(report.date_to)}
              {view === 'dealer' && ` · ${dealers.length} dealer${dealers.length === 1 ? '' : 's'}`}
            </Typography>
          )}
        </Box>

        {loading ? (
          <Box py={4} textAlign="center">
            <CircularProgress size={24} />
          </Box>
        ) : !months.length ? (
          <Typography variant="body2" color="textSecondary" sx={{ py: 2 }}>
            No orders yet — upload the DMS Order vs Fulfilment report above.
          </Typography>
        ) : view === 'product' ? (
          <ProductTable
            data={products}
            months={months}
            monthLabel={monthLabel}
            measure={measure}
            states={states}
            search={search}
            dealerId={dealerId}
          />
        ) : (
          <TableContainer sx={{ maxHeight: '68vh' }}>
            <Table size="small" stickyHeader>
              <TableHead>
                <TableRow>
                  <TableCell sx={{ fontWeight: 600, bgcolor: '#fff' }}>Dealer</TableCell>
                  <TableCell sx={{ fontWeight: 600, bgcolor: '#fff' }}>District</TableCell>
                  {months.map((m) => (
                    <TableCell key={m} align="right" sx={{ fontWeight: 600, bgcolor: '#fff' }}>
                      {monthLabel(m)}
                    </TableCell>
                  ))}
                  <TableCell align="right" sx={{ fontWeight: 600, bgcolor: '#fff' }}>
                    Total
                  </TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                <Row id="__all" name="All dealers" sub="" grid={allGrid} row={allRow} bold />
                {dealers.map((d) => (
                  <Row key={d.outlet_id} id={d.outlet_id} name={d.outlet_name} sub={d.district} grid={d.grid} row={d.row} />
                ))}
                {!dealers.length && (
                  <TableRow>
                    <TableCell colSpan={months.length + 3} sx={{ color: 'text.secondary' }}>
                      No dealer matches.
                    </TableCell>
                  </TableRow>
                )}
              </TableBody>
            </Table>
          </TableContainer>
        )}
      </Paper>
    </Box>
  );
};

export default DealerMonthlySales;
