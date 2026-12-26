// SKU Location (its own tile on Home) — per SKU: code, name, location (its bin), the date
// of the latest Ebco tax invoice it was on (PO Check), and qty in stock.
//
// Locations come from the stock sheet uploaded on Download DMS Input (its location
// column); the picklist prints the same bins. Stock is the DMS Inventory Report uploaded on
// TAT Check, shown with that upload's time. Read only: the whole list loads once and is searched
// here, by code, name or bin. "No location only" lists products with no bin yet — the ones
// a picker cannot find from the picklist.

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Checkbox,
  CircularProgress,
  FormControlLabel,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography
} from '@material-ui/core';
import { IconRefresh } from '@tabler/icons';

import MainCard from '../../ui-component/cards/MainCard';
import { getSkuLocations } from '../../services/orderService';
import { fmtUploaded } from '../analytics/reportFiles';

const fmtNum = (v) => (v == null ? '—' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: 3 }));
const fmtDate = (iso) =>
  iso
    ? new Date(iso).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric', timeZone: 'Asia/Kolkata' })
    : '—';
const norm = (s) => String(s || '').toLowerCase();

// The columns, and what each one's search box matches: the text as shown, so a date is
// searched as "18 Dec" and a quantity as "1,200".
const COLUMNS = [
  { key: 'code', label: 'SKU Code', text: (x) => x.code },
  { key: 'name', label: 'Name', text: (x) => x.name },
  { key: 'location', label: 'Location', text: (x) => x.bin_location || 'No location' },
  { key: 'po', label: 'Latest PO Invoice', text: (x) => fmtDate(x.last_po_invoice_date) },
  { key: 'stock', label: 'Qty in Stock', align: 'right', text: (x) => fmtNum(x.stock) }
];

const SkuLocations = () => {
  const [items, setItems] = useState([]);
  const [stockUploadedOn, setStockUploadedOn] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [search, setSearch] = useState('');
  const [missingOnly, setMissingOnly] = useState(false);
  const [inStockOnly, setInStockOnly] = useState(false);
  const [colFilters, setColFilters] = useState({});

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const data = await getSkuLocations();
      setItems(data.items || []);
      setStockUploadedOn(data.stock_uploaded_on || null);
    } catch (e) {
      setError(e?.response?.data?.msg || 'Could not load SKU locations.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const located = useMemo(() => items.filter((x) => x.bin_location).length, [items]);
  const shown = useMemo(() => {
    // Several words narrow together: "a-04 soft" finds soft-close parts in aisle A-04.
    const words = norm(search).split(/\s+/).filter(Boolean);
    return items.filter((x) => {
      if (missingOnly && x.bin_location) return false;
      if (inStockOnly && !(x.stock > 0)) return false;
      const text = `${norm(x.code)} ${norm(x.name)} ${norm(x.bin_location)}`;
      if (!words.every((w) => text.includes(w))) return false;
      return COLUMNS.every((c) => {
        const f = norm(colFilters[c.key]).trim();
        return !f || norm(c.text(x)).includes(f);
      });
    });
  }, [items, search, missingOnly, inStockOnly, colFilters]);
  const anyColFilter = Object.values(colFilters).some((v) => String(v || '').trim());

  return (
    <MainCard title="SKU Location">
      <Typography variant="body2" color="textSecondary" sx={{ mb: 2 }}>
        Where each product is kept. Locations come from the stock sheet uploaded on Download DMS Input, and the picklist prints the same
        bins. Latest PO Invoice is the latest Ebco tax invoice uploaded in PO Check with that SKU. {items.length > 0 && `${located} of ${items.length} products have a bin.`}
      </Typography>
      <Typography variant="body2" sx={{ mb: 2, fontWeight: 500 }}>
        Stock: DMS Inventory Report uploaded on TAT Check
        {stockUploadedOn ? ` — ${fmtUploaded(stockUploadedOn)}` : ' — not uploaded yet'}
      </Typography>

      <Box display="flex" gap={2} alignItems="center" flexWrap="wrap" mb={2}>
        <TextField
          size="small"
          label="Search code, name or location"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          sx={{ minWidth: 340 }}
          autoFocus
        />
        <FormControlLabel
          control={<Checkbox size="small" checked={missingOnly} onChange={(e) => setMissingOnly(e.target.checked)} />}
          label="No location only"
        />
        <FormControlLabel
          control={<Checkbox size="small" checked={inStockOnly} onChange={(e) => setInStockOnly(e.target.checked)} />}
          label="In stock only"
        />
        {anyColFilter && (
          <Button size="small" onClick={() => setColFilters({})}>
            Clear column searches
          </Button>
        )}
        <Box flexGrow={1} />
        <Typography variant="body2" color="textSecondary">
          {shown.length} shown
        </Typography>
        <Button variant="outlined" startIcon={<IconRefresh size={18} />} onClick={load} disabled={loading}>
          Refresh
        </Button>
      </Box>

      {error && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {error}
        </Alert>
      )}

      {loading ? (
        <Box display="flex" justifyContent="center" p={4}>
          <CircularProgress />
        </Box>
      ) : (
        <TableContainer sx={{ maxHeight: 640 }}>
          <Table size="small" stickyHeader>
            <TableHead>
              <TableRow>
                {COLUMNS.map((c) => (
                  <TableCell key={c.key} align={c.align || 'left'} sx={{ verticalAlign: 'top' }}>
                    <Box sx={{ fontWeight: 600, mb: 0.5 }}>{c.label}</Box>
                    <TextField
                      size="small"
                      variant="standard"
                      placeholder="Search"
                      value={colFilters[c.key] || ''}
                      onChange={(e) => setColFilters((f) => ({ ...f, [c.key]: e.target.value }))}
                      inputProps={{ style: { textAlign: c.align || 'left' } }}
                      sx={{ minWidth: 80 }}
                      fullWidth
                    />
                  </TableCell>
                ))}
              </TableRow>
            </TableHead>
            <TableBody>
              {shown.map((x) => (
                <TableRow key={`${x.code}-${x.warehouse || ''}`} hover>
                  <TableCell sx={{ whiteSpace: 'nowrap' }}>{x.code}</TableCell>
                  <TableCell>{x.name || '—'}</TableCell>
                  <TableCell sx={{ fontWeight: 600, whiteSpace: 'nowrap' }}>
                    {x.bin_location || (
                      <Typography variant="body2" component="span" sx={{ color: '#b91c1c' }}>
                        No location
                      </Typography>
                    )}
                  </TableCell>
                  <TableCell sx={{ whiteSpace: 'nowrap' }}>{fmtDate(x.last_po_invoice_date)}</TableCell>
                  <TableCell align="right">{fmtNum(x.stock)}</TableCell>
                </TableRow>
              ))}
              {shown.length === 0 && (
                <TableRow>
                  <TableCell colSpan={5} align="center" sx={{ py: 4, color: 'text.secondary' }}>
                    No product matches.
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </TableContainer>
      )}
    </MainCard>
  );
};

export default SkuLocations;
