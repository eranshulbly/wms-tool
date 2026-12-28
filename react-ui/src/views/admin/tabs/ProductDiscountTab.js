// Admin → Dealer Discounts → Product Discount %: products billed at one Discount % for
// every dealer (e.g. 50.2%), used instead of the dealer's own Discount % on those lines
// of their invoices in Upload Orders.
//
// An add bar (products, the Discount %) and one list, searchable per column, the %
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
  addProductDiscounts,
  getProductDiscounts,
  searchDiscountProducts,
  setProductDiscount
} from '../../../services/dealerDiscountService';

const fmt = (v) => (v == null ? '—' : `${Number(v).toLocaleString('en-IN', { maximumFractionDigits: 2 })}%`);
const errMsg = (e, fallback) => e?.response?.data?.msg || fallback;

const parsePct = (text, what) => {
  const t = String(text ?? '')
    .trim()
    .replace(/%$/, '')
    .trim();
  if (!t) return { error: `Enter the ${what}.` };
  const n = Number(t);
  if (!Number.isFinite(n) || n < 0 || n > 100) return { error: `Enter a ${what} between 0 and 100.` };
  return { value: Math.round(n * 100) / 100 };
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
  { key: 'discount_pct', label: 'Discount %', align: 'right', text: (r) => fmt(r.discount_pct) },
  { key: 'updated', label: 'Last changed', text: (r) => `${fmtWhen(r.updated_at)} ${r.updated_by}` }
];

const pctInput = (value, onChange, placeholder, onEnter) => (
  <TextField
    size="small"
    placeholder={placeholder}
    value={value}
    onChange={(e) => onChange(e.target.value.replace(/[^0-9.%]/g, '').slice(0, 6))}
    onKeyDown={(e) => e.key === 'Enter' && onEnter && onEnter()}
    inputProps={{ inputMode: 'decimal', style: { width: 64, textAlign: 'right' } }}
    InputProps={{ endAdornment: <Typography variant="caption">%</Typography> }}
  />
);

// The Discount % in the list: edited in place, saved on Enter or leaving the box.
const PctCell = ({ row, busy, onSave }) => {
  const [text, setText] = useState(String(row.discount_pct));
  useEffect(() => setText(String(row.discount_pct)), [row.discount_pct]);
  const commit = () => {
    const p = parsePct(text, 'Discount %');
    if (p.error) {
      setText(String(row.discount_pct));
      return;
    }
    if (p.value !== row.discount_pct) onSave(p.value);
  };
  return (
    <TextField
      size="small"
      value={text}
      disabled={busy}
      onChange={(e) => setText(e.target.value.replace(/[^0-9.%]/g, '').slice(0, 6))}
      onBlur={commit}
      onKeyDown={(e) => e.key === 'Enter' && e.target.blur()}
      inputProps={{ inputMode: 'decimal', style: { width: 52, textAlign: 'right' } }}
      InputProps={{ endAdornment: <Typography variant="caption">%</Typography> }}
    />
  );
};

const ProductDiscountTab = ({ notify, onCount }) => {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [filters, setFilters] = useState({});

  const [products, setProducts] = useState([]);
  const [q, setQ] = useState('');
  const [options, setOptions] = useState([]);
  const [searching, setSearching] = useState(false);
  const [disc, setDisc] = useState('');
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
    getProductDiscounts()
      .then((d) => show(d.rows))
      .catch((e) => notify(errMsg(e, 'Could not load the Product Discount %.'), 'error'))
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
    const d = parsePct(disc, 'Discount %');
    if (d.error) return setAddError(d.error);
    setBusy(true);
    try {
      const res = await addProductDiscounts(codes, d.value);
      show(res.rows);
      notify(`${res.saved} product${res.saved === 1 ? '' : 's'} now billed at ${fmt(d.value)} Discount for every dealer.`);
      setProducts([]);
      setDisc('');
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
      const d = await setProductDiscount(row.product_code, value);
      show(d.rows);
      notify(
        value == null
          ? `Removed — each dealer's own Discount % applies to ${row.product_code} again.`
          : `${row.product_code}: Discount now ${fmt(value)} for every dealer.`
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
          Bill these products at one Discount % for every dealer — used instead of the dealer&apos;s own Discount % on
          those invoice lines. SD % is not changed by this.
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
            onChange={(_, v, reason) => {
              setProducts(v.filter((x) => typeof x !== 'string'));
              if (reason === 'selectOption') setQ(''); // a picked code leaves the box empty for the next search
            }}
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
            Discount
          </Typography>
          {pctInput(disc, setDisc, 'e.g. 50.2', add)}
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
        <Alert severity="info">No product has a Discount % of its own yet — every line is billed at the dealer&apos;s Discount %. Add some above.</Alert>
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
                    <PctCell row={r} busy={busy} onSave={(v) => change(r, v)} />
                  </TableCell>
                  <TableCell>
                    <Typography variant="caption" color="textSecondary">
                      {fmtWhen(r.updated_at)}
                      {r.updated_by ? ` · ${r.updated_by}` : ''}
                    </Typography>
                  </TableCell>
                  <TableCell align="right">
                    <Tooltip title="Remove — each dealer's own Discount % applies again">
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

export default ProductDiscountTab;
