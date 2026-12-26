// SKU Location (its own tile on Home) — where each product is kept (its bin), with stock
// and case size.
//
// Bins and case sizes come from the stock sheet uploaded on Download DMS Input (its
// location and pack columns); the picklist prints the same bins. Stock is the DMS
// Inventory Report uploaded on TAT Check, shown with that upload's time. Read only: the whole list loads once and is searched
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

const SkuLocations = () => {
  const [items, setItems] = useState([]);
  const [stockUploadedOn, setStockUploadedOn] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [search, setSearch] = useState('');
  const [missingOnly, setMissingOnly] = useState(false);
  const [inStockOnly, setInStockOnly] = useState(false);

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
      return words.every((w) => text.includes(w));
    });
  }, [items, search, missingOnly, inStockOnly]);

  return (
    <MainCard title="SKU Location">
      <Typography variant="body2" color="textSecondary" sx={{ mb: 2 }}>
        Where each product is kept. Bins and case sizes come from the stock sheet uploaded on Download DMS Input, and the picklist prints
        the same bins. {items.length > 0 && `${located} of ${items.length} products have a bin.`}
      </Typography>
      <Typography variant="body2" sx={{ mb: 2, fontWeight: 500 }}>
        Stock: DMS Inventory Report uploaded on TAT Check
        {stockUploadedOn ? ` — ${fmtUploaded(stockUploadedOn)}` : ' — not uploaded yet'}
      </Typography>

      <Box display="flex" gap={2} alignItems="center" flexWrap="wrap" mb={2}>
        <TextField
          size="small"
          label="Search code, name or bin"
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
                <TableCell>Bin</TableCell>
                <TableCell>Code</TableCell>
                <TableCell>Name</TableCell>
                <TableCell align="right">Stock</TableCell>
                <TableCell align="right">Per case</TableCell>
                <TableCell>Bin updated</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {shown.map((x) => (
                <TableRow key={`${x.code}-${x.warehouse || ''}`} hover>
                  <TableCell sx={{ fontWeight: 600, whiteSpace: 'nowrap' }}>
                    {x.bin_location || (
                      <Typography variant="body2" component="span" sx={{ color: '#b91c1c' }}>
                        No location
                      </Typography>
                    )}
                  </TableCell>
                  <TableCell sx={{ whiteSpace: 'nowrap' }}>{x.code}</TableCell>
                  <TableCell>{x.name || '—'}</TableCell>
                  <TableCell align="right">{fmtNum(x.stock)}</TableCell>
                  <TableCell align="right">{fmtNum(x.units_per_case)}</TableCell>
                  <TableCell sx={{ whiteSpace: 'nowrap' }}>{x.bin_location ? fmtDate(x.location_updated) : '—'}</TableCell>
                </TableRow>
              ))}
              {shown.length === 0 && (
                <TableRow>
                  <TableCell colSpan={6} align="center" sx={{ py: 4, color: 'text.secondary' }}>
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
