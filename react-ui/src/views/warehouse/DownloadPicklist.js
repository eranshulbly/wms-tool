// Picklist Print — pick lists for orders that are open and ready to be picked.
//
// The list shows only Open orders, because that is the only status a picklist means
// anything in: an order before it has not been accepted, and one after it has already
// been picked. Print sends the chosen picklists, a page each, straight to the browser's
// print dialog; each prints once (the order moves to Picking).

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Checkbox,
  CircularProgress,
  FormControl,
  Grid,
  InputLabel,
  MenuItem,
  Select,
  Snackbar,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography
} from '@material-ui/core';
import { IconPrinter, IconRefresh } from '@tabler/icons';

import MainCard from '../../ui-component/cards/MainCard';
import { useWarehouse } from '../../context/WarehouseContext';
import { getPicklistOptions, printPicklists, readBlobError } from '../../services/orderService';

// Opens the browser's print dialog for a PDF without leaving the page: the PDF is loaded
// into a hidden frame and printed from there. Where a browser will not print a PDF from a
// frame, the PDF opens in a new tab to print from instead.
const printPdf = (blob) => {
  const url = window.URL.createObjectURL(blob);
  const frame = document.createElement('iframe');
  frame.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0';
  frame.src = url;
  frame.onload = () => {
    setTimeout(() => {
      try {
        frame.contentWindow.focus();
        frame.contentWindow.print();
      } catch (e) {
        window.open(url, '_blank');
      }
    }, 300);
  };
  document.body.appendChild(frame);
  // Kept long enough for the print dialog to have read it.
  setTimeout(() => {
    frame.remove();
    window.URL.revokeObjectURL(url);
  }, 120000);
};

const formatDate = (iso) => {
  if (!iso) return '—';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleDateString('en-IN', { dateStyle: 'medium' });
};

