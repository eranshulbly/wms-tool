import React, { Fragment, useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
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
import { getOrderFulfilment, setOrderHold } from '../../services/orderFulfilmentService';
import { getDealerSalesStatus } from '../../services/dealerSalesService';
import { getFeedStatus } from '../../services/tatCheckService';
import { FEEDS, UploadRow } from '../dms-uploads/DmsFeedUpload';
import { FEED_DEF as ORDERS_FEED, RETURNS_FEED_DEF, feedStatuses } from '../analytics/DealerMonthlySales';

// Order Tracking → Order Fulfilment (Ebco): which open DMS orders the stock can fill, dealer
// by dealer. Open orders come from the DMS Order vs Fulfilment report, stock from the DMS
// Inventory Report — both uploaded here (the same uploads as Dealer Monthly Sales and TAT
// Check). Oldest order first: an order the stock can fill completely takes its stock, the
// next order sees what is left (api/modules/sales/order_fulfilment/rules.py). An order put
// on hold takes no stock, so what it would have taken goes to the others.

const INVENTORY_FEED = FEEDS.find((f) => f.feed === 'inventory');

const STATUS = {
  full: { label: 'Can fill', color: 'success', hint: 'Every item is in stock' },
  partial: { label: 'Partly', color: 'warning', hint: 'Some items are in stock, some short' },
  none: { label: 'Nothing in stock', color: 'default', hint: 'None of its items is in stock' },
  held: { label: 'On hold', color: 'secondary', hint: 'Takes no stock until released' },
};
const DMS_STATE = { placed: 'Placed', accepted: 'Accepted', partialfulfilled: 'Part fulfilled' };

const nf = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });
const qf = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 });
const money = (v) => (v ? `₹${nf.format(v)}` : '—');
const heldLabel = (h) =>
  h ? `On hold${h.held_by ? ` by ${h.held_by}` : ''}${h.held_on ? `, ${new Date(h.held_on).toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })}` : ''}` : '';
const dateLabel = (iso) =>
  iso ? new Date(`${iso}T00:00:00`).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: '2-digit' }) : '';
const errMsg = (e, fallback) => e?.response?.data?.msg || fallback;

// The order columns, each with what its filter box (under the header) matches: the text the
// cell shows, and for amounts the plain number too (so "59576" finds ₹59,576).
const COLUMNS = [
  { key: 'order_id', label: 'Order no.', text: (o) => o.order_id },
  { key: 'date', label: 'Order date', text: (o) => dateLabel(o.order_date) },
  { key: 'state', label: 'DMS state', text: (o) => DMS_STATE[o.order_state] || o.order_state },
  { key: 'items', label: 'Items in stock', right: true, text: (o) => `${o.lines_full} of ${o.line_count}` },
  { key: 'value', label: 'Order Amount', right: true, text: (o) => `${money(o.value)} ${Math.round(o.value)}` },
  { key: 'fill', label: 'Fulfillable Amnt', right: true, text: (o) => `${money(o.fill_value)} ${Math.round(o.fill_value)}` },
  { key: 'status', label: 'Status', text: (o) => STATUS[o.status].label },
];

