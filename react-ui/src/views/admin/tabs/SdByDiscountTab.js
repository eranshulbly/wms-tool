// Admin → Dealer Discounts → SD % by Discount: per product, the SD % for every dealer on
// one Discount % (e.g. 44% dealers get 22%, 42% dealers 24%), used instead of the scheme
// file's SD % on their invoices in Upload Orders. It follows each dealer's Discount % as
// that changes. A dealer's own SD % (Dealer SD % tab) still comes first.
//
// An add bar (products, the dealer Discount %, the SD %) and one list of every rule,
// searchable per column, SD % edited in place.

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

import { addSdRules, getSdRules, searchDiscountProducts, setSdRule } from '../../../services/dealerDiscountService';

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
  { key: 'product_sd_pct', label: 'Scheme file SD %', align: 'right', text: (r) => fmt(r.product_sd_pct) },
  { key: 'discount_pct', label: 'Dealers on Discount', align: 'right', text: (r) => fmt(r.discount_pct) },
  { key: 'sd_pct', label: 'Their SD %', align: 'right', text: (r) => fmt(r.sd_pct) },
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

// The SD % in the list: edited in place, saved on Enter or leaving the box.
const SdCell = ({ row, busy, onSave }) => {
  const [text, setText] = useState(String(row.sd_pct));
  useEffect(() => setText(String(row.sd_pct)), [row.sd_pct]);
  const commit = () => {
    const p = parsePct(text, 'SD %');
    if (p.error) {
      setText(String(row.sd_pct));
      return;
    }
    if (p.value !== row.sd_pct) onSave(p.value);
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

const SdByDiscountTab = ({ dealers, notify, onCount }) => {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [filters, setFilters] = useState({});

  const [products, setProducts] = useState([]);
  const [q, setQ] = useState('');
  const [options, setOptions] = useState([]);
  const [searching, setSearching] = useState(false);
  const [disc, setDisc] = useState('');
  const [pct, setPct] = useState('');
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
    getSdRules()
      .then((d) => show(d.rows))
      .catch((e) => notify(errMsg(e, 'Could not load the SD % by Discount.'), 'error'))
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

  // How many dealers are on each Discount %, for the hint beside the box.
  const onDisc = {};
  (dealers || []).forEach((d) => {
    if (d.discount_pct != null) onDisc[d.discount_pct] = (onDisc[d.discount_pct] || 0) + 1;
  });
  const discHint = Object.keys(onDisc)
    .map(Number)
    .sort((a, b) => b - a)
    .map((k) => `${fmt(k)}: ${onDisc[k]} dealers`)
    .join(' · ');

  const add = async () => {
    setAddError('');
    const codes = products.map((x) => x.product_code);
    if (!codes.length) return setAddError('Choose at least one product.');
    const d = parsePct(disc, 'dealer Discount %');
    if (d.error) return setAddError(d.error);
    const p = parsePct(pct, 'SD %');
    if (p.error) return setAddError(p.error);
    setBusy(true);
    try {
      const res = await addSdRules(codes, d.value, p.value);
      show(res.rows);
      notify(`Dealers on ${fmt(d.value)} Discount now get SD ${fmt(p.value)} on ${res.saved} product${res.saved === 1 ? '' : 's'}.`);
      setDisc('');
      setPct('');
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
      const d = await setSdRule(row.product_code, row.discount_pct, value);
      show(d.rows);
      notify(
        value == null
          ? `Removed — ${fmt(row.discount_pct)} dealers get the scheme file's SD % on ${row.product_code} again.`
          : `${row.product_code}: ${fmt(row.discount_pct)} dealers now ${fmt(value)}.`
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
          Set the SD % for every dealer on one Discount % — used instead of the scheme file&apos;s SD % on their
          invoices. A dealer&apos;s own SD % (Dealer SD % tab) still comes first.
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
            Dealers on
          </Typography>
          {pctInput(disc, setDisc, 'Discount', add)}
          <Typography variant="body2" sx={{ alignSelf: 'center' }}>
            get SD
          </Typography>
          {pctInput(pct, setPct, 'SD', add)}
          <Button variant="contained" onClick={add} disabled={busy}>
            {busy ? <CircularProgress size={18} color="inherit" /> : 'Add'}
          </Button>
        </Box>
        {discHint && (
          <Typography variant="caption" color="textSecondary" component="div" sx={{ mt: 1 }}>
            Dealers by Discount % now — {discHint}
          </Typography>
        )}
        {products.length > 0 && (
          <Typography variant="caption" color="textSecondary" component="div">
            The products stay chosen after Add, so the next Discount % can be set for them straight away.
          </Typography>
        )}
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
        <Alert severity="info">No SD % set by Discount % yet — every dealer gets the scheme file&apos;s SD %. Add one above.</Alert>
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
                <TableRow key={`${r.product_code}|${r.discount_pct}`} hover>
                  <TableCell sx={{ fontWeight: 600 }}>{r.product_code}</TableCell>
                  <TableCell>{r.description || '—'}</TableCell>
                  <TableCell align="right">{fmt(r.product_sd_pct)}</TableCell>
                  <TableCell align="right" sx={{ fontWeight: 600 }}>
                    {fmt(r.discount_pct)}
                  </TableCell>
                  <TableCell align="right">
                    <SdCell row={r} busy={busy} onSave={(v) => change(r, v)} />
                  </TableCell>
                  <TableCell>
                    <Typography variant="caption" color="textSecondary">
                      {fmtWhen(r.updated_at)}
                      {r.updated_by ? ` · ${r.updated_by}` : ''}
                    </Typography>
                  </TableCell>
                  <TableCell align="right">
                    <Tooltip title="Remove — these dealers get the scheme file's SD % again">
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

export default SdByDiscountTab;
