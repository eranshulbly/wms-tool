// Admin → Dealer Discounts: the discounts each dealer may get on an invoice.
//
//   Discount %       from the dealer's Outlet Category (Special Discount 44, General
//                    Discount 42, other categories none), refreshed by every Outlet Master
//                    upload — or typed here for that dealer, which then stays.
//   Cash Discount %  typed here per dealer.
//   SD %             per product: the Scheme Discount to give (the scheme file) —
//                    or, for one dealer, an SD % set by hand per product (Dealer SD % tab),
//                    or per product for every dealer on one Discount % (SD % by Discount tab).
//
// Dealers are the Active outlets of the Outlet Master. Its upload here is the same one as
// on the Outstanding page — one copy, shared. Nothing here checks an order yet.

import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  CircularProgress,
  Grid,
  IconButton,
  Snackbar,
  Tab,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Tabs,
  TextField,
  Tooltip,
  Typography
} from '@material-ui/core';
import { IconArrowBackUp, IconRefresh, IconUpload } from '@tabler/icons';

import { getBeatFeedStatus, uploadBeatFeed } from '../../../services/beatOutstandingService';
import {
  getDealerDiscounts,
  saveDealerDiscount,
  getSchemeDiscounts,
  uploadSchemeDiscounts
} from '../../../services/dealerDiscountService';
import DealerSdTab from './DealerSdTab';
import SdByDiscountTab from './SdByDiscountTab';
import ProductDiscountTab from './ProductDiscountTab';
import MinQtyTab from './MinQtyTab';

const fmtWhen = (iso) => {
  if (!iso) return '—';
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? '—'
    : d.toLocaleString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
};

const fmtPct = (v) => (v == null ? '' : `${Number(v).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`);

// Typed text -> what to save: '' is "not set" (null), otherwise a number 0–100.
const parsePct = (text) => {
  const t = String(text ?? '').trim().replace(/%$/, '').trim();
  if (!t) return { value: null };
  const n = Number(t);
  if (!Number.isFinite(n) || n < 0 || n > 100) return { error: 'Enter a % between 0 and 100' };
  return { value: Math.round(n * 100) / 100 };
};

// One % cell: shows the saved value, saves on Enter or leaving the box when changed.
const PctCell = ({ value, placeholder, onSave, disabled }) => {
  const [text, setText] = useState(fmtPct(value));
  const [error, setError] = useState('');
  useEffect(() => {
    setText(fmtPct(value));
    setError('');
  }, [value]);
  const commit = () => {
    const p = parsePct(text);
    if (p.error) {
      setError(p.error);
      return;
    }
    setError('');
    const before = value == null ? null : Math.round(Number(value) * 100) / 100;
    if (p.value !== before) onSave(p.value);
  };
  return (
    <TextField
      size="small"
      value={text}
      placeholder={placeholder}
      disabled={disabled}
      error={!!error}
      title={error || ''}
      onChange={(e) => setText(e.target.value.replace(/[^0-9.%]/g, '').slice(0, 6))}
      onBlur={commit}
      onKeyDown={(e) => e.key === 'Enter' && e.target.blur()}
      inputProps={{ inputMode: 'decimal', style: { textAlign: 'right', width: 56 } }}
      InputProps={{ endAdornment: <Typography variant="caption">%</Typography> }}
    />
  );
};

// Dealers table columns: what each column's filter box matches against.
const DEALER_COLS = [
  { key: 'name', label: 'Dealer', text: (x) => x.name },
  { key: 'city', label: 'City', text: (x) => x.city },
  { key: 'sales_executive', label: 'Sales Executive', text: (x) => x.sales_executive },
  { key: 'discount_pct', label: 'Discount %', align: 'right', text: (x) => fmtPct(x.discount_pct) },
  { key: 'cash_discount_pct', label: 'Cash Discount %', align: 'right', text: (x) => fmtPct(x.cash_discount_pct) },
  {
    key: 'updated',
    label: 'Last changed',
    text: (x) => (x.updated_at ? `${fmtWhen(x.updated_at)} ${x.updated_by || ''}` : '')
  }
];

const UploadCard = ({ title, help, last, accept, busy, onFile }) => {
  const ref = useRef(null);
  return (
    <Card variant="outlined" sx={{ height: '100%' }}>
      <CardContent>
        <Typography variant="h5" gutterBottom>
          {title}
        </Typography>
        {help && (
          <Typography variant="body2" color="textSecondary" sx={{ mb: 1.5 }}>
            {help}
          </Typography>
        )}
        <Typography variant="body2" sx={{ mb: 1.5 }}>
          {last}
        </Typography>
        <input
          ref={ref}
          type="file"
          accept={accept}
          hidden
          onChange={(e) => {
            const f = e.target.files && e.target.files[0];
            e.target.value = '';
            if (f) onFile(f);
          }}
        />
        <Button
          variant="contained"
          disabled={busy}
          startIcon={busy ? <CircularProgress size={16} color="inherit" /> : <IconUpload size={18} />}
          onClick={() => ref.current && ref.current.click()}
        >
          {busy ? 'Uploading…' : 'Upload'}
        </Button>
      </CardContent>
    </Card>
  );
};

