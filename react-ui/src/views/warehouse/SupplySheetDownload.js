// Supply Sheet — By dealer (below) or By route (SupplySheetByRoute.js), switched at the top.
//
// By dealer: one sheet for the chosen invoices of one dealer.
// 1. Dealer: only dealers with IRN'd (Dispatch Ready) invoices that are on no supply sheet yet.
// 2. Invoices: that dealer's such invoices; tick the ones going on this sheet and type
//    the cases of each.
// 3. Preview (once every chosen invoice has its cases): the sheet as it will be; nothing changes.
// 4. Print: the sheet gets its number, its invoices are marked dispatched (Completed), and it
//    opens in the browser's print dialog.
// Supply Sheet Return (SupplySheetReturn.js, its own page) puts invoices not delivered back on this
// list; their cases are filled in with the cases that came back.

import React, { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Autocomplete,
  Box,
  Button,
  Card,
  CardContent,
  Checkbox,
  CircularProgress,
  Grid,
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
  Typography
} from '@material-ui/core';
import { IconEye, IconPrinter, IconRefresh } from '@tabler/icons';

import MainCard from '../../ui-component/cards/MainCard';
import { getPendingSheetDealers, getPendingSheetInvoices, makeDealerSheet } from '../../services/supplySheetService';
import { readBlobError } from '../../services/orderService';
import printPdf from '../../utils/printPdf';
import SupplySheetByRoute from './SupplySheetByRoute';

const MODE_KEY = 'supplySheetMode';

const fmtMoney = (v) => (v == null ? '—' : `₹${Number(v).toLocaleString('en-IN', { maximumFractionDigits: 0 })}`);

const fmtDate = (iso) => {
  if (!iso) return '—';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
};