const OrderFulfilment = () => {
  const [report, setReport] = useState(null);
  const [invStatus, setInvStatus] = useState([]);
  const [ordStatus, setOrdStatus] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [show, setShow] = useState(['full', 'partial', 'held']);
  const [holding, setHolding] = useState('');
  const [search, setSearch] = useState('');
  const [open, setOpen] = useState({});
  const [filters, setFilters] = useState({});

  const load = useCallback(() => {
    setLoading(true);
    setError('');
    getFeedStatus()
      .then((s) => setInvStatus((s.feeds || []).filter((f) => f.feed === 'inventory')))
      .catch(() => setInvStatus([]));
    getDealerSalesStatus()
      .then((s) => setOrdStatus(s.feeds || []))
      .catch(() => setOrdStatus([]));
    getOrderFulfilment()
      .then(setReport)
      .catch((e) => {
        setReport(null);
        setError(errMsg(e, 'Could not check the orders.'));
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const dealers = useMemo(() => {
    const term = search.trim().toLowerCase();
    return (report?.dealers || [])
      .map((d) => {
        const hit = !term || `${d.outlet_name} ${d.district}`.toLowerCase().includes(term);
        const orders = d.orders.filter(
          (o) =>
            show.includes(o.status) &&
            (hit || o.order_id.includes(term)) &&
            COLUMNS.every((c) => !filters[c.key] || c.text(o).toLowerCase().includes(filters[c.key].trim().toLowerCase()))
        );
        return { ...d, orders };
      })
      .filter((d) => d.orders.length);
  }, [report, show, search, filters]);

  // Totals of the orders on screen, after the status chips, search and column filters.
  const shown = useMemo(() => {
    const t = { orders: 0, value: 0, fill: 0 };
    dealers.forEach((d) =>
      d.orders.forEach((o) => {
        t.orders += 1;
        t.value += o.value || 0;
        t.fill += o.fill_value || 0;
      })
    );
    return t;
  }, [dealers]);

  // Hold or release one order, then work the stock out again.
  const hold = (o, on) => {
    setHolding(o.order_id);
    setError('');
    setOrderHold(o.order_id, on)
      .then(load)
      .catch((e) => setError(errMsg(e, 'Could not change the hold.')))
      .finally(() => setHolding(''));
  };

  const toggle = (k) => setShow((s) => (s.includes(k) ? s.filter((x) => x !== k) : [...s, k]));
  const counts = report?.counts || {};
  const COLS = 8;

  return (
    <Box>
      <Typography variant="h3" gutterBottom>
        Order Fulfilment
      </Typography>
      <Typography variant="body2" color="textSecondary" sx={{ mb: 2 }}>
        Which open DMS orders (placed, accepted or part fulfilled) today&apos;s stock can fill, dealer by dealer. Oldest
        order first: an order whose every item is in stock takes that stock, and later orders are checked against what
        is left. Upload the inventory and orders below, the inventory first thing in the day.
      </Typography>

      <Paper variant="outlined" sx={{ px: 2, mb: 2, borderRadius: 2 }}>
        <UploadRow def={INVENTORY_FEED} statuses={invStatus} onUploaded={load} />
        <UploadRow def={ORDERS_FEED} statuses={feedStatuses(ordStatus, ORDERS_FEED)} onUploaded={load} />
        <UploadRow def={RETURNS_FEED_DEF} statuses={feedStatuses(ordStatus, RETURNS_FEED_DEF)} onUploaded={load} />
      </Paper>

      {error && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {error}
        </Alert>
      )}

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
          {report && (
            <Typography variant="body2" sx={{ ml: 1 }}>
              <b>{shown.orders}</b> order{shown.orders === 1 ? '' : 's'} · Order Amount <b>{money(shown.value)}</b> · Fulfillable{' '}
              <b>{money(shown.fill)}</b> · Not fulfillable <b>{money(shown.value - shown.fill)}</b>
            </Typography>
          )}
          <TextField
            size="small"
            label="Search dealer or order no."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            sx={{ ml: 'auto', minWidth: 240 }}
          />
        </Box>

        {loading ? (
          <Box py={4} textAlign="center">
            <CircularProgress size={24} />
          </Box>
        ) : (
          <TableContainer sx={{ maxHeight: '68vh' }}>
            <Table size="small" stickyHeader>
              <TableHead>
                <TableRow>
                  {COLUMNS.map((c) => (
                    <TableCell key={c.key} align={c.right ? 'right' : 'left'} sx={{ fontWeight: 600, bgcolor: '#fff', pb: 0.5 }}>
                      {c.label}
                    </TableCell>
                  ))}
                  <TableCell sx={{ bgcolor: '#fff' }} />
                </TableRow>
                <TableRow>
                  {COLUMNS.map((c) => (
                    <TableCell key={c.key} sx={{ bgcolor: '#fff', top: 37, pt: 0 }}>
                      <TextField
                        size="small"
                        variant="standard"
                        placeholder="Search"
                        value={filters[c.key] || ''}
                        onChange={(e) => setFilters((f) => ({ ...f, [c.key]: e.target.value }))}
                        inputProps={{ 'aria-label': `Search ${c.label}`, style: { fontSize: '0.8rem', textAlign: c.right ? 'right' : 'left' } }}
                        fullWidth
                      />
                    </TableCell>
                  ))}
                  <TableCell sx={{ bgcolor: '#fff', top: 37, pt: 0 }}>
                    {Object.values(filters).some(Boolean) && (
                      <Chip size="small" label="Clear" onClick={() => setFilters({})} />
                    )}
                  </TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {dealers.map((d) => (
                  <Fragment key={d.outlet_id}>
                    <TableRow sx={{ bgcolor: '#f4f6f8' }}>
                      <TableCell colSpan={COLS}>
                        <Box display="flex" gap={1.5} alignItems="baseline" flexWrap="wrap">
                          <Typography variant="subtitle1" sx={{ fontWeight: 700 }}>
                            {d.outlet_name}
                          </Typography>
                          <Typography variant="body2" color="textSecondary">
                            {d.district}
                          </Typography>
                        </Box>
                      </TableCell>
                    </TableRow>
                    {d.orders.map((o) => {
                      const st = STATUS[o.status];
                      const isOpen = open[o.order_id];
                      return (
                        <Fragment key={o.order_id}>
                          <TableRow hover sx={{ cursor: 'pointer' }} onClick={() => setOpen((x) => ({ ...x, [o.order_id]: !x[o.order_id] }))}>
                            <TableCell sx={{ fontWeight: 600 }}>
                              <Box display="flex" alignItems="center" gap={0.5}>
                                {isOpen ? <IconChevronDown size={14} /> : <IconChevronRight size={14} />}
                                {o.order_id}
                              </Box>
                            </TableCell>
                            <TableCell>{dateLabel(o.order_date)}</TableCell>
                            <TableCell>{DMS_STATE[o.order_state] || o.order_state}</TableCell>
                            <TableCell align="right">
                              {o.lines_full} of {o.line_count}
                            </TableCell>
                            <TableCell align="right">{money(o.value)}</TableCell>
                            <TableCell align="right">{money(o.fill_value)}</TableCell>
                            <TableCell>
                              <Chip size="small" label={st.label} color={st.color} title={o.hold ? heldLabel(o.hold) : st.hint} />
                            </TableCell>
                            <TableCell align="right" onClick={(e) => e.stopPropagation()}>
                              <Button
                                size="small"
                                variant={o.hold ? 'contained' : 'outlined'}
                                color={o.hold ? 'secondary' : 'primary'}
                                disabled={holding === o.order_id}
                                onClick={() => hold(o, !o.hold)}
                                title={o.hold ? `${heldLabel(o.hold)} — release it to give it stock again` : 'Put on hold: it takes no stock, so other orders can use it'}
                                sx={{ whiteSpace: 'nowrap', minWidth: 76 }}
                              >
                                {holding === o.order_id ? <CircularProgress size={14} /> : o.hold ? 'Release' : 'Hold'}
                              </Button>
                            </TableCell>
                          </TableRow>
                          {isOpen && (
                            <TableRow>
                              <TableCell colSpan={COLS} sx={{ bgcolor: '#fafbfc', py: 1 }}>
                                <Table size="small">
                                  <TableHead>
                                    <TableRow>
                                      {['SKU', 'Product', 'Qty', 'In stock', 'Short'].map((h, i) => (
                                        <TableCell key={h} align={i >= 2 ? 'right' : 'left'} sx={{ fontWeight: 600 }}>
                                          {h}
                                        </TableCell>
                                      ))}
                                    </TableRow>
                                  </TableHead>
                                  <TableBody>
                                    {o.lines.map((l) => (
                                      <TableRow key={l.sku_code}>
                                        <TableCell sx={{ fontFamily: 'monospace' }}>{l.sku_code}</TableCell>
                                        <TableCell sx={{ color: 'text.secondary' }}>{l.sku_name}</TableCell>
                                        <TableCell align="right">{qf.format(l.need)}</TableCell>
                                        <TableCell align="right">{qf.format(l.fill)}</TableCell>
                                        <TableCell align="right" sx={{ color: l.short ? 'error.main' : undefined, fontWeight: l.short ? 600 : 400 }}>
                                          {l.short ? qf.format(l.short) : '—'}
                                        </TableCell>
                                      </TableRow>
                                    ))}
                                  </TableBody>
                                </Table>
                              </TableCell>
                            </TableRow>
                          )}
                        </Fragment>
                      );
                    })}
                  </Fragment>
                ))}
                {!dealers.length && (
                  <TableRow>
                    <TableCell colSpan={COLS} sx={{ color: 'text.secondary' }}>
                      {report && Object.values(counts).some(Boolean)
                        ? 'No order matches.'
                        : 'No open orders yet — upload the Order vs Fulfilment report above.'}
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

export default OrderFulfilment;
