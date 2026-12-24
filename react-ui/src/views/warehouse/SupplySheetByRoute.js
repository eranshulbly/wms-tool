// Supply Sheet → By route — one sheet for the chosen invoices of one route's dealers
// (the Supply Sheet page, SupplySheetDownload.js).
//
// 1. Route: only the active routes (Supply Sheet → Routes) with IRN'd (Dispatch Ready)
//    invoices on no supply sheet yet, each with how many. Dealers on no (active) route
//    are listed, and their invoices are on the "Unmapped" route (route_id 0): one sheet for
//    them, or once the dealer is put on a route.
// 2. Invoices: the route's such invoices, by party, none ticked at first; tick the ones going on this sheet and
//    type the cases of each (an invoice that came back from a sheet has its cases filled in).
// 3. Preview (once every chosen invoice has its cases): the sheet as it will be; nothing changes.
// 4. Print: the sheet gets its number, its invoices are marked dispatched (Completed), and it
//    opens in the browser's print dialog.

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
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography
} from '@material-ui/core';
import { IconEye, IconPrinter, IconRefresh, IconRoute } from '@tabler/icons';
import { Link as RouterLink } from 'react-router-dom';

import { getRouteInvoices, getRoutePending, makeRouteSheet } from '../../services/supplySheetService';
import { readBlobError } from '../../services/orderService';
import printPdf from '../../utils/printPdf';
import BlacklistMark from '../../ui-component/BlacklistMark';

const fmtMoney = (v) => (v == null ? '—' : `₹${Number(v).toLocaleString('en-IN', { maximumFractionDigits: 0 })}`);

const fmtDate = (iso) => {
  if (!iso) return '—';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
};