const DownloadPicklist = () => {
  const { warehouses, companies } = useWarehouse();

  const [orders, setOrders] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [selected, setSelected] = useState([]);
  const [printing, setPrinting] = useState(false);
  const [warehouseFilter, setWarehouseFilter] = useState('all');
  const [companyFilter, setCompanyFilter] = useState('all');
  const [snackbar, setSnackbar] = useState({ open: false, message: '', severity: 'success' });

  const notify = (message, severity = 'success') => setSnackbar({ open: true, message, severity });

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await getPicklistOptions(warehouseFilter, companyFilter);
      if (data.success) {
        setOrders(data.orders || []);
        // Anything no longer open must drop out of the selection, or the print would
        // ask for orders the server will refuse and the count shown would be a lie.
        const live = new Set((data.orders || []).map((o) => o.potential_order_id));
        setSelected((prev) => prev.filter((id) => live.has(id)));
      } else {
        setError(data.msg || 'Could not load orders.');
      }
    } catch (e) {
      setError(e?.response?.data?.msg || 'Could not load orders.');
    } finally {
      setLoading(false);
    }
  }, [warehouseFilter, companyFilter]);

  useEffect(() => {
    load();
  }, [load]);

  const allSelected = orders.length > 0 && selected.length === orders.length;
  const someSelected = selected.length > 0 && !allSelected;

  const toggleAll = () => setSelected(allSelected ? [] : orders.map((o) => o.potential_order_id));

  const toggleOne = (id) =>
    setSelected((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));

  const totalLines = useMemo(
    () =>
      orders
        .filter((o) => selected.includes(o.potential_order_id))
        .reduce((sum, o) => sum + (o.line_count || 0), 0),
    [orders, selected]
  );

  const print = async () => {
    if (!selected.length) return;
    setPrinting(true);
    try {
      const blob = await printPicklists(selected, companyFilter);
      printPdf(blob);
      notify(`Printing ${selected.length} picklist${selected.length === 1 ? '' : 's'} — those orders are now in Picking`);
      // Issuing moves the orders to Picking, so they leave this list. Reloaded rather than
      // left showing orders that would now be refused if printed again.
      setSelected([]);
      load();
    } catch (e) {
      // The error body is a Blob here, because the request asked for one.
      const msg = await readBlobError(e);
      notify(msg || 'Could not generate the picklist.', 'error');
    } finally {
      setPrinting(false);
    }
  };

  return (
    <MainCard title="Picklist Print">
      <Grid container spacing={2}>
        <Grid item xs={12}>
          <Typography variant="body2" color="textSecondary">
            One picklist per uploaded invoice. Each prints once: it then moves to Picking, and uploading
            its IRN invoice closes it. Quantities print in the unit the order was placed in, with the
            number of full cases beside them. Select several orders to print them together, a page each.
          </Typography>
        </Grid>

        <Grid item xs={12}>
          <Card variant="outlined">
            <CardContent>
              <Grid container spacing={2} alignItems="center">
                {companies?.length > 1 && (
                  <Grid item xs={12} sm={3}>
                    <FormControl fullWidth size="small">
                      <InputLabel>Company</InputLabel>
                      <Select
                        value={companyFilter}
                        label="Company"
                        onChange={(e) => setCompanyFilter(e.target.value)}
                      >
                        <MenuItem value="all">All companies</MenuItem>
                        {companies.map((c) => (
                          <MenuItem key={c.id} value={c.id}>
                            {c.name}
                          </MenuItem>
                        ))}
                      </Select>
                    </FormControl>
                  </Grid>
                )}
                {warehouses?.length > 1 && (
                  <Grid item xs={12} sm={3}>
                    <FormControl fullWidth size="small">
                      <InputLabel>Warehouse</InputLabel>
                      <Select
                        value={warehouseFilter}
                        label="Warehouse"
                        onChange={(e) => setWarehouseFilter(e.target.value)}
                      >
                        <MenuItem value="all">All warehouses</MenuItem>
                        {warehouses.map((w) => (
                          <MenuItem key={w.id} value={w.id}>
                            {w.name}
                          </MenuItem>
                        ))}
                      </Select>
                    </FormControl>
                  </Grid>
                )}
                <Grid item xs>
                  <Box display="flex" gap={1} justifyContent="flex-end">
                    <Button
                      variant="outlined"
                      startIcon={<IconRefresh size={18} />}
                      onClick={load}
                      disabled={loading}
                    >
                      Refresh
                    </Button>
                    <Button
                      variant="contained"
                      color="primary"
                      startIcon={
                        printing ? <CircularProgress size={16} color="inherit" /> : <IconPrinter size={18} />
                      }
                      onClick={print}
                      disabled={!selected.length || printing}
                    >
                      {printing
                        ? 'Preparing…'
                        : selected.length
                        ? `Print ${selected.length} picklist${selected.length === 1 ? '' : 's'}`
                        : 'Print picklist'}
                    </Button>
                  </Box>
                </Grid>
              </Grid>
            </CardContent>
          </Card>
        </Grid>

        {selected.length > 0 && (
          <Grid item xs={12}>
            <Alert severity="info">
              {selected.length} order{selected.length === 1 ? '' : 's'} selected — {totalLines} line
              {totalLines === 1 ? '' : 's'} to pick.
            </Alert>
          </Grid>
        )}

        {error && (
          <Grid item xs={12}>
            <Alert severity="error">{error}</Alert>
          </Grid>
        )}

        <Grid item xs={12}>
          {loading ? (
            <Box display="flex" justifyContent="center" py={5}>
              <CircularProgress />
            </Box>
          ) : orders.length === 0 ? (
            <Alert severity="info">
              No orders are open for picking. An order becomes available here once it has been
              uploaded and is in Open status.
            </Alert>
          ) : (
            <TableContainer>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell padding="checkbox">
                      <Checkbox
                        checked={allSelected}
                        indeterminate={someSelected}
                        onChange={toggleAll}
                      />
                    </TableCell>
                    <TableCell>Order No</TableCell>
                    <TableCell>Invoice No</TableCell>
                    <TableCell>Dealer</TableCell>
                    <TableCell>City</TableCell>
                    <TableCell>Order Date</TableCell>
                    <TableCell align="right">Lines</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {orders.map((o) => (
                    <TableRow
                      key={o.potential_order_id}
                      hover
                      selected={selected.includes(o.potential_order_id)}
                      onClick={() => toggleOne(o.potential_order_id)}
                      style={{ cursor: 'pointer' }}
                    >
                      <TableCell padding="checkbox">
                        <Checkbox checked={selected.includes(o.potential_order_id)} />
                      </TableCell>
                      <TableCell>{o.order_number}</TableCell>
                      <TableCell>{o.invoice_number || '—'}</TableCell>
                      <TableCell>{o.dealer_name || '—'}</TableCell>
                      <TableCell>{o.town || '—'}</TableCell>
                      <TableCell>{formatDate(o.order_date)}</TableCell>
                      <TableCell align="right">{o.line_count}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          )}
        </Grid>
      </Grid>

      <Snackbar
        open={snackbar.open}
        autoHideDuration={6000}
        onClose={() => setSnackbar((s) => ({ ...s, open: false }))}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}
      >
        <Alert
          onClose={() => setSnackbar((s) => ({ ...s, open: false }))}
          severity={snackbar.severity}
        >
          {snackbar.message}
        </Alert>
      </Snackbar>
    </MainCard>
  );
};

export default DownloadPicklist;
