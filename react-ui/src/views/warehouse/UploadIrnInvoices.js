// Upload IRN Invoices — close picking with the IRN'd invoice and get its supply sheet.
//
// Picking a file uploads it straight away (several at once is fine). Each invoice must
// match an order whose picklist was downloaded, with the same lines; it then moves to
// Dispatch Ready and gets its own supply sheet, listed below for download.

import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  CircularProgress,
  Grid,
  Snackbar,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography
} from '@material-ui/core';
import { IconFileDownload, IconFileUpload, IconRefresh } from '@tabler/icons';

import MainCard from '../../ui-component/cards/MainCard';
import { uploadIrnInvoices, getInvoiceSheets, downloadInvoiceSheet, getAwaitingIrn } from '../../services/supplySheetService';
import { readBlobError } from '../../services/orderService';

const fmtMoney = (v) =>
  v == null ? '—' : `₹${Number(v).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;

const fmtDate = (iso) => {
  if (!iso) return '—';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleDateString('en-IN', { dateStyle: 'medium' });
};

const saveBlob = ({ blob, filename }) => {
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.URL.revokeObjectURL(url);
};

const fmtWhen = (iso) => {
  if (!iso) return '—';
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? '—'
    : d.toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
};

const UploadIrnInvoices = () => {
  const inputRef = useRef(null);
  const rowInputRef = useRef(null);
  const [waiting, setWaiting] = useState([]);
  const [waitingLoading, setWaitingLoading] = useState(true);
  const [waitSearch, setWaitSearch] = useState('');
  const [rowFor, setRowFor] = useState(null); // the waiting invoice a row upload is for
  const [uploading, setUploading] = useState(false);
  const [results, setResults] = useState([]);
  const [sheets, setSheets] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [search, setSearch] = useState('');
  const [query, setQuery] = useState('');
  const [busyId, setBusyId] = useState(null);
  const [snackbar, setSnackbar] = useState({ open: false, message: '', severity: 'success' });

  const notify = (message, severity = 'success') => setSnackbar({ open: true, message, severity });

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await getInvoiceSheets(query);
      if (data.success) setSheets(data.sheets || []);
      else setError(data.msg || 'Could not load supply sheets.');
    } catch (e) {
      setError(e?.response?.data?.msg || 'Could not load supply sheets.');
    } finally {
      setLoading(false);
    }
  }, [query]);

  useEffect(() => {
    load();
  }, [load]);

  // The invoices whose picklist is out, each waiting for its IRN'd copy.
  const loadWaiting = useCallback(async () => {
    setWaitingLoading(true);
    try {
      const data = await getAwaitingIrn();
      setWaiting(data.success ? data.invoices || [] : []);
    } catch (e) {
      setWaiting([]);
      notify(e?.response?.data?.msg || 'Could not load the invoices waiting for IRN.', 'error');
    } finally {
      setWaitingLoading(false);
    }
  }, []);

  useEffect(() => {
    loadWaiting();
  }, [loadWaiting]);

  const shownWaiting = waiting.filter((w) => {
    const t = waitSearch.trim().toLowerCase();
    return !t || `${w.invoice_number} ${w.order_number} ${w.dealer_name}`.toLowerCase().includes(t);
  });

  // Debounced, so the list is not refetched on every keystroke.
  useEffect(() => {
    const t = setTimeout(() => setQuery(search.trim()), 400);
    return () => clearTimeout(t);
  }, [search]);

  // `expected`: the invoice a row's upload is for — the server refuses any other invoice.
  const upload = async (picked, expected) => {
    if (!picked.length) return;
    const notPdf = picked.filter((f) => !/\.pdf$/i.test(f.name));
    if (notPdf.length) {
      notify(`Only PDF invoices can be uploaded — ${notPdf.map((f) => f.name).join(', ')} is not a PDF.`, 'error');
      return;
    }
    setUploading(expected || true);
    try {
      const data = await uploadIrnInvoices(picked, expected);
      if (!data.success) {
        notify(data.msg || 'Upload failed.', 'error');
        return;
      }
      setResults(data.results || []);
      load();
      loadWaiting();
    } catch (err) {
      notify(err?.response?.data?.msg || 'Upload failed.', 'error');
    } finally {
      setUploading(false);
    }
  };

  const onPick = (e) => {
    const picked = Array.from(e.target.files || []);
    e.target.value = ''; // so picking the same file again still fires
    upload(picked);
  };

  const onPickRow = (e) => {
    const picked = Array.from(e.target.files || []).slice(0, 1);
    e.target.value = '';
    const expected = rowFor;
    setRowFor(null);
    if (expected) upload(picked, expected);
  };

  const pickFor = (invoiceNumber) => {
    setRowFor(invoiceNumber);
    if (rowInputRef.current) rowInputRef.current.click();
  };

  const download = async (id) => {
    setBusyId(id);
    try {
      saveBlob(await downloadInvoiceSheet(id));
    } catch (e) {
      notify((await readBlobError(e)) || 'Could not download the supply sheet.', 'error');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <MainCard title="Upload IRN Invoices">
      <Grid container spacing={2}>
        <Grid item xs={12}>
          <Typography variant="body2" color="textSecondary">
            Upload the invoice PDF after it has been IRN&apos;d. Its picklist is closed, the order moves
            to Dispatch Ready and a supply sheet is made for that invoice. The invoice must match an
            order whose picklist has been downloaded, line for line.
          </Typography>
        </Grid>

        <Grid item xs={12}>
          <Card variant="outlined">
            <CardContent>
              <input
                ref={inputRef}
                type="file"
                accept="application/pdf,.pdf"
                multiple
                hidden
                onChange={onPick}
              />
              <Button
                variant="contained"
                color="primary"
                disabled={!!uploading}
                startIcon={uploading === true ? <CircularProgress size={16} color="inherit" /> : <IconFileUpload size={18} />}
                onClick={() => inputRef.current && inputRef.current.click()}
              >
                {uploading === true ? 'Uploading…' : 'Upload several IRN invoice PDFs'}
              </Button>

              {results.length > 0 && (
                <Box mt={2} display="flex" flexDirection="column" gap={1}>
                  {results.map((r, i) => (
                    <Alert
                      key={`${r.file}-${i}`}
                      severity={!r.ok ? 'error' : r.status === 'already' ? 'info' : 'success'}
                      action={
                        r.ok && r.sheet ? (
                          <Button
                            size="small"
                            color="inherit"
                            disabled={busyId === r.sheet.supply_sheet_id}
                            onClick={() => download(r.sheet.supply_sheet_id)}
                          >
                            Supply sheet
                          </Button>
                        ) : null
                      }
                    >
                      <strong>{r.file}</strong> —{' '}
                      {!r.ok
                        ? r.msg
                        : r.status === 'already'
                        ? `invoice ${r.sheet.invoice_number} was already closed; its supply sheet is ${r.sheet.sheet_number}.`
                        : `invoice ${r.sheet.invoice_number} (order ${r.sheet.order_number}) closed — now Dispatch Ready, supply sheet ${r.sheet.sheet_number}.`}
                    </Alert>
                  ))}
                </Box>
              )}
            </CardContent>
          </Card>
        </Grid>

        <Grid item xs={12}>
          <input ref={rowInputRef} type="file" accept="application/pdf,.pdf" hidden onChange={onPickRow} />
          <Box display="flex" gap={1} alignItems="center" mb={1}>
            <Typography variant="h4" style={{ flexGrow: 1 }}>
              Waiting for the IRN invoice{waiting.length ? ` (${waiting.length})` : ''}
            </Typography>
            <TextField
              size="small"
              placeholder="Search invoice, order or dealer"
              value={waitSearch}
              onChange={(e) => setWaitSearch(e.target.value)}
            />
            <Button variant="outlined" startIcon={<IconRefresh size={18} />} onClick={loadWaiting} disabled={waitingLoading}>
              Refresh
            </Button>
          </Box>
          {waitingLoading ? (
            <Box display="flex" justifyContent="center" py={3}>
              <CircularProgress size={24} />
            </Box>
          ) : shownWaiting.length === 0 ? (
            <Alert severity="info">
              {waitSearch.trim()
                ? 'No waiting invoice matches that search.'
                : 'No picklist is waiting for its IRN invoice. An invoice appears here once its picklist is downloaded.'}
            </Alert>
          ) : (
            <TableContainer>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Invoice No</TableCell>
                    <TableCell>Order No</TableCell>
                    <TableCell>Dealer</TableCell>
                    <TableCell align="right">Lines</TableCell>
                    <TableCell>Picklist downloaded</TableCell>
                    <TableCell align="right" />
                  </TableRow>
                </TableHead>
                <TableBody>
                  {shownWaiting.map((w) => (
                    <TableRow key={w.potential_order_id} hover>
                      <TableCell sx={{ fontWeight: 600 }}>{w.invoice_number || '—'}</TableCell>
                      <TableCell>{w.order_number}</TableCell>
                      <TableCell>{w.dealer_name || '—'}</TableCell>
                      <TableCell align="right">{w.line_count}</TableCell>
                      <TableCell>
                        {fmtWhen(w.issued_at)}
                        {w.issued_by ? ` · ${w.issued_by}` : ''}
                      </TableCell>
                      <TableCell align="right">
                        <Button
                          size="small"
                          variant="contained"
                          disableElevation
                          disabled={!!uploading || !w.invoice_number}
                          startIcon={
                            uploading === w.invoice_number ? (
                              <CircularProgress size={14} color="inherit" />
                            ) : (
                              <IconFileUpload size={16} />
                            )
                          }
                          onClick={() => pickFor(w.invoice_number)}
                        >
                          Upload IRN invoice
                        </Button>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          )}
        </Grid>

        <Grid item xs={12}>
          <Box display="flex" gap={1} alignItems="center">
            <Typography variant="h4" style={{ flexGrow: 1 }}>
              Supply sheets
            </Typography>
            <TextField
              size="small"
              placeholder="Search invoice, order or dealer"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <Button variant="outlined" startIcon={<IconRefresh size={18} />} onClick={load} disabled={loading}>
              Refresh
            </Button>
          </Box>
        </Grid>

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
          ) : sheets.length === 0 ? (
            <Alert severity="info">
              {query ? 'No supply sheets match that search.' : 'No supply sheets yet — upload an IRN invoice to make one.'}
            </Alert>
          ) : (
            <TableContainer>
              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Sheet</TableCell>
                    <TableCell>Invoice No</TableCell>
                    <TableCell>Order No</TableCell>
                    <TableCell>Dealer</TableCell>
                    <TableCell>Town</TableCell>
                    <TableCell align="right">Invoice Value</TableCell>
                    <TableCell>Invoice Date</TableCell>
                    <TableCell align="right" />
                  </TableRow>
                </TableHead>
                <TableBody>
                  {sheets.map((s) => (
                    <TableRow key={s.supply_sheet_id} hover>
                      <TableCell>{s.sheet_number}</TableCell>
                      <TableCell>{s.invoice_number}</TableCell>
                      <TableCell>{s.order_number}</TableCell>
                      <TableCell>{s.dealer_name || '—'}</TableCell>
                      <TableCell>{s.town || '—'}</TableCell>
                      <TableCell align="right">{fmtMoney(s.invoice_value)}</TableCell>
                      <TableCell>{fmtDate(s.invoice_date)}</TableCell>
                      <TableCell align="right">
                        <Button
                          size="small"
                          startIcon={
                            busyId === s.supply_sheet_id ? <CircularProgress size={14} /> : <IconFileDownload size={16} />
                          }
                          disabled={busyId === s.supply_sheet_id}
                          onClick={() => download(s.supply_sheet_id)}
                        >
                          PDF
                        </Button>
                      </TableCell>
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
        <Alert onClose={() => setSnackbar((s) => ({ ...s, open: false }))} severity={snackbar.severity}>
          {snackbar.message}
        </Alert>
      </Snackbar>
    </MainCard>
  );
};

export default UploadIrnInvoices;
