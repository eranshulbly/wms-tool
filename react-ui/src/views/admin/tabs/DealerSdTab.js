// Admin → Dealer Discounts → Dealer SD %: the SD % set by hand for a dealer on a product,
// used instead of the product's own SD % (the scheme file) on that dealer's invoices in
// Upload Orders — higher or lower; removing one puts the product's own SD % back.
//
// One list of every dealer x product set, searchable per column, with an add bar on top:
// a dealer, then one SD % on
//   products      picked one by one,
//   scheme group  every product of a scheme group (SG1, ...), ticked in a preview — each
//                 saved as a row of its own,
//   all products  one row ('*') for every product without a row of its own, products
//                 added later included.

import React, { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Autocomplete,
  Box,
  Button,
  Checkbox,
  CircularProgress,
  IconButton,
  MenuItem,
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
  ALL_PRODUCTS,
  addDealerSd,
  getAllDealerSd,
  getSchemeGroupProducts,
  getSchemeGroups,
  searchDiscountProducts,
  setDealerSd
} from '../../../services/dealerDiscountService';

const fmt = (v) => (v == null ? '—' : `${Number(v).toLocaleString('en-IN', { maximumFractionDigits: 2 })}%`);
const productLabel = (o) => (typeof o === 'string' ? o : o.product_code);
const groupLabel = (g) => (g ? `${g.scheme_no} — ${g.name}` : '');
const dealerLabel = (d) => (d ? `${d.name}${d.city ? ` — ${d.city}` : ''}` : '');
const errMsg = (e, fallback) => e?.response?.data?.msg || fallback;

const parsePct = (text) => {
  const t = String(text ?? '')
    .trim()
    .replace(/%$/, '')
    .trim();
  if (!t) return { error: 'Enter the SD %.' };
  const n = Number(t);
  if (!Number.isFinite(n) || n < 0 || n > 100) return { error: 'Enter an SD % between 0 and 100.' };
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
  { key: 'dealer', label: 'Dealer', text: (r) => `${r.dealer} ${r.city}` },
  { key: 'product_code', label: 'Product', text: (r) => (r.all_products ? 'All products' : r.product_code) },
  { key: 'description', label: 'Description', text: (r) => r.description },
  { key: 'product_sd_pct', label: 'Own SD %', align: 'right', text: (r) => fmt(r.product_sd_pct) },
  { key: 'sd_pct', label: "Dealer's SD %", align: 'right', text: (r) => fmt(r.sd_pct) },
  { key: 'updated', label: 'Last changed', text: (r) => `${fmtWhen(r.updated_at)} ${r.updated_by}` }
];

