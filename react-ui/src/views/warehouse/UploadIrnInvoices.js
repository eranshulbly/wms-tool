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
import { uploadIrnInvoices, getInvoiceSheets, downloadInvoiceSheet } from '../../services/supplySheetService';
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

const UploadIrnInvoices = () => {
  const inputRef = useRef(null);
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

  // Debounced, so the list is not refetched on every keystroke.
  useEffect(() => {
    const t = setTimeout(() => setQuery(search.trim()), 400);
    return () => clearTimeout(t);
  }, [search]);

  const onPick = async (e) => {
    const picked = Array.from(e.target.files || []);
    e.target.value = ''; // so picking the same file again still fires
    if (!picked.length) return;
    const notPdf = picked.filter((f) => !/\.pdf$/i.test(f.name));
    if (notPdf.length) {
      notify(`Only PDF invoices can be uploaded — ${notPdf.map((f) => f.name).join(', ')} is not a PDF.`, 'error');
      return;
    }
    setUploading(true);
    try {
      const data = await uploadIrnInvoices(picked);
      if (!data.success) {
        notify(data.msg || 'Upload failed.', 'error');
        return;
      }
      setResults(data.results || []);
      load();
    } catch (err) {
      notify(err?.response?.data?.msg || 'Upload failed.', 'error');
    } finally {
      setUploading(false);
    }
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
                disabled={uploading}
                startIcon={uploading ? <CircularProgress size={16} color="inherit" /> : <IconFileUpload size={18} />}
                onClick={() => inputRef.current && inputRef.current.click()}
              >
                {uploading ? 'Uploading…' : 'Choose IRN invoice PDFs'}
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
