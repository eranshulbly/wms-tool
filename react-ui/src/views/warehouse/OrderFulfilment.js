import React, { Fragment, useCallback, useEffect, useMemo, useState } from 'react';
import PropTypes from 'prop-types';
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
import { IconChevronDown, IconChevronRight, IconFileDownload } from '@tabler/icons';
import { downloadChallan, getOrderFulfilment, setOrderHold, setOrderMark } from '../../services/orderFulfilmentService';
import { readBlobError } from '../../services/orderService';
import { getDealerSalesStatus } from '../../services/dealerSalesService';
import { getFeedStatus } from '../../services/tatCheckService';
import { FEEDS, UploadRow } from '../dms-uploads/DmsFeedUpload';
import { FEED_DEF as ORDERS_FEED, feedStatuses } from '../analytics/dealerSalesFeeds';
import CreditCapChip from '../../ui-component/CreditCapChip';
import BlacklistMark from '../../ui-component/BlacklistMark';

// Order Tracking → Order Fulfilment (Ebco): which open DMS orders the stock can fill, dealer
// by dealer. Open orders come from the DMS Order vs Fulfilment report, stock from the DMS
// Inventory Report — both uploaded here (the same uploads as Sales Executive Monthly and TAT
// Check). Oldest order first: an order the stock can fill completely takes its stock, the
// next order sees what is left (api/modules/sales/order_fulfilment/rules.py). An order put
// on hold takes no stock, so what it would have taken goes to the others. An order marked
// to fulfil takes its stock before all of them and is listed apart, until DMS shows it
// billed (the next Order vs Fulfilment upload) or it is unmarked.

const INVENTORY_FEED = FEEDS.find((f) => f.feed === 'inventory');

const STATUS = {
  full: { label: 'Can fill', color: 'success', hint: 'Every item is in stock' },
  partial: { label: 'Partly', color: 'warning', hint: 'Some items are in stock, some short' },
  none: { label: 'Nothing in stock', color: 'default', hint: 'None of its items is in stock' },
  held: { label: 'On hold', color: 'secondary', hint: 'Takes no stock until released' },
  marked: { label: 'Marked to fulfil', color: 'success', hint: 'Takes its stock first, until DMS shows it billed' },
};
const DMS_STATE = { placed: 'Placed', accepted: 'Accepted', partialfulfilled: 'Part fulfilled' };

const nf = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });
const qf = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 });
const money = (v) => (v ? `₹${nf.format(v)}` : '—');
const stamp = (iso) =>
  iso ? new Date(iso).toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' }) : '';
const markedLabel = (m) => (m ? `Marked${m.marked_by ? ` by ${m.marked_by}` : ''}${m.marked_on ? `, ${stamp(m.marked_on)}` : ''}` : '');
// The dealer's outstanding (Dealer Payments, latest Tally Outstanding): in all, and what is
// unpaid more than 30 days since its bill date — red when there is any — with PDCs held.
const OutstandingLine = ({ o }) =>
  o?.dms_only ? (
    <Typography variant="body2" sx={{ mt: 0.25 }}>
      <CreditCapChip status={o.cap_status} cap={o.cap} owed={o.total} sx={{ mr: 1 }} />
      Not in Tally — blacklisted on Warning Dealers
    </Typography>
  ) : o ? (
    <Typography variant="body2" sx={{ mt: 0.25 }}>
      <CreditCapChip status={o.cap_status} cap={o.cap} owed={o.total} showWithin sx={{ mr: 1 }} />
      Total outstanding <b>{money(o.total)}</b> ·{' '}
      <Box component="span" sx={o.over_30 > 0 ? { color: 'error.main', fontWeight: 600 } : {}}>
        Above 30 days {o.over_30 > 0 ? money(o.over_30) : '₹0'}
        {o.over_30 > 0 && o.oldest_days ? ` (oldest ${o.oldest_days} days)` : ''}
      </Box>
      {o.pdcs.length > 0 && (
        <Typography component="span" variant="body2" color="textSecondary">
          {' · '}
          {o.pdcs.map((c) => `PDC dated ${dateLabel(c.cheque_date)}, ${money(c.amount)}`).join(' · ')}
        </Typography>
      )}
    </Typography>
  ) : (
    <Typography variant="body2" color="textSecondary" sx={{ mt: 0.25 }}>
      No outstanding found in Tally
    </Typography>
  );
