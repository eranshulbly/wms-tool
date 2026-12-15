// One dealer's SD % set by hand, per product (Admin → Dealer Discounts → Product SD %).
// Used instead of the product's own SD % (the scheme file) on that dealer's invoices in
// Upload Orders — higher or lower; removing one puts the product's own SD % back.

import React, { useEffect, useState } from 'react';
import {
  Alert,
  Autocomplete,
  Box,
  Button,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  IconButton,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Tooltip,
  Typography
} from '@material-ui/core';
import { IconTrash } from '@tabler/icons';

import { getDealerSd, saveDealerSd, searchDiscountProducts } from '../../../services/dealerDiscountService';

const fmt = (v) => (v == null ? '—' : `${Number(v).toLocaleString('en-IN', { maximumFractionDigits: 2 })}%`);
const optionLabel = (o) => (typeof o === 'string' ? o : o.product_code);

const parsePct = (text) => {
  const t = String(text ?? '').trim().replace(/%$/, '').trim();
  if (!t) return { error: 'Enter the SD %' };
  const n = Number(t);
  if (!Number.isFinite(n) || n < 0 || n > 100) return { error: 'Enter a % between 0 and 100' };
  return { value: Math.round(n * 100) / 100 };
};

const DealerSdDialog = ({ dealer, onClose, onChanged }) => {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const [q, setQ] = useState('');
  const [options, setOptions] = useState([]);
  const [picked, setPicked] = useState(null);
  const [pct, setPct] = useState('');
  const [edits, setEdits] = useState({});

  useEffect(() => {
    let live = true;
    setLoading(true);
    getDealerSd(dealer.outlet_id)
      .then((d) => live && setRows(d.products || []))
      .catch((e) => live && setError(e?.response?.data?.msg || 'Could not load.'))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [dealer.outlet_id]);

  useEffect(() => {
    const term = q.trim();
    if (!term || (picked && term === picked.product_code)) {
      if (!term) setOptions([]);
      return undefined;
    }
    let stale = false;
    const t = setTimeout(() => {
      searchDiscountProducts(term)
        .then((d) => !stale && setOptions(d.products || []))
        .catch(() => !stale && setOptions([]));
    }, 250);
    return () => {
      stale = true;
      clearTimeout(t);
    };
  }, [q, picked]);

  const save = async (code, value) => {
    setBusy(true);
    setError('');
    try {
      const d = await saveDealerSd(dealer.outlet_id, code, value);
      setRows(d.products || []);
      onChanged((d.products || []).length);
      return true;
    } catch (e) {
      setError(e?.response?.data?.msg || 'Could not save.');
      return false;
    } finally {
      setBusy(false);
    }
  };

  const add = async () => {
    if (!picked) {
      setError('Choose a product from the list.');
      return;
    }
    const p = parsePct(pct);
    if (p.error) {
      setError(p.error);
      return;
    }
    if (await save(picked.product_code, p.value)) {
      setPicked(null);
      setQ('');
      setPct('');
      setOptions([]);
    }
  };

  const commitEdit = async (row) => {
    const text = edits[row.product_code];
    if (text === undefined) return;
    const p = parsePct(text);
    if (p.error) {
      setError(p.error);
      return;
    }
    if (p.value !== row.sd_pct) await save(row.product_code, p.value);
    setEdits((e) => {
      const n = { ...e };
      delete n[row.product_code];
      return n;
    });
  };

  return (
    <Dialog open onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>Product SD % — {dealer.name}</DialogTitle>
      <DialogContent dividers>
        <Typography variant="body2" color="textSecondary" sx={{ mb: 2 }}>
          An SD % set here is used for this dealer instead of the product&apos;s own SD %, on every invoice uploaded for
          them. Remove it to go back to the product&apos;s own.
        </Typography>

        <Box display="flex" gap={1} alignItems="flex-start" mb={2}>
          <Autocomplete
            sx={{ flex: 1 }}
            size="small"
            options={options}
            filterOptions={(x) => x}
            getOptionLabel={optionLabel}
            value={picked}
            inputValue={q}
            onInputChange={(_, v) => setQ(v)}
            onChange={(_, v) => setPicked(v && typeof v !== 'string' ? v : null)}
            isOptionEqualToValue={(a, b) => a.product_code === b.product_code}
            renderOption={(props, o) => (
              <li {...props} key={o.product_code}>
                <Box minWidth={0}>
                  <Typography variant="body2" sx={{ fontWeight: 600 }}>
                    {o.product_code}
                    <Typography component="span" variant="caption" color="textSecondary">
                      {'  '}own SD {fmt(o.product_sd_pct)}
                    </Typography>
                  </Typography>
                  <Typography variant="caption" color="textSecondary" noWrap component="div">
                    {o.description}
                  </Typography>
                </Box>
              </li>
            )}
            renderInput={(params) => <TextField {...params} placeholder="Product code or name" />}
          />
          <TextField
            size="small"
            placeholder="SD %"
            value={pct}
            onChange={(e) => setPct(e.target.value.replace(/[^0-9.%]/g, '').slice(0, 6))}
            onKeyDown={(e) => e.key === 'Enter' && add()}
            inputProps={{ inputMode: 'decimal', style: { width: 70, textAlign: 'right' } }}
          />
          <Button variant="contained" onClick={add} disabled={busy}>
            Add
          </Button>
        </Box>
        {picked && (
          <Typography variant="caption" color="textSecondary" component="div" sx={{ mt: -1.5, mb: 2 }}>
            {picked.description} — its own SD % is {fmt(picked.product_sd_pct)}
          </Typography>
        )}

        {error && (
          <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError('')}>
            {error}
          </Alert>
        )}

        {loading ? (
          <Box display="flex" justifyContent="center" py={3}>
            <CircularProgress size={24} />
          </Box>
        ) : rows.length === 0 ? (
          <Alert severity="info">No product SD % set for this dealer — every product uses its own SD %.</Alert>
        ) : (
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Product</TableCell>
                <TableCell>Description</TableCell>
                <TableCell align="right">Own SD %</TableCell>
                <TableCell align="right">This dealer&apos;s SD %</TableCell>
                <TableCell />
              </TableRow>
            </TableHead>
            <TableBody>
              {rows.map((r) => (
                <TableRow key={r.product_code}>
                  <TableCell sx={{ fontWeight: 600 }}>{r.product_code}</TableCell>
                  <TableCell>{r.description || '—'}</TableCell>
                  <TableCell align="right">{fmt(r.product_sd_pct)}</TableCell>
                  <TableCell align="right">
                    <TextField
                      size="small"
                      value={edits[r.product_code] ?? String(r.sd_pct)}
                      onChange={(e) =>
                        setEdits((x) => ({ ...x, [r.product_code]: e.target.value.replace(/[^0-9.%]/g, '').slice(0, 6) }))
                      }
                      onBlur={() => commitEdit(r)}
                      onKeyDown={(e) => e.key === 'Enter' && e.target.blur()}
                      disabled={busy}
                      inputProps={{ inputMode: 'decimal', style: { width: 56, textAlign: 'right' } }}
                      InputProps={{ endAdornment: <Typography variant="caption">%</Typography> }}
                    />
                  </TableCell>
                  <TableCell align="right">
                    <Tooltip title="Remove — the product's own SD % applies again">
                      <span>
                        <IconButton size="small" disabled={busy} onClick={() => save(r.product_code, null)}>
                          <IconTrash size={16} />
                        </IconButton>
                      </span>
                    </Tooltip>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Close</Button>
      </DialogActions>
    </Dialog>
  );
};

export default DealerSdDialog;