const DealerDiscounts = () => {
  const [view, setView] = useState('dealers');
  const [dealers, setDealers] = useState([]);
  const [dealersLoading, setDealersLoading] = useState(true);
  const [dealerFilters, setDealerFilters] = useState({});
  const [products, setProducts] = useState([]);
  const [schemeLast, setSchemeLast] = useState(null);
  const [productsLoading, setProductsLoading] = useState(true);
  const [productSearch, setProductSearch] = useState('');
  const [outletLast, setOutletLast] = useState(null);
  const [uploading, setUploading] = useState(null); // 'outlets' | 'scheme'
  const [savingId, setSavingId] = useState(null);
  const [dealerSdCount, setDealerSdCount] = useState(null);
  const [sdRuleCount, setSdRuleCount] = useState(null);
  const [productDiscCount, setProductDiscCount] = useState(null);
  const [minQtyCount, setMinQtyCount] = useState(null);
  const [result, setResult] = useState(null); // { severity, text, warnings }
  const [snackbar, setSnackbar] = useState({ open: false, message: '', severity: 'success' });

  // Stable, so the Dealer SD % tab can depend on it without reloading on every render.
  const notify = useCallback((message, severity = 'success') => setSnackbar({ open: true, message, severity }), []);
  const errMsg = (e, fallback) => e?.response?.data?.msg || fallback;

  const loadDealers = useCallback(async () => {
    setDealersLoading(true);
    try {
      const d = await getDealerDiscounts();
      setDealers(d.dealers || []);
    } catch (e) {
      notify(errMsg(e, 'Could not load dealers.'), 'error');
    } finally {
      setDealersLoading(false);
    }
  }, [notify]);

  const loadProducts = useCallback(async () => {
    setProductsLoading(true);
    try {
      const d = await getSchemeDiscounts();
      setProducts(d.products || []);
      setSchemeLast(d.last_upload || null);
    } catch (e) {
      notify(errMsg(e, 'Could not load scheme discounts.'), 'error');
    } finally {
      setProductsLoading(false);
    }
  }, [notify]);

  const loadOutletStatus = useCallback(async () => {
    try {
      const d = await getBeatFeedStatus();
      const f = (d.feeds || []).find((x) => x.feed === 'outlets');
      setOutletLast(f ? f.last_upload : null);
    } catch (e) {
      setOutletLast(null);
    }
  }, []);

  useEffect(() => {
    loadDealers();
    loadProducts();
    loadOutletStatus();
  }, [loadDealers, loadProducts, loadOutletStatus]);

  const uploadOutlets = async (file) => {
    setUploading('outlets');
    setResult(null);
    try {
      const d = await uploadBeatFeed('outlets', file);
      if (!d.success) throw { response: { data: d } }; // eslint-disable-line no-throw-literal
      setResult({
        severity: 'success',
        text: `Outlet Master uploaded: ${d.counts?.outlets ?? 0} Active outlets. Discount % follows each dealer's category again (dealers with a % set by hand keep theirs).`,
        warnings: d.warnings || [],
        more: (d.warning_count || 0) - (d.warnings || []).length
      });
      loadDealers();
      loadOutletStatus();
    } catch (e) {
      setResult({ severity: 'error', text: errMsg(e, 'The Outlet Master could not be uploaded.') });
    } finally {
      setUploading(null);
    }
  };

  const uploadScheme = async (file) => {
    setUploading('scheme');
    setResult(null);
    try {
      const d = await uploadSchemeDiscounts(file);
      if (!d.success) throw { response: { data: d } }; // eslint-disable-line no-throw-literal
      setResult({
        severity: 'success',
        text: `Scheme discounts uploaded: ${d.products} products, ${d.with_sd} with an SD %. The previous list is replaced.`,
        warnings: d.warnings || [],
        more: (d.warning_count || 0) - (d.warnings || []).length
      });
      loadProducts();
    } catch (e) {
      setResult({ severity: 'error', text: errMsg(e, 'The scheme file could not be uploaded.') });
    } finally {
      setUploading(null);
    }
  };

  const save = async (dealer, changes) => {
    setSavingId(dealer.outlet_id);
    try {
      const d = await saveDealerDiscount(dealer.outlet_id, changes);
      setDealers((list) => list.map((x) => (x.outlet_id === dealer.outlet_id ? d.dealer : x)));
      notify(`Saved for ${dealer.name}.`);
    } catch (e) {
      notify(errMsg(e, 'Could not save.'), 'error');
      loadDealers();
    } finally {
      setSavingId(null);
    }
  };

  const activeFilters = DEALER_COLS.map((c) => [c, (dealerFilters[c.key] || '').trim().toLowerCase()]).filter(
    ([, q]) => q
  );
  const shownDealers = activeFilters.length
    ? dealers.filter((x) => activeFilters.every(([c, q]) => String(c.text(x) || '').toLowerCase().includes(q)))
    : dealers;
  const pq = productSearch.trim().toLowerCase();
  const shownProducts = pq
    ? products.filter((x) => `${x.product_code} ${x.description}`.toLowerCase().includes(pq))
    : products;

  return (
    <Box>
      <Grid container spacing={2} sx={{ mb: 2 }}>
        <Grid item xs={12} md={6}>
          <UploadCard
            title="Outlet Master"
            last={
              outletLast
                ? `Last uploaded ${fmtWhen(outletLast.uploaded_on)} — ${outletLast.row_count} outlets`
                : 'Not uploaded yet.'
            }
            accept=".csv,.xlsx,.xls"
            busy={uploading === 'outlets'}
            onFile={uploadOutlets}
          />
        </Grid>
        <Grid item xs={12} md={6}>
          <UploadCard
            title="Scheme Discount (SD %) by product"
            last={
              schemeLast
                ? `Last uploaded ${fmtWhen(schemeLast.uploaded_on)} — ${schemeLast.products} products`
                : 'Not uploaded yet.'
            }
            accept=".xlsx,.xls,.csv"
            busy={uploading === 'scheme'}
            onFile={uploadScheme}
          />
        </Grid>
      </Grid>

      {result && (
        <Alert severity={result.severity} onClose={() => setResult(null)} sx={{ mb: 2 }}>
          {result.text}
          {result.warnings?.length > 0 && (
            <Box component="ul" sx={{ m: 0, mt: 1, pl: 2 }}>
              {result.warnings.slice(0, 10).map((w) => (
                <li key={w}>{w}</li>
              ))}
              {(result.more || 0) + Math.max(0, result.warnings.length - 10) > 0 && (
                <li>…and {(result.more || 0) + Math.max(0, result.warnings.length - 10)} more</li>
              )}
            </Box>
          )}
        </Alert>
      )}

      <Tabs value={view} onChange={(e, v) => setView(v)} sx={{ mb: 1 }}>
        <Tab value="dealers" label={`Dealers (${dealers.length})`} sx={{ textTransform: 'none' }} />
        <Tab value="products" label={`SD % by product (${products.length})`} sx={{ textTransform: 'none' }} />
        <Tab
          value="dealer-sd"
          label={dealerSdCount == null ? 'Dealer SD %' : `Dealer SD % (${dealerSdCount})`}
          sx={{ textTransform: 'none' }}
        />
        <Tab
          value="sd-by-discount"
          label={sdRuleCount == null ? 'SD % by Discount' : `SD % by Discount (${sdRuleCount})`}
          sx={{ textTransform: 'none' }}
        />
        <Tab
          value="product-discount"
          label={productDiscCount == null ? 'Product Discount %' : `Product Discount % (${productDiscCount})`}
          sx={{ textTransform: 'none' }}
        />
        <Tab
          value="min-qty"
          label={minQtyCount == null ? 'Minimum Selling Qty' : `Minimum Selling Qty (${minQtyCount})`}
          sx={{ textTransform: 'none' }}
        />
      </Tabs>

      {view === 'dealers' && (
        <>
          <Box display="flex" gap={1} alignItems="center" mb={1}>
            {activeFilters.length > 0 && (
              <>
                <Typography variant="body2" color="textSecondary">
                  {shownDealers.length} of {dealers.length} dealers
                </Typography>
                <Button size="small" onClick={() => setDealerFilters({})}>
                  Clear filters
                </Button>
              </>
            )}
            <Box flexGrow={1} />
            <Button variant="outlined" startIcon={<IconRefresh size={18} />} onClick={loadDealers} disabled={dealersLoading}>
              Refresh
            </Button>
          </Box>
          {dealersLoading ? (
            <Box display="flex" justifyContent="center" py={4}>
              <CircularProgress size={24} />
            </Box>
          ) : dealers.length === 0 ? (
            <Alert severity="info">No dealers yet — upload the Outlet Master above.</Alert>
          ) : (
            <TableContainer sx={{ maxHeight: 620 }}>
              <Table size="small" stickyHeader>
                <TableHead>
                  <TableRow>
                    {DEALER_COLS.map((c) => (
                      <TableCell key={c.key} align={c.align || 'left'} sx={{ verticalAlign: 'top' }}>
                        <Box sx={{ fontWeight: 600, mb: 0.5 }}>{c.label}</Box>
                        <TextField
                          size="small"
                          variant="standard"
                          placeholder="Search"
                          value={dealerFilters[c.key] || ''}
                          onChange={(e) => setDealerFilters((f) => ({ ...f, [c.key]: e.target.value }))}
                          inputProps={{ style: { textAlign: c.align || 'left' } }}
                          sx={{ minWidth: 80 }}
                          fullWidth
                        />
                      </TableCell>
                    ))}
                  </TableRow>
                </TableHead>
                <TableBody>
                  {shownDealers.map((x) => (
                    <TableRow key={x.outlet_id} hover>
                      <TableCell sx={{ fontWeight: 600 }}>{x.name}</TableCell>
                      <TableCell>{x.city || '—'}</TableCell>
                      <TableCell>{x.sales_executive || '—'}</TableCell>
                      <TableCell align="right">
                        <Box display="flex" alignItems="center" justifyContent="flex-end" gap={0.5}>
                          {x.discount_override && (
                            <Tooltip
                              title={`Set by hand. ${x.category_pct != null ? `Its category gives ${fmtPct(x.category_pct)}%` : 'Its category gives none'} — click to go back to that.`}
                            >
                              <span>
                                <IconButton
                                  size="small"
                                  disabled={savingId === x.outlet_id}
                                  onClick={() => save(x, { discount_pct: null })}
                                >
                                  <IconArrowBackUp size={16} />
                                </IconButton>
                              </span>
                            </Tooltip>
                          )}
                          {x.discount_override && <Chip size="small" label="by hand" color="warning" variant="outlined" />}
                          <PctCell
                            value={x.discount_pct}
                            placeholder="—"
                            disabled={savingId === x.outlet_id}
                            onSave={(v) => save(x, { discount_pct: v })}
                          />
                        </Box>
                      </TableCell>
                      <TableCell align="right">
                        <PctCell
                          value={x.cash_discount_pct}
                          placeholder="—"
                          disabled={savingId === x.outlet_id}
                          onSave={(v) => save(x, { cash_discount_pct: v })}
                        />
                      </TableCell>
                      <TableCell>
                        <Typography variant="caption" color="textSecondary">
                          {x.updated_at ? `${fmtWhen(x.updated_at)}${x.updated_by ? ` · ${x.updated_by}` : ''}` : '—'}
                        </Typography>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          )}
        </>
      )}

      {view === 'products' && (
        <>
          <Box display="flex" gap={1} alignItems="center" mb={1}>
            <TextField
              size="small"
              placeholder="Search product code or description"
              value={productSearch}
              onChange={(e) => setProductSearch(e.target.value)}
              sx={{ minWidth: 320 }}
            />
          </Box>
          {productsLoading ? (
            <Box display="flex" justifyContent="center" py={4}>
              <CircularProgress size={24} />
            </Box>
          ) : products.length === 0 ? (
            <Alert severity="info">No scheme discounts yet — upload the scheme file above.</Alert>
          ) : (
            <TableContainer sx={{ maxHeight: 620 }}>
              <Table size="small" stickyHeader>
                <TableHead>
                  <TableRow>
                    <TableCell>Product Code</TableCell>
                    <TableCell>Description</TableCell>
                    <TableCell align="right">Max SD %</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {shownProducts.map((p) => (
                    <TableRow key={p.product_code} hover>
                      <TableCell sx={{ fontWeight: 600 }}>{p.product_code}</TableCell>
                      <TableCell>{p.description || '—'}</TableCell>
                      <TableCell align="right">{fmtPct(p.sd_pct)}%</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          )}
        </>
      )}

      {view === 'dealer-sd' && <DealerSdTab dealers={dealers} notify={notify} onCount={setDealerSdCount} />}
      {view === 'sd-by-discount' && <SdByDiscountTab dealers={dealers} notify={notify} onCount={setSdRuleCount} />}
      {view === 'product-discount' && <ProductDiscountTab notify={notify} onCount={setProductDiscCount} />}
      {view === 'min-qty' && <MinQtyTab notify={notify} onCount={setMinQtyCount} />}

      <Snackbar
        open={snackbar.open}
        autoHideDuration={4000}
        onClose={() => setSnackbar((s) => ({ ...s, open: false }))}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}
      >
        <Alert onClose={() => setSnackbar((s) => ({ ...s, open: false }))} severity={snackbar.severity}>
          {snackbar.message}
        </Alert>
      </Snackbar>
    </Box>
  );
};

export default DealerDiscounts;
