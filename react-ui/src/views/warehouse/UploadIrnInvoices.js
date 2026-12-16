// Upload IRN Invoices — close picking with the IRN'd invoice.
//
// Picking a file uploads it straight away (several at once is fine). Each invoice must
// match an order whose picklist was downloaded, with the same lines; it then moves to
// Dispatch Ready. Below, the invoices whose picklist is out and still waiting for theirs.
//
// Bizom's Cancelled Invoices report can be uploaded here too: its invoices still in
// Picking are cancelled (picklist cancelled, order Cancelled, IRN'd copy refused).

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
import { IconFileUpload, IconRefresh } from '@tabler/icons';

import MainCard from '../../ui-component/cards/MainCard';
import { uploadIrnInvoices, getAwaitingIrn, uploadCancelledInvoices } from '../../services/supplySheetService';

const fmtWhen = (iso) => {
  if (!iso) return '—';
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? '—'
    : d.toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
};

// Report rows shown, in this order. Invoices never uploaded here are left out.
const OUTCOME_ORDER = ['cancelled', 'already', 'not_changed'];

const UploadIrnInvoices = () => {
  const inputRef = useRef(null);
  const reportRef = useRef(null);
  const [reportUploading, setReportUploading] = useState(false);
  const [report, setReport] = useState(null); // { file, results }
  const [waiting, setWaiting] = useState([]);
  const [waitingLoading, setWaitingLoading] = useState(true);
  const [waitSearch, setWaitSearch] = useState('');
  const [uploading, setUploading] = useState(false);
  const [results, setResults] = useState([]);
  const [snackbar, setSnackbar] = useState({ open: false, message: '', severity: 'success' });

  const notify = (message, severity = 'success') => setSnackbar({ open: true, message, severity });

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

  const upload = async (picked) => {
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
      loadWaiting();
    } catch (err) {
      notify(err?.response?.data?.msg || 'Upload failed.', 'error');
    } finally {
      setUploading(false);
    }
  };

  const onPickReport = async (e) => {
    const file = (e.target.files || [])[0];
    e.target.value = '';
    if (!file) return;
    if (!/\.(csv|xlsx|xls)$/i.test(file.name)) {
      notify(`${file.name} is not a CSV or Excel file.`, 'error');
      return;
    }
    setReportUploading(true);
    try {
      const data = await uploadCancelledInvoices(file);
      if (!data.success) {
        notify(data.msg || 'Upload failed.', 'error');
        return;
      }
      const results = (data.results || [])
        .filter((r) => OUTCOME_ORDER.includes(r.outcome))
        .sort((a, b) => OUTCOME_ORDER.indexOf(a.outcome) - OUTCOME_ORDER.indexOf(b.outcome));
      setReport({ file: data.file, results });
      loadWaiting();
    } catch (err) {
      notify(err?.response?.data?.msg || 'Upload failed.', 'error');
    } finally {
      setReportUploading(false);
    }
  };

  const onPick = (e) => {
    const picked = Array.from(e.target.files || []);
    e.target.value = ''; // so picking the same file again still fires
    upload(picked);
  };

  return (
    <MainCard title="Upload IRN Invoices">
      <Grid container spacing={2}>
        <Grid item xs={12}>
          <Typography variant="body2" color="textSecondary">
            Upload the invoice PDF after it has been IRN&apos;d. Its picklist is closed and the order moves
            to Dispatch Ready, ready for its supply sheet in the Supply Sheet tile. The invoice must match an
            order whose picklist has been printed, line for line.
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
                {uploading === true ? 'Uploading…' : 'Upload IRN Invoice'}
              </Button>

              {results.length > 0 && (
                <Box mt={2} display="flex" flexDirection="column" gap={1}>
                  {results.map((r, i) => (
                    <Alert
                      key={`${r.file}-${i}`}
                      severity={!r.ok ? 'error' : r.status === 'already' ? 'info' : 'success'}
                    >
                      <strong>{r.file}</strong> —{' '}
                      {!r.ok
                        ? r.msg
                        : r.status === 'already'
                        ? `invoice ${r.invoice.invoice_number} was already closed.`
                        : `invoice ${r.invoice.invoice_number} (order ${r.invoice.order_number}) closed — now Dispatch Ready; make its supply sheet in the Supply Sheet tile.`}
                    </Alert>
                  ))}
                </Box>
              )}
            </CardContent>
          </Card>
        </Grid>

        <Grid item xs={12}>
          <Card variant="outlined">
            <CardContent>
              <Typography variant="h5" gutterBottom>
                Cancelled invoices (Bizom)
              </Typography>
              <input ref={reportRef} type="file" accept=".csv,.xlsx,.xls" hidden onChange={onPickReport} />
              <Button
                variant="outlined"
                color="secondary"
                disabled={reportUploading}
                startIcon={reportUploading ? <CircularProgress size={16} color="inherit" /> : <IconFileUpload size={18} />}
                onClick={() => reportRef.current && reportRef.current.click()}
              >
                {reportUploading ? 'Uploading…' : 'Upload Cancelled Invoices report'}
              </Button>

              {report && (
                <Box mt={2}>
                  {report.results.length === 0 ? (
                    <Alert severity="info">None of the invoices in {report.file} is in the system.</Alert>
                  ) : (
                    <TableContainer>
                      <Table size="small">
                        <TableHead>
                          <TableRow>
                            <TableCell>Party</TableCell>
                            <TableCell>Invoice No</TableCell>
                            <TableCell>Order No</TableCell>
                            <TableCell>Status</TableCell>
                          </TableRow>
                        </TableHead>
                        <TableBody>
                          {report.results.map((r) => {
                            const cancelled = r.outcome === 'cancelled' || r.outcome === 'already';
                            return (
                              <TableRow key={r.invoice_number} hover>
                                <TableCell>{r.dealer || '—'}</TableCell>
                                <TableCell sx={{ fontWeight: 600 }}>{r.invoice_number}</TableCell>
                                <TableCell>{r.order_number || '—'}</TableCell>
                                <TableCell>
                                  <Chip
                                    size="small"
                                    label={cancelled ? 'Cancelled' : `${r.status} — not cancelled`}
                                    color={cancelled ? 'secondary' : 'default'}
                                  />
                                </TableCell>
                              </TableRow>
                            );
                          })}
                        </TableBody>
                      </Table>
                    </TableContainer>
                  )}
                </Box>
              )}
            </CardContent>
          </Card>
        </Grid>

        <Grid item xs={12}>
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
                : 'No picklist is waiting for its IRN invoice. An invoice appears here once its picklist is printed.'}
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
                    <TableCell>Picklist printed</TableCell>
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