OutstandingLine.propTypes = { o: PropTypes.object };

// The dealer's note from Admin → Warning Dealers, with who wrote it and when on hover.
const NoteLine = ({ n }) =>
  n?.note ? (
    <Typography
      variant="body2"
      title={[n.note_by && `By ${n.note_by}`, n.note_on && stamp(n.note_on)].filter(Boolean).join(', ') || undefined}
      sx={{ mt: 0.25, whiteSpace: 'pre-wrap', color: 'warning.dark' }}
    >
      <b>Note:</b> {n.note}
    </Typography>
  ) : null;
NoteLine.propTypes = { n: PropTypes.object };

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

// An order's lines: what it needs, what the stock gives it, what is short.
// `showStock`: the stock of each SKU less what the orders marked to fulfil take (at once, on
// clicking Fulfil), in place of what this order gets of it, and Short is then simply Qty less
// that stock (never below 0) — not what is left for this order once older orders take theirs.
const shortOf = (l, showStock) => (showStock ? Math.max(0, l.need - (l.in_stock ?? l.fill)) : l.short);

const LinesTable = ({ lines, fillLabel, showStock }) => (
  <Table size="small">
    <TableHead>
      <TableRow>
        {['SKU', 'Product', 'Qty', showStock ? 'Available in stock' : fillLabel, 'Short'].map((h, i) => (
          <TableCell key={h} align={i >= 2 ? 'right' : 'left'} sx={{ fontWeight: 600 }}>
            {h}
          </TableCell>
        ))}
      </TableRow>
    </TableHead>
    <TableBody>
      {lines.map((l) => {
        const short = shortOf(l, showStock);
        return (
          <TableRow key={l.sku_code}>
            <TableCell sx={{ fontFamily: 'monospace' }}>{l.sku_code}</TableCell>
            <TableCell sx={{ color: 'text.secondary' }}>{l.sku_name}</TableCell>
            <TableCell align="right">{qf.format(l.need)}</TableCell>
            <TableCell align="right">{qf.format(showStock ? l.in_stock ?? l.fill : l.fill)}</TableCell>
            <TableCell align="right" sx={{ color: short ? 'error.main' : undefined, fontWeight: short ? 600 : 400 }}>
              {short ? qf.format(short) : '—'}
            </TableCell>
          </TableRow>
        );
      })}
    </TableBody>
  </Table>
);

LinesTable.propTypes = {
  lines: PropTypes.arrayOf(PropTypes.object).isRequired,
  fillLabel: PropTypes.string.isRequired,
  showStock: PropTypes.bool,
};

LinesTable.defaultProps = { showStock: false };

