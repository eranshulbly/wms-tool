// Admin → Minimum Selling Qty (views/admin/MinQtyPage.js): products sold only in whole boxes (e.g.
// screws: 2 packets of 300 = 600 a box). Upload Orders refuses a tax invoice with a line of
// such a product that is not a multiple of it, and says the quantity to bill (the next
// multiple up) — api/modules/sales/dealer_discounts/check.py.
//
// An add bar (products, the quantity) and one list, searchable per column, the quantity
// edited in place.

import React, { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Autocomplete,
  Box,
  Button,
  CircularProgress,
  IconButton,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Tooltip,
  Typography
} from '@material-ui/core';
import { IconTrash } from '@tabler/icons';

import {
  addProductMinQtys,
  getProductMinQtys,
  searchDiscountProducts,
  setProductMinQty
} from '../../../services/dealerDiscountService';

const fmt = (v) => (v == null ? '—' : `${Number(v).toLocaleString('en-IN', { maximumFractionDigits: 2 })}%`);
const fmtQty = (v) => (v == null ? '—' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: 3 }));
const errMsg = (e, fallback) => e?.response?.data?.msg || fallback;

const parseQty = (text) => {
  const t = String(text ?? '')
    .replace(/,/g, '')
    .trim();
  if (!t) return { error: 'Enter the Minimum Selling Qty.' };
  const n = Number(t);
  if (!Number.isFinite(n) || n <= 0) return { error: 'Enter a Minimum Selling Qty more than 0, e.g. 600.' };
  return { value: Math.round(n * 1000) / 1000 };
};

const fmtWhen = (iso) => {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? ''
    : d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
};

const COLS = [
  { key: 'product_code', label: 'Product', text: (r) => r.product_code },
  { key: 'description', label: 'Description', text: (r) => r.description },
  { key: 'min_qty', label: 'Minimum Selling Qty', align: 'right', text: (r) => fmtQty(r.min_qty) },
  { key: 'updated', label: 'Last changed', text: (r) => `${fmtWhen(r.updated_at)} ${r.updated_by}` }
];

const qtyInput = (value, onChange, placeholder, onEnter) => (
  <TextField
    size="small"
    placeholder={placeholder}
    value={value}
    onChange={(e) => onChange(e.target.value.replace(/[^0-9.,]/g, '').slice(0, 12))}
    onKeyDown={(e) => e.key === 'Enter' && onEnter && onEnter()}
    inputProps={{ inputMode: 'decimal', style: { width: 90, textAlign: 'right' } }}
  />
);

// The quantity in the list: edited in place, saved on Enter or leaving the box.
const QtyCell = ({ row, busy, onSave }) => {
  const [text, setText] = useState(String(row.min_qty));
  useEffect(() => setText(String(row.min_qty)), [row.min_qty]);
  const commit = () => {
    const p = parseQty(text);
    if (p.error) {
      setText(String(row.min_qty));
      return;
    }
    if (p.value !== row.min_qty) onSave(p.value);
  };
  return (
    <TextField
      size="small"
      value={text}
      disabled={busy}
      onChange={(e) => setText(e.target.value.replace(/[^0-9.,]/g, '').slice(0, 12))}
      onBlur={commit}
      onKeyDown={(e) => e.key === 'Enter' && e.target.blur()}
      inputProps={{ inputMode: 'decimal', style: { width: 80, textAlign: 'right' } }}
    />
  );
};