const SupplySheetDownload = () => {
  // 'dealer' | 'route' — kept for the next visit
  const [mode, setMode] = useState(() => (window.localStorage.getItem(MODE_KEY) === 'route' ? 'route' : 'dealer'));
  const chooseMode = (m) => {
    setMode(m);
    window.localStorage.setItem(MODE_KEY, m);
  };
  const [dealers, setDealers] = useState([]);
  const [dealersLoading, setDealersLoading] = useState(true);
  const [dealer, setDealer] = useState(null);
  const [invoices, setInvoices] = useState([]);
  const [invoicesLoading, setInvoicesLoading] = useState(false);
  const [selected, setSelected] = useState([]); // potential_order_id[]
  const [cases, setCases] = useState({}); // potential_order_id -> typed cases
  const [previewUrl, setPreviewUrl] = useState(null);
  const [previewing, setPreviewing] = useState(false);
  const [making, setMaking] = useState(false);
  const [snackbar, setSnackbar] = useState({ open: false, message: '', severity: 'success' });

  const notify = useCallback((message, severity = 'success') => setSnackbar({ open: true, message, severity }), []);

  // A preview belongs to one choice of invoices: any change drops it.
  const clearPreview = useCallback(() => {
    setPreviewUrl((u) => {
      if (u) window.URL.revokeObjectURL(u);
      return null;
    });
  }, []);

  useEffect(() => () => clearPreview(), [clearPreview]);

  const loadDealers = useCallback(async () => {
    setDealersLoading(true);
    try {
      const data = await getPendingSheetDealers();
      setDealers(data.success ? data.dealers || [] : []);
      if (!data.success) notify(data.msg || 'Could not load dealers.', 'error');
    } catch (e) {
      setDealers([]);
      notify(e?.response?.data?.msg || 'Could not load dealers.', 'error');
    } finally {
      setDealersLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    if (mode === 'dealer') loadDealers();
  }, [loadDealers, mode]);

  const loadInvoices = useCallback(
    async (d) => {
      clearPreview();
      setInvoices([]);
      setSelected([]);
      setCases({});
      if (!d) return;
      setInvoicesLoading(true);
      try {
        const data = await getPendingSheetInvoices(d.dealer_key);
        const list = data.success ? data.invoices || [] : [];
        setInvoices(list);
        setSelected(list.map((i) => i.potential_order_id));
        // came back undelivered from a sheet: its cases are the cases that came back
        setCases(
          Object.fromEntries(list.filter((i) => i.returned_cases != null).map((i) => [i.potential_order_id, String(i.returned_cases)]))
        );
        if (!data.success) notify(data.msg || 'Could not load invoices.', 'error');
      } catch (e) {
        notify(e?.response?.data?.msg || 'Could not load invoices.', 'error');
      } finally {
        setInvoicesLoading(false);
      }
    },
    [clearPreview, notify]
  );

  const chooseDealer = (d) => {
    setDealer(d);
    loadInvoices(d);
  };

  const toggle = (id) => {
    clearPreview();
    setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));
  };

  const setCase = (id, value) => {
    clearPreview();
    setCases((c) => ({ ...c, [id]: value.replace(/[^0-9]/g, '').slice(0, 4) }));
  };

  const toggleAll = () => {
    clearPreview();
    setSelected((s) => (s.length === invoices.length ? [] : invoices.map((i) => i.potential_order_id)));
  };

  const preview = async () => {
    setPreviewing(true);
    try {
      const { blob } = await makeDealerSheet(selected, cases, true);
      clearPreview();
      setPreviewUrl(window.URL.createObjectURL(blob));
    } catch (e) {
      notify((await readBlobError(e)) || 'Could not make the preview.', 'error');
    } finally {
      setPreviewing(false);
    }
  };

  const print = async () => {
    setMaking(true);
    try {
      const out = await makeDealerSheet(selected, cases, false);
      printPdf(out.blob);
      notify(`Printing supply sheet ${out.sheetNumber || ''} — ${selected.length} invoice(s) marked dispatched.`);
      clearPreview();
      setDealer(null);
      setInvoices([]);
      setSelected([]);
      setCases({});
      loadDealers();
    } catch (e) {
      notify((await readBlobError(e)) || 'Could not make the supply sheet.', 'error');
    } finally {
      setMaking(false);
    }
  };

  const chosen = invoices.filter((i) => selected.includes(i.potential_order_id));
  const chosenValue = chosen.reduce((t, i) => t + (i.invoice_value || 0), 0);
  const casesMissing = chosen.filter((i) => !/^\d+$/.test(cases[i.potential_order_id] || ''));
  const chosenCases = chosen.reduce((t, i) => t + (Number(cases[i.potential_order_id]) || 0), 0);

  return (
    <MainCard title="Supply Sheet">
      <Tabs value={mode} onChange={(_, m) => chooseMode(m)} sx={{ mb: 2 }}>
        <Tab value="dealer" label="By dealer" />
        <Tab value="route" label="By route" />
      </Tabs>
      {mode === 'route' && <SupplySheetByRoute notify={notify} />}
      <Grid container spacing={2} sx={{ display: mode === 'dealer' ? undefined : 'none' }}>
        <Grid item xs={12}>
          <Typography variant="body2" color="textSecondary">
            Choose a dealer, then the invoices for this sheet. Preview it, then print: the sheet gets its number and
            those invoices are marked dispatched. Only IRN&apos;d invoices not yet on a supply sheet are listed.
          </Typography>
        </Grid>

        {/* 1. Dealer */}
        <Grid item xs={12}>
          <Card variant="outlined">
            <CardContent>
              <Typography variant="h4" gutterBottom>
                1. Dealer
              </Typography>
              <Box display="flex" gap={1} alignItems="center">
                <Autocomplete
                  sx={{ flexGrow: 1, maxWidth: 560 }}
                  options={dealers}
                  value={dealer}
                  loading={dealersLoading}
                  onChange={(e, d) => chooseDealer(d)}
                  getOptionLabel={(d) => `${d.name}${d.town ? ` — ${d.town}` : ''}`}
                  isOptionEqualToValue={(a, b) => a.dealer_key === b.dealer_key}
                  renderOption={(props, d) => (
                    <li {...props} key={d.dealer_key}>
                      <Box display="flex" justifyContent="space-between" width="100%" gap={2}>
                        <span>
                          {d.name}
                          {d.town ? <Typography component="span" variant="caption" color="textSecondary">{` — ${d.town}`}</Typography> : null}
                        </span>
                        <Typography component="span" variant="caption" color="textSecondary">
                          {d.invoice_count} invoice{d.invoice_count === 1 ? '' : 's'} · {fmtMoney(d.total_value)}
                        </Typography>
                      </Box>
                    </li>
                  )}
                  noOptionsText="No dealer has invoices waiting for a supply sheet"
                  renderInput={(params) => (
                    <TextField {...params} size="small" placeholder={`Choose a dealer (${dealers.length} waiting)`} />
                  )}
                />
                <Button variant="outlined" startIcon={<IconRefresh size={18} />} onClick={loadDealers} disabled={dealersLoading}>
                  Refresh
                </Button>
              </Box>
              {!dealersLoading && dealers.length === 0 && (
                <Alert severity="info" sx={{ mt: 2 }}>
                  No invoices are waiting for a supply sheet. An invoice appears here once its IRN&apos;d copy is uploaded.
                </Alert>
              )}
            </CardContent>
          </Card>
        </Grid>

        {/* 2. Invoices */}
        {dealer && (
          <Grid item xs={12}>
            <Card variant="outlined">
              <CardContent>
                <Typography variant="h4" gutterBottom>
                  2. Invoices for {dealer.name}
                </Typography>
                {invoicesLoading ? (
                  <Box display="flex" justifyContent="center" py={3}>
                    <CircularProgress size={24} />
                  </Box>
                ) : invoices.length === 0 ? (
                  <Alert severity="info">This dealer has no invoices waiting for a supply sheet.</Alert>
                ) : (
                  <TableContainer>
                    <Table size="small">
                      <TableHead>
                        <TableRow>
                          <TableCell padding="checkbox">
                            <Checkbox
                              checked={selected.length === invoices.length}
                              indeterminate={selected.length > 0 && selected.length < invoices.length}
                              onChange={toggleAll}
                            />
                          </TableCell>
                          <TableCell>Invoice No</TableCell>
                          <TableCell>Order No</TableCell>
                          <TableCell>Invoice Date</TableCell>
                          <TableCell align="right">Invoice Value</TableCell>
                          <TableCell align="right" sx={{ width: 120 }}>
                            Cases
                          </TableCell>
                        </TableRow>
                      </TableHead>
                      <TableBody>
                        {invoices.map((i) => (
                          <TableRow
                            key={i.potential_order_id}
                            hover
                            onClick={() => toggle(i.potential_order_id)}
                            sx={{ cursor: 'pointer' }}
                          >
                            <TableCell padding="checkbox">
                              <Checkbox checked={selected.includes(i.potential_order_id)} />
                            </TableCell>
                            <TableCell sx={{ fontWeight: 600 }}>
                              {i.invoice_number}
                              {i.returned_from && (
                                <Typography variant="caption" color="warning.main" component="div">
                                  Came back from {i.returned_from}
                                </Typography>
                              )}
                            </TableCell>
                            <TableCell>{i.order_number}</TableCell>
                            <TableCell>{fmtDate(i.invoice_date)}</TableCell>
                            <TableCell align="right">{fmtMoney(i.invoice_value)}</TableCell>
                            <TableCell align="right" onClick={(e) => e.stopPropagation()}>
                              <TextField
                                size="small"
                                value={cases[i.potential_order_id] || ''}
                                onChange={(e) => setCase(i.potential_order_id, e.target.value)}
                                disabled={!selected.includes(i.potential_order_id)}
                                error={selected.includes(i.potential_order_id) && !cases[i.potential_order_id]}
                                placeholder="Cases"
                                inputProps={{ inputMode: 'numeric', style: { textAlign: 'right', width: 60 } }}
                              />
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </TableContainer>
                )}

                {invoices.length > 0 && (
                  <Box display="flex" gap={1} alignItems="center" mt={2} flexWrap="wrap">
                    <Typography variant="body2" sx={{ flexGrow: 1 }}>
                      {chosen.length} of {invoices.length} invoice{invoices.length === 1 ? '' : 's'} chosen ·{' '}
                      {fmtMoney(chosenValue)} · {chosenCases} case{chosenCases === 1 ? '' : 's'}
                    </Typography>
                    <Button
                      variant="outlined"
                      startIcon={previewing ? <CircularProgress size={16} /> : <IconEye size={18} />}
                      disabled={!chosen.length || casesMissing.length > 0 || previewing || making}
                      onClick={preview}
                    >
                      Preview
                    </Button>
                    <Button
                      variant="contained"
                      startIcon={making ? <CircularProgress size={16} color="inherit" /> : <IconPrinter size={18} />}
                      disabled={!previewUrl || making}
                      onClick={print}
                    >
                      Print supply sheet
                    </Button>
                  </Box>
                )}
                {invoices.length > 0 && chosen.length > 0 && !previewUrl && (
                  <Typography variant="caption" color="textSecondary" component="div" textAlign="right" mt={0.5}>
                    {casesMissing.length
                      ? `Enter the cases for ${casesMissing.map((i) => i.invoice_number).join(', ')} to preview.`
                      : 'Preview the sheet first — print opens after the preview.'}
                  </Typography>
                )}
              </CardContent>
            </Card>
          </Grid>
        )}

        {/* 3. Preview */}
        {previewUrl && (
          <Grid item xs={12}>
            <Card variant="outlined">
              <CardContent>
                <Typography variant="h4" gutterBottom>
                  3. Preview
                </Typography>
                <Box component="iframe" src={previewUrl} title="Supply sheet preview" sx={{ width: '100%', height: 560, border: '1px solid #ddd' }} />
              </CardContent>
            </Card>
          </Grid>
        )}
      </Grid>

      <Snackbar
        open={snackbar.open}
        autoHideDuration={6000}
        onClose={() => setSnackbar((s) => ({ ...s, open: false }))}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}
      >
        <Alert onClose={() => setSnackbar((s) => ({ ...s, open: false }))} severity={snackbar.severity}>
          {snackbar.message}
        </Alert>
      </Snackbar>
    </MainCard>
  );
};

export default SupplySheetDownload;