const SupplySheetByRoute = ({ notify }) => {
  const [routes, setRoutes] = useState([]);
  const [unrouted, setUnrouted] = useState([]); // dealers with waiting invoices on no route
  const [routesLoading, setRoutesLoading] = useState(true);
  const [route, setRoute] = useState(null);
  const [invoices, setInvoices] = useState([]);
  const [invoicesLoading, setInvoicesLoading] = useState(false);
  const [selected, setSelected] = useState([]); // potential_order_id[]
  const [cases, setCases] = useState({}); // potential_order_id -> typed cases
  const [previewUrl, setPreviewUrl] = useState(null);
  const [previewing, setPreviewing] = useState(false);
  const [making, setMaking] = useState(false);

  // A preview belongs to one choice of invoices: any change drops it.
  const clearPreview = useCallback(() => {
    setPreviewUrl((u) => {
      if (u) window.URL.revokeObjectURL(u);
      return null;
    });
  }, []);

  useEffect(() => () => clearPreview(), [clearPreview]);

  const loadRoutes = useCallback(async () => {
    setRoutesLoading(true);
    try {
      const data = await getRoutePending();
      setRoutes(data.success ? data.routes || [] : []);
      setUnrouted(data.success ? data.unrouted || [] : []);
      if (!data.success) notify(data.msg || 'Could not load routes.', 'error');
    } catch (e) {
      setRoutes([]);
      setUnrouted([]);
      notify(e?.response?.data?.msg || 'Could not load routes.', 'error');
    } finally {
      setRoutesLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    loadRoutes();
  }, [loadRoutes]);

  const loadInvoices = useCallback(
    async (r) => {
      clearPreview();
      setInvoices([]);
      setSelected([]);
      setCases({});
      if (!r) return;
      setInvoicesLoading(true);
      try {
        const data = await getRouteInvoices(r.route_id);
        const list = data.success ? data.invoices || [] : [];
        setInvoices(list);
        setSelected([]); // none ticked until the user picks them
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

  const chooseRoute = (r) => {
    setRoute(r);
    loadInvoices(r);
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
      const { blob } = await makeRouteSheet(route.route_id, selected, cases, true);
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
      const out = await makeRouteSheet(route.route_id, selected, cases, false);
      printPdf(out.blob);
      notify(`Printing supply sheet ${out.sheetNumber || ''} — ${selected.length} invoice(s) marked dispatched.`);
      clearPreview();
      setRoute(null);
      setInvoices([]);
      setSelected([]);
      setCases({});
      loadRoutes();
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
  const chosenParties = new Set(chosen.map((i) => (i.dealer_name || '').toUpperCase())).size;
  const unroutedInvoices = unrouted.reduce((t, u) => t + u.invoice_count, 0);

  return (
    <>
      <Grid container spacing={2}>
        <Grid item xs={12}>
          <Typography variant="body2" color="textSecondary">
            Choose a route, then the invoices for this sheet. Preview it, then print: the sheet gets its number and those
            invoices are marked dispatched. Only IRN&apos;d invoices not yet on a supply sheet are listed, of the dealers on
            the route. Dealers on no route are on Unmapped.
          </Typography>
        </Grid>

        {!routesLoading && unrouted.length > 0 && (
          <Grid item xs={12}>
            <Alert
              severity="info"
              action={
                <Button color="inherit" size="small" component={RouterLink} to="/warehouse/supply-sheet/routes">
                  Routes
                </Button>
              }
            >
              {unroutedInvoices} waiting invoice{unroutedInvoices === 1 ? '' : 's'} of {unrouted.length} dealer
              {unrouted.length === 1 ? '' : 's'} on no route — they are on Unmapped (or put them on a route):{' '}
              {unrouted
                .slice(0, 8)
                .map((u) => `${u.name} (${u.invoice_count})`)
                .join(', ')}
              {unrouted.length > 8 ? `, and ${unrouted.length - 8} more` : ''}.
            </Alert>
          </Grid>
        )}

        {/* 1. Route */}
        <Grid item xs={12}>
          <Card variant="outlined">
            <CardContent>
              <Typography variant="h4" gutterBottom>
                1. Route
              </Typography>
              <Box display="flex" gap={1} alignItems="center" flexWrap="wrap">
                <Autocomplete
                  sx={{ flexGrow: 1, maxWidth: 560 }}
                  options={routes.filter((r) => r.invoice_count)}
                  value={route}
                  loading={routesLoading}
                  onChange={(e, r) => chooseRoute(r)}
                  getOptionLabel={(r) => r.name}
                  isOptionEqualToValue={(a, b) => a.route_id === b.route_id}
                  renderOption={(props, r) => (
                    <li {...props} key={r.route_id}>
                      <Box display="flex" justifyContent="space-between" width="100%" gap={2}>
                        <span>{r.unmapped ? <em>{r.name} (dealers on no route)</em> : r.name}</span>
                        <Typography component="span" variant="caption" color={r.invoice_count ? 'textPrimary' : 'textSecondary'}>
                          {r.unmapped
                            ? `${r.invoice_count} invoice${r.invoice_count === 1 ? '' : 's'} · ${r.waiting_dealers} dealer${
                                r.waiting_dealers === 1 ? '' : 's'
                              } · ${fmtMoney(r.total_value)}`
                            : r.invoice_count
                            ? `${r.invoice_count} invoice${r.invoice_count === 1 ? '' : 's'} · ${r.waiting_dealers} of ${
                                r.dealer_count
                              } dealers · ${fmtMoney(r.total_value)}`
                            : `nothing waiting · ${r.dealer_count} dealers`}
                        </Typography>
                      </Box>
                    </li>
                  )}
                  noOptionsText="No route has invoices waiting for a supply sheet"
                  renderInput={(params) => (
                    <TextField
                      {...params}
                      size="small"
                      placeholder={`Choose a route (${routes.filter((r) => r.invoice_count).length} with invoices waiting)`}
                    />
                  )}
                />
                <Button variant="outlined" startIcon={<IconRefresh size={18} />} onClick={loadRoutes} disabled={routesLoading}>
                  Refresh
                </Button>
                <Button startIcon={<IconRoute size={18} />} component={RouterLink} to="/warehouse/supply-sheet/routes">
                  Routes
                </Button>
              </Box>
              {!routesLoading && !routes.some((r) => !r.unmapped) && (
                <Alert severity="info" sx={{ mt: 2 }}>
                  No routes yet. Set them up under Routes: each route and the dealers on it.
                </Alert>
              )}
              {!routesLoading && routes.length > 0 && !routes.some((r) => r.invoice_count) && unrouted.length === 0 && (
                <Alert severity="info" sx={{ mt: 2 }}>
                  No invoices are waiting for a supply sheet. An invoice appears here once its IRN&apos;d copy is uploaded.
                </Alert>
              )}
            </CardContent>
          </Card>
        </Grid>

        {/* 2. Invoices */}
        {route && (
          <Grid item xs={12}>
            <Card variant="outlined">
              <CardContent>
                <Typography variant="h4" gutterBottom>
                  2. Invoices on route {route.name}
                </Typography>
                {invoicesLoading ? (
                  <Box display="flex" justifyContent="center" py={3}>
                    <CircularProgress size={24} />
                  </Box>
                ) : invoices.length === 0 ? (
                  <Alert severity="info">No dealer on this route has invoices waiting for a supply sheet.</Alert>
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
                          <TableCell>Party</TableCell>
                          <TableCell>Town</TableCell>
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
                        {invoices.map((i) => {
                          return (
                          <TableRow
                            key={i.potential_order_id}
                            hover
                            onClick={() => toggle(i.potential_order_id)}
                            sx={{ cursor: 'pointer' }}
                          >
                            <TableCell padding="checkbox">
                              <Checkbox checked={selected.includes(i.potential_order_id)} />
                            </TableCell>
                            <TableCell sx={{ fontWeight: 600 }}>{i.dealer_name}<BlacklistMark name={i.dealer_name} /></TableCell>
                            <TableCell>{i.town || '—'}</TableCell>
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
                          );
                        })}
                      </TableBody>
                    </Table>
                  </TableContainer>
                )}

                {invoices.length > 0 && (
                  <Box display="flex" gap={1} alignItems="center" mt={2} flexWrap="wrap">
                    <Typography variant="body2" sx={{ flexGrow: 1 }}>
                      {chosen.length} of {invoices.length} invoice{invoices.length === 1 ? '' : 's'} chosen · {chosenParties}{' '}
                      part{chosenParties === 1 ? 'y' : 'ies'} ·{' '}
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
    </>
  );
};

export default SupplySheetByRoute;