const OrderFulfilment = () => {
  const [report, setReport] = useState(null);
  const [invStatus, setInvStatus] = useState([]);
  const [ordStatus, setOrdStatus] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [show, setShow] = useState(['full', 'partial', 'held']);
  const [busy, setBusy] = useState('');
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
        const hit = !term || `${d.outlet_name} ${d.district} ${d.dsr || ''}`.toLowerCase().includes(term);
        const orders = d.orders.filter(
          (o) =>
            o.status !== 'marked' &&
            show.includes(o.status) &&
            (hit || o.order_id.includes(term)) &&
            COLUMNS.every((c) => !filters[c.key] || c.text(o).toLowerCase().includes(filters[c.key].trim().toLowerCase()))
        );
        return { ...d, orders };
      })
      .filter((d) => d.orders.length);
  }, [report, show, search, filters]);

  // The orders marked to fulfil, in the order they were marked (they take stock in that order).
  const marked = useMemo(
    () =>
      (report?.dealers || [])
        .flatMap((d) => d.orders.filter((o) => o.status === 'marked').map((o) => ({ ...o, dealer: d })))
        .sort((a, b) => (a.mark?.position || 0) - (b.mark?.position || 0)),
    [report]
  );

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

  // Hold / release, or mark / unmark one order, then work the stock out again.
  const act = (o, call, failed) => {
    setBusy(o.order_id);
    setError('');
    call()
      .then(load)
      .catch((e) => setError(errMsg(e, failed)))
      .finally(() => setBusy(''));
  };
  const hold = (o, on) => act(o, () => setOrderHold(o.order_id, on), 'Could not change the hold.');
  const mark = (o, on) => act(o, () => setOrderMark(o.order_id, on), on ? 'Could not mark the order.' : 'Could not unmark the order.');
  const toggleOpen = (id) => setOpen((x) => ({ ...x, [id]: !x[id] }));

  // One dealer's fulfillable lines (all its orders) as the DMS challan's item table.
  const challan = (d) => {
    setBusy(`challan-${d.outlet_id}`);
    setError('');
    downloadChallan(d.outlet_id)
      .then(({ blob, filename }) => {
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);
      })
      .catch(async (e) => setError((await readBlobError(e)) || 'Could not make the challan.'))
      .finally(() => setBusy(''));
  };
  // A dealer has something to send when an order of it is full, partly fillable or marked.
  const canSend = (d) => d.full > 0 || d.partial > 0 || marked.some((m) => m.dealer.outlet_id === d.outlet_id);

  const toggle = (k) => setShow((s) => (s.includes(k) ? s.filter((x) => x !== k) : [...s, k]));
  const counts = report?.counts || {};
  const COLS = 8;

  return (
    <Box>
      <Typography variant="h3" gutterBottom>
        Order Fulfilment
      </Typography>
      <Typography variant="body2" color="textSecondary" sx={{ mb: 2 }}>
        Which open DMS orders (placed, accepted or part fulfilled) today&apos;s stock can fill, dealer by dealer. Orders
        you mark Fulfil take their stock first. Then oldest order first: an order whose every item is in stock takes that
        stock, and later orders are checked against what is left. Upload the inventory and orders below, the inventory first thing in the day.
      </Typography>

      <Paper variant="outlined" sx={{ px: 2, mb: 2, borderRadius: 2 }}>
        <UploadRow def={INVENTORY_FEED} statuses={invStatus} onUploaded={load} />
        <UploadRow def={ORDERS_FEED} statuses={feedStatuses(ordStatus, ORDERS_FEED)} onUploaded={load} />
      </Paper>

      {error && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {error}
        </Alert>
      )}

      {marked.length > 0 && (
        <Paper variant="outlined" sx={{ p: 2, mb: 2, borderRadius: 2, borderColor: 'success.main' }}>
          <Box display="flex" gap={1.5} alignItems="baseline" flexWrap="wrap" sx={{ mb: 1 }}>
            <Typography variant="h5">Marked to fulfil</Typography>
            <Typography variant="body2" color="textSecondary">
              {marked.length} order{marked.length === 1 ? '' : 's'} · {money(report?.marked_value)} to send. They take their stock
              first, in the order marked, until the next Order vs Fulfilment upload shows them billed.
            </Typography>
          </Box>
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  {['Dealer', 'Order', 'Date', 'Lines in stock', 'Order Amount', 'To send', 'Marked', ''].map((h, i) => (
                    <TableCell key={h || i} align={i >= 3 && i <= 5 ? 'right' : 'left'} sx={{ fontWeight: 600 }}>
                      {h}
                    </TableCell>
                  ))}
                </TableRow>
              </TableHead>
              <TableBody>
                {marked.map((o) => (
                  <Fragment key={o.order_id}>
                    <TableRow hover sx={{ cursor: 'pointer' }} onClick={() => toggleOpen(o.order_id)}>
                      <TableCell>
                        <b>{o.dealer.outlet_name}</b><BlacklistMark name={o.dealer.outlet_name} />
                        <Typography component="span" variant="body2" color="textSecondary" sx={{ ml: 1 }}>
                          {o.dealer.district}
                        </Typography>
                        {o.dealer.dsr && (
                          <Typography component="span" variant="body2" sx={{ ml: 1, fontWeight: 600 }}>
                            {o.dealer.dsr}
                          </Typography>
                        )}
                        <OutstandingLine o={o.dealer.outstanding} />
                        <NoteLine n={o.dealer.note} />
                      </TableCell>
                      <TableCell sx={{ fontWeight: 600 }}>
                        <Box display="flex" alignItems="center" gap={0.5}>
                          {open[o.order_id] ? <IconChevronDown size={14} /> : <IconChevronRight size={14} />}
                          {o.order_id}
                        </Box>
                      </TableCell>
                      <TableCell>{dateLabel(o.order_date)}</TableCell>
                      <TableCell align="right">
                        {o.lines_full} of {o.line_count}
                      </TableCell>
                      <TableCell align="right">{money(o.value)}</TableCell>
                      <TableCell align="right">{money(o.fill_value)}</TableCell>
                      <TableCell sx={{ color: 'text.secondary', whiteSpace: 'nowrap' }}>{markedLabel(o.mark)}</TableCell>
                      <TableCell align="right" onClick={(e) => e.stopPropagation()}>
                        <Button
                          size="small"
                          variant="outlined"
                          disabled={busy === o.order_id}
                          onClick={() => mark(o, false)}
                          title="Unmark: its stock goes back to the other orders"
                          sx={{ whiteSpace: 'nowrap', minWidth: 76 }}
                        >
                          {busy === o.order_id ? <CircularProgress size={14} /> : 'Unmark'}
                        </Button>
                      </TableCell>
                    </TableRow>
                    {open[o.order_id] && (
                      <TableRow>
                        <TableCell colSpan={8} sx={{ bgcolor: '#fafbfc', py: 1 }}>
                          <LinesTable lines={o.lines} fillLabel="To send" />
                        </TableCell>
                      </TableRow>
                    )}
                  </Fragment>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        </Paper>
      )}

      <Paper variant="outlined" sx={{ p: 2, borderRadius: 2 }}>
        <Box display="flex" gap={1} flexWrap="wrap" alignItems="center" sx={{ mb: 2 }}>
          {Object.entries(STATUS)
            .filter(([k]) => k !== 'marked')
            .map(([k, s]) => (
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
              {report.outstanding_as_of ? ` · Outstanding as per Tally of ${dateLabel(report.outstanding_as_of)}` : ''}
            </Typography>
          )}
          <TextField
            size="small"
            label="Search dealer, DSR or order no."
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
                            <BlacklistMark name={d.outlet_name} />
                          </Typography>
                          <Typography variant="body2" color="textSecondary">
                            {d.district}
                          </Typography>
                          {d.dsr && (
                            <Typography variant="body2" sx={{ fontWeight: 600 }}>
                              {d.dsr}
                            </Typography>
                          )}
                          {canSend(d) && (
                            <Button
                              size="small"
                              variant="outlined"
                              sx={{ ml: 'auto' }}
                              disabled={busy === `challan-${d.outlet_id}`}
                              startIcon={
                                busy === `challan-${d.outlet_id}` ? <CircularProgress size={14} /> : <IconFileDownload size={16} />
                              }
                              onClick={() => challan(d)}
                            >
                              Challan PDF
                            </Button>
                          )}
                        </Box>
                        <OutstandingLine o={d.outstanding} />
                        <NoteLine n={d.note} />
                      </TableCell>
                    </TableRow>
                    {d.orders.map((o) => {
                      const st = STATUS[o.status];
                      const isOpen = open[o.order_id];
                      return (
                        <Fragment key={o.order_id}>
                          <TableRow hover sx={{ cursor: 'pointer' }} onClick={() => toggleOpen(o.order_id)}>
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
                              <Box display="flex" gap={1} justifyContent="flex-end">
                                {(o.status === 'full' || o.status === 'partial') && (
                                  <Button
                                    size="small"
                                    variant="contained"
                                    color="success"
                                    disabled={busy === o.order_id}
                                    onClick={() => mark(o, true)}
                                    title="Mark to fulfil: it keeps the stock it gets now, ahead of every other order, until DMS shows it billed"
                                    sx={{ whiteSpace: 'nowrap', minWidth: 76 }}
                                  >
                                    {busy === o.order_id ? <CircularProgress size={14} /> : 'Fulfil'}
                                  </Button>
                                )}
                                <Button
                                  size="small"
                                  variant={o.hold ? 'contained' : 'outlined'}
                                  color={o.hold ? 'secondary' : 'primary'}
                                  disabled={busy === o.order_id}
                                  onClick={() => hold(o, !o.hold)}
                                  title={o.hold ? `${heldLabel(o.hold)} — release it to give it stock again` : 'Put on hold: it takes no stock, so other orders can use it'}
                                  sx={{ whiteSpace: 'nowrap', minWidth: 76 }}
                                >
                                  {busy === o.order_id ? <CircularProgress size={14} /> : o.hold ? 'Release' : 'Hold'}
                                </Button>
                              </Box>
                            </TableCell>
                          </TableRow>
                          {isOpen && (
                            <TableRow>
                              <TableCell colSpan={COLS} sx={{ bgcolor: '#fafbfc', py: 1 }}>
                                <LinesTable lines={o.lines} fillLabel="In stock" showStock />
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