const MinQtyTab = ({ notify, onCount }) => {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [filters, setFilters] = useState({});

  const [products, setProducts] = useState([]);
  const [q, setQ] = useState('');
  const [options, setOptions] = useState([]);
  const [searching, setSearching] = useState(false);
  const [qty, setQty] = useState('');
  const [addError, setAddError] = useState('');

  const show = useCallback(
    (list) => {
      setRows(list || []);
      onCount((list || []).length);
    },
    [onCount]
  );

  useEffect(() => {
    setLoading(true);
    getProductMinQtys()
      .then((d) => show(d.rows))
      .catch((e) => notify(errMsg(e, 'Could not load the Minimum Selling Qty.'), 'error'))
      .finally(() => setLoading(false));
  }, [show, notify]);

  // Product suggestions as they type (debounced).
  useEffect(() => {
    const term = q.trim();
    if (!term) {
      setOptions([]);
      return undefined;
    }
    let stale = false;
    setSearching(true);
    const t = setTimeout(() => {
      searchDiscountProducts(term)
        .then((d) => !stale && setOptions(d.products || []))
        .catch(() => !stale && setOptions([]))
        .finally(() => !stale && setSearching(false));
    }, 250);
    return () => {
      stale = true;
      clearTimeout(t);
    };
  }, [q]);

  const add = async () => {
    setAddError('');
    const codes = products.map((x) => x.product_code);
    if (!codes.length) return setAddError('Choose at least one product.');
    const d = parseQty(qty);
    if (d.error) return setAddError(d.error);
    setBusy(true);
    try {
      const res = await addProductMinQtys(codes, d.value);
      show(res.rows);
      notify(`${res.saved} product${res.saved === 1 ? '' : 's'} now billed only in multiples of ${fmtQty(d.value)}.`);
      setProducts([]);
      setQty('');
    } catch (e) {
      setAddError(errMsg(e, 'Could not save.'));
    } finally {
      setBusy(false);
    }
    return undefined;
  };

  const change = async (row, value) => {
    setBusy(true);
    try {
      const d = await setProductMinQty(row.product_code, value);
      show(d.rows);
      notify(
        value == null
          ? `Removed — ${row.product_code} may be billed in any quantity again.`
          : `${row.product_code}: now billed only in multiples of ${fmtQty(value)}.`
      );
    } catch (e) {
      notify(errMsg(e, 'Could not save.'), 'error');
    } finally {
      setBusy(false);
    }
  };

  const active = COLS.map((c) => [c, (filters[c.key] || '').trim().toLowerCase()]).filter(([, f]) => f);
  const shown = active.length
    ? rows.filter((r) =>
        active.every(([c, f]) =>
          String(c.text(r) || '')
            .toLowerCase()
            .includes(f)
        )
      )
    : rows;

  return (
    <Box>
      <Paper variant="outlined" sx={{ p: 2, mb: 2 }}>
        <Typography variant="subtitle2" gutterBottom>
          Sell these products only in whole boxes: every invoice line must be a multiple of this quantity, in the
          invoice&apos;s own unit (e.g. 600 for screws in boxes of 2 packets of 300). Upload Orders refuses an invoice that is
          not, and says the quantity to bill — the next multiple up (500 → 600).
        </Typography>
        <Box display="flex" flexWrap="wrap" gap={1} alignItems="flex-start">
          <Autocomplete
            multiple
            size="small"
            sx={{ flex: 1, minWidth: 320 }}
            options={options}
            loading={searching}
            filterOptions={(x) => x}
            value={products}
            onChange={(_, v) => setProducts(v.filter((x) => typeof x !== 'string'))}
            inputValue={q}
            onInputChange={(_, v, reason) => reason !== 'reset' && setQ(v)}
            getOptionLabel={(o) => (typeof o === 'string' ? o : o.product_code)}
            isOptionEqualToValue={(a, b) => a.product_code === b.product_code}
            filterSelectedOptions
            renderOption={(props, o) => (
              <li {...props} key={o.product_code}>
                <Box minWidth={0}>
                  <Typography variant="body2" sx={{ fontWeight: 600 }}>
                    {o.product_code}{' '}
                    <Typography component="span" variant="caption" color="textSecondary">
                      scheme SD {fmt(o.product_sd_pct)}
                    </Typography>
                  </Typography>
                  <Typography variant="caption" color="textSecondary" component="div" noWrap>
                    {o.description}
                  </Typography>
                </Box>
              </li>
            )}
            renderInput={(params) => (
              <TextField {...params} placeholder={products.length ? 'Add another product' : 'Products — type a code or name'} />
            )}
          />
          <Typography variant="body2" sx={{ alignSelf: 'center' }}>
            Minimum Selling Qty
          </Typography>
          {qtyInput(qty, setQty, 'e.g. 600', add)}
          <Button variant="contained" onClick={add} disabled={busy}>
            {busy ? <CircularProgress size={18} color="inherit" /> : 'Add'}
          </Button>
        </Box>
        {addError && (
          <Alert severity="error" sx={{ mt: 1 }} onClose={() => setAddError('')}>
            {addError}
          </Alert>
        )}
      </Paper>

      <Box display="flex" alignItems="center" gap={1} mb={1} minHeight={30}>
        {active.length > 0 && (
          <>
            <Typography variant="body2" color="textSecondary">
              {shown.length} of {rows.length}
            </Typography>
            <Button size="small" onClick={() => setFilters({})}>
              Clear filters
            </Button>
          </>
        )}
      </Box>

      {loading ? (
        <Box display="flex" justifyContent="center" py={4}>
          <CircularProgress size={24} />
        </Box>
      ) : rows.length === 0 ? (
        <Alert severity="info">No product has a Minimum Selling Qty yet — any quantity may be billed. Add some above.</Alert>
      ) : (
        <TableContainer sx={{ maxHeight: 620 }}>
          <Table size="small" stickyHeader>
            <TableHead>
              <TableRow>
                {COLS.map((c) => (
                  <TableCell key={c.key} align={c.align || 'left'} sx={{ verticalAlign: 'top' }}>
                    <Box sx={{ fontWeight: 600, mb: 0.5 }}>{c.label}</Box>
                    <TextField
                      size="small"
                      variant="standard"
                      placeholder="Search"
                      value={filters[c.key] || ''}
                      onChange={(e) => setFilters((f) => ({ ...f, [c.key]: e.target.value }))}
                      inputProps={{ style: { textAlign: c.align || 'left' } }}
                      sx={{ minWidth: 70 }}
                      fullWidth
                    />
                  </TableCell>
                ))}
                <TableCell />
              </TableRow>
            </TableHead>
            <TableBody>
              {shown.map((r) => (
                <TableRow key={r.product_code} hover>
                  <TableCell sx={{ fontWeight: 600 }}>{r.product_code}</TableCell>
                  <TableCell>{r.description || '—'}</TableCell>
                  <TableCell align="right">
                    <QtyCell row={r} busy={busy} onSave={(v) => change(r, v)} />
                  </TableCell>
                  <TableCell>
                    <Typography variant="caption" color="textSecondary">
                      {fmtWhen(r.updated_at)}
                      {r.updated_by ? ` · ${r.updated_by}` : ''}
                    </Typography>
                  </TableCell>
                  <TableCell align="right">
                    <Tooltip title="Remove — any quantity may be billed again">
                      <span>
                        <IconButton size="small" disabled={busy} onClick={() => change(r, null)}>
                          <IconTrash size={16} />
                        </IconButton>
                      </span>
                    </Tooltip>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </Box>
  );
};

export default MinQtyTab;