// The dealer's SD % in the list: edited in place, saved on Enter or leaving the box.
const SdCell = ({ row, busy, onSave }) => {
  const [text, setText] = useState(String(row.sd_pct));
  useEffect(() => setText(String(row.sd_pct)), [row.sd_pct]);
  const commit = () => {
    const p = parsePct(text);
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

const DealerSdTab = ({ dealers, notify, onCount }) => {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [filters, setFilters] = useState({});

  const [dealer, setDealer] = useState(null);
  const [products, setProducts] = useState([]);
  const [q, setQ] = useState('');
  const [options, setOptions] = useState([]);
  const [searching, setSearching] = useState(false);
  const [pct, setPct] = useState('');
  const [addError, setAddError] = useState('');

  const [mode, setMode] = useState('products'); // products | group | all
  const [groups, setGroups] = useState(null);
  const [group, setGroup] = useState(null);
  const [groupItems, setGroupItems] = useState([]);
  const [ticked, setTicked] = useState({});
  const [groupLoading, setGroupLoading] = useState(false);

  const show = useCallback(
    (list) => {
      setRows(list || []);
      onCount((list || []).length);
    },
    [onCount]
  );

  useEffect(() => {
    setLoading(true);
    getAllDealerSd()
      .then((d) => show(d.rows))
      .catch((e) => notify(errMsg(e, 'Could not load the dealer SD %.'), 'error'))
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

  // Scheme groups: loaded the first time that mode is chosen.
  useEffect(() => {
    if (mode !== 'group' || groups) return;
    getSchemeGroups()
      .then((d) => setGroups(d.groups || []))
      .catch((e) => {
        setGroups([]);
        setAddError(errMsg(e, 'Could not load the scheme groups.'));
      });
  }, [mode, groups]);

  // A group's products, all ticked.
  useEffect(() => {
    setGroupItems([]);
    setTicked({});
    if (!group) return undefined;
    let stale = false;
    setGroupLoading(true);
    getSchemeGroupProducts(group.scheme_no)
      .then((d) => {
        if (stale) return;
        const list = d.products || [];
        setGroupItems(list);
        setTicked(Object.fromEntries(list.map((x) => [x.product_code, true])));
      })
      .catch((e) => !stale && setAddError(errMsg(e, 'Could not load the products of this group.')))
      .finally(() => !stale && setGroupLoading(false));
    return () => {
      stale = true;
    };
  }, [group]);

  // What the dealer already has, to show beside each product of the preview.
  const dealerHas = {};
  if (dealer)
    rows.filter((r) => r.outlet_id === dealer.outlet_id).forEach((r) => (dealerHas[r.product_code] = r.sd_pct));
  const tickedCodes = groupItems.filter((x) => ticked[x.product_code]).map((x) => x.product_code);

  const add = async () => {
    setAddError('');
    if (!dealer) return setAddError('Choose a dealer.');
    let codes;
    if (mode === 'all') codes = [ALL_PRODUCTS];
    else if (mode === 'group') {
      if (!group) return setAddError('Choose a scheme group.');
      codes = tickedCodes;
    } else codes = products.map((x) => x.product_code);
    if (!codes.length) return setAddError('Choose at least one product.');
    const p = parsePct(pct);
    if (p.error) return setAddError(p.error);
    setBusy(true);
    try {
      const d = await addDealerSd(dealer.outlet_id, codes, p.value);
      show(d.rows);
      notify(
        mode === 'all'
          ? `SD ${fmt(p.value)} set for ${dealer.name} on all products.`
          : `SD ${fmt(p.value)} set for ${dealer.name} on ${d.saved} product${d.saved === 1 ? '' : 's'}.`
      );
      setProducts([]);
      setPct('');
      setQ('');
      setGroup(null);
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
      const d = await setDealerSd(row.outlet_id, row.product_code, value);
      show(d.rows);
      const what = row.all_products ? 'all products' : row.product_code;
      notify(
        value == null
          ? row.all_products
            ? `Removed — ${row.dealer}'s products use their own SD % again.`
            : `Removed — ${row.product_code} uses its own SD % for ${row.dealer} again.`
          : `${row.dealer}: ${what} now ${fmt(value)}.`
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
          Set a dealer&apos;s own SD % — used instead of the product&apos;s SD % on every invoice for that dealer
        </Typography>
        <Box display="flex" flexWrap="wrap" gap={1} alignItems="flex-start">
          <Autocomplete
            size="small"
            sx={{ width: 280 }}
            options={dealers}
            value={dealer}
            onChange={(_, v) => setDealer(v)}
            getOptionLabel={dealerLabel}
            isOptionEqualToValue={(a, b) => a.outlet_id === b.outlet_id}
            renderOption={(props, d) => (
              <li {...props} key={d.outlet_id}>
                {dealerLabel(d)}
              </li>
            )}
            renderInput={(params) => <TextField {...params} placeholder="Dealer" />}
          />
          <TextField select size="small" value={mode} onChange={(e) => setMode(e.target.value)} sx={{ width: 170 }}>
            <MenuItem value="products">Chosen products</MenuItem>
            <MenuItem value="group">A scheme group</MenuItem>
            <MenuItem value="all">All products</MenuItem>
          </TextField>
          {mode === 'group' && (
            <Autocomplete
              size="small"
              sx={{ flex: 1, minWidth: 300 }}
              options={groups || []}
              loading={!groups}
              value={group}
              onChange={(_, v) => setGroup(v)}
              getOptionLabel={groupLabel}
              isOptionEqualToValue={(a, b) => a.scheme_no === b.scheme_no}
              renderOption={(props, g) => (
                <li {...props} key={g.scheme_no}>
                  <Box minWidth={0}>
                    <Typography variant="body2" sx={{ fontWeight: 600 }}>
                      {g.scheme_no}{' '}
                      <Typography component="span" variant="caption" color="textSecondary">
                        {g.products} product{g.products === 1 ? '' : 's'}
                        {g.category ? ` · ${g.category}` : ''}
                      </Typography>
                    </Typography>
                    <Typography variant="caption" color="textSecondary" component="div">
                      {g.name}
                    </Typography>
                  </Box>
                </li>
              )}
              renderInput={(params) => <TextField {...params} placeholder="Scheme group — type a number or name" />}
            />
          )}
          {mode === 'all' && (
            <Typography variant="body2" color="textSecondary" sx={{ flex: 1, minWidth: 300, alignSelf: 'center' }}>
              Every product this dealer has no SD % of its own for — products added later too.
            </Typography>
          )}
          {mode === 'products' && (
            <Autocomplete
              multiple
              size="small"
              sx={{ flex: 1, minWidth: 300 }}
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
              getOptionLabel={productLabel}
              isOptionEqualToValue={(a, b) => a.product_code === b.product_code}
              filterSelectedOptions
              renderOption={(props, o) => (
                <li {...props} key={o.product_code}>
                  <Box minWidth={0}>
                    <Typography variant="body2" sx={{ fontWeight: 600 }}>
                      {o.product_code}{' '}
                      <Typography component="span" variant="caption" color="textSecondary">
                        own SD {fmt(o.product_sd_pct)}
                      </Typography>
                    </Typography>
                    <Typography variant="caption" color="textSecondary" component="div" noWrap>
                      {o.description}
                    </Typography>
                  </Box>
                </li>
              )}
              renderInput={(params) => (
                <TextField
                  {...params}
                  placeholder={products.length ? 'Add another product' : 'Products — type a code or name'}
                />
              )}
            />
          )}
          <TextField
            size="small"
            placeholder="SD %"
            value={pct}
            onChange={(e) => setPct(e.target.value.replace(/[^0-9.%]/g, '').slice(0, 6))}
            onKeyDown={(e) => e.key === 'Enter' && add()}
            inputProps={{ inputMode: 'decimal', style: { width: 64, textAlign: 'right' } }}
            InputProps={{ endAdornment: <Typography variant="caption">%</Typography> }}
          />
          <Button variant="contained" onClick={add} disabled={busy}>
            {busy ? (
              <CircularProgress size={18} color="inherit" />
            ) : mode === 'group' && group ? (
              `Add ${tickedCodes.length}`
            ) : (
              'Add'
            )}
          </Button>
        </Box>
        {mode === 'group' && group && (
          <Box mt={1.5}>
            {groupLoading ? (
              <CircularProgress size={20} />
            ) : (
              <>
                <Typography variant="body2" color="textSecondary" gutterBottom>
                  {tickedCodes.length} of {groupItems.length} products of {group.scheme_no} ticked — untick any to leave
                  out.
                </Typography>
                <TableContainer sx={{ maxHeight: 300, border: 1, borderColor: 'divider', borderRadius: 1 }}>
                  <Table size="small" stickyHeader>
                    <TableHead>
                      <TableRow>
                        <TableCell padding="checkbox">
                          <Checkbox
                            size="small"
                            checked={groupItems.length > 0 && tickedCodes.length === groupItems.length}
                            indeterminate={tickedCodes.length > 0 && tickedCodes.length < groupItems.length}
                            onChange={(e) =>
                              setTicked(Object.fromEntries(groupItems.map((x) => [x.product_code, e.target.checked])))
                            }
                          />
                        </TableCell>
                        <TableCell>Product</TableCell>
                        <TableCell>Description</TableCell>
                        <TableCell align="right">Own SD %</TableCell>
                        {dealer && <TableCell align="right">Set for this dealer now</TableCell>}
                      </TableRow>
                    </TableHead>
                    <TableBody>
                      {groupItems.map((x) => (
                        <TableRow
                          key={x.product_code}
                          hover
                          onClick={() => setTicked((t) => ({ ...t, [x.product_code]: !t[x.product_code] }))}
                          sx={{ cursor: 'pointer' }}
                        >
                          <TableCell padding="checkbox">
                            <Checkbox size="small" checked={!!ticked[x.product_code]} />
                          </TableCell>
                          <TableCell sx={{ fontWeight: 600 }}>{x.product_code}</TableCell>
                          <TableCell>{x.description || '—'}</TableCell>
                          <TableCell align="right">{fmt(x.product_sd_pct)}</TableCell>
                          {dealer && <TableCell align="right">{fmt(dealerHas[x.product_code])}</TableCell>}
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </TableContainer>
              </>
            )}
          </Box>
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
        <Alert severity="info">No dealer has its own SD % yet — every product uses its own SD %. Add one above.</Alert>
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
                <TableRow key={`${r.outlet_id}|${r.product_code}`} hover>
                  <TableCell sx={{ fontWeight: 600 }}>
                    {r.dealer}
                    {r.city && (
                      <Typography variant="caption" color="textSecondary" component="div">
                        {r.city}
                      </Typography>
                    )}
                  </TableCell>
                  <TableCell sx={{ fontWeight: 600 }}>{r.all_products ? 'All products' : r.product_code}</TableCell>
                  <TableCell>{r.description || '—'}</TableCell>
                  <TableCell align="right">{fmt(r.product_sd_pct)}</TableCell>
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
                    <Tooltip
                      title={
                        r.all_products
                          ? "Remove — the dealer's products use their own SD % again"
                          : "Remove — the product's own SD % applies again"
                      }
                    >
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

export default DealerSdTab;
