// PO Check (Ebco; admin, and the Ebco ops manager who sees, searches and downloads but cannot upload): upload Ebco's SAP tax invoice PDFs and see every line —
// SKU, Qty, Base Discount (1 − Rate ÷ MRP, SKU master), Trade Discount (the invoice's
// Discount %), and the value without and with GST — with its invoice's number, date and
// SAP Ref. Re-uploading an invoice replaces it. Rules: api/modules/procurement/po_check.

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSelector } from 'react-redux';
import {
  Alert,
  Box,
  Button,
  CircularProgress,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography
} from '@material-ui/core';
import { IconDownload, IconUpload } from '@tabler/icons';
import { exportPoCheck, getPoCheckInvoices, getPoCheckLines, uploadPoInvoices } from '../../services/poCheckService';

const nf2 = new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const nfq = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 3 });
const pct = (v) => (v === null || v === undefined ? '—' : `${(v * 100).toFixed(2)}%`);
const dateLabel = (iso) =>
  iso ? new Date(`${iso}T00:00:00`).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' }) : '—';
const errMsg = (e, fallback) => e?.response?.data?.msg || fallback;

const COLS = [
  { key: 'invoice_date', label: 'Invoice Date', text: (r) => dateLabel(r.invoice_date) },
  { key: 'invoice_no', label: 'Invoice No', text: (r) => r.invoice_no },
  { key: 'sap_ref', label: 'SAP Ref', text: (r) => r.sap_ref },
  { key: 'sku_code', label: 'SKU Code', text: (r) => `${r.sku_code} ${r.description}` },
  { key: 'qty', label: 'Qty', align: 'right', text: (r) => nfq.format(r.qty) },
  { key: 'base_disc', label: 'Base Discount', align: 'right', text: (r) => pct(r.base_disc) },
  { key: 'trade_disc', label: 'Trade Discount', align: 'right', text: (r) => pct(r.trade_disc) },
  { key: 'value_ex_gst', label: 'Invoice Value without GST', align: 'right', text: (r) => nf2.format(r.value_ex_gst) },
  { key: 'value_with_gst', label: 'Invoice Value with GST', align: 'right', text: (r) => nf2.format(r.value_with_gst) }
];

const PoCheck = () => {
  // The Ebco ops manager sees, searches and downloads the lines; only admin uploads.
  const canUpload = useSelector((state) => state.account?.user?.role) === 'admin';
  const [rows, setRows] = useState([]);
  const [invoices, setInvoices] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [uploading, setUploading] = useState(false);
  const [results, setResults] = useState(null);
  const [exporting, setExporting] = useState(false);
  const [filters, setFilters] = useState({});
  const fileRef = useRef(null);

  const load = useCallback(() => {
    setLoading(true);
    setError('');
    Promise.all([getPoCheckLines(), getPoCheckInvoices()])
      .then(([l, i]) => {
        setRows(l.lines || []);
        setInvoices(i.invoices || []);
      })
      .catch((e) => setError(errMsg(e, 'Could not load the invoices.')))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const onFiles = async (e) => {
    const files = e.target.files;
    if (!files || !files.length) return;
    setUploading(true);
    setResults(null);
    setError('');
    try {
      const d = await uploadPoInvoices(files);
      setResults(d.results || []);
      load();
    } catch (err) {
      setError(errMsg(err, 'The invoices could not be uploaded.'));
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = '';
    }
  };

  const doExport = () => {
    setExporting(true);
    exportPoCheck()
      .catch(() => setError('Could not download the Excel.'))
      .finally(() => setExporting(false));
  };

  const active = COLS.map((c) => [c, (filters[c.key] || '').trim().toLowerCase()]).filter(([, f]) => f);
  const shown = useMemo(
    () =>
      active.length
        ? rows.filter((r) =>
            active.every(([c, f]) =>
              String(c.text(r) || '')
                .toLowerCase()
                .includes(f)
            )
          )
        : rows,
    [rows, active]
  );
  const totals = shown.reduce(
    (t, r) => ({ ex: t.ex + r.value_ex_gst, inc: t.inc + r.value_with_gst }),
    { ex: 0, inc: 0 }
  );

  return (
    <Box>
      <Typography variant="h3" gutterBottom>
        PO Check
      </Typography>
      <Typography variant="body2" color="textSecondary" sx={{ mb: 2 }}>
        Ebco&apos;s SAP tax invoices, every line with its invoice&apos;s number, date and SAP Ref. Base Discount is 1 − Rate ÷
        MRP (the SKU master&apos;s MRP); Trade Discount is the invoice&apos;s Discount %. Uploading an invoice again replaces it.
      </Typography>

      <Paper variant="outlined" sx={{ p: 2, mb: 2, borderRadius: 2 }}>
        <Box display="flex" alignItems="center" flexWrap="wrap" gap={1.5}>
          {canUpload && (
            <>
              <input ref={fileRef} type="file" accept=".pdf,application/pdf" multiple hidden onChange={onFiles} />
              <Button
                variant="contained"
                onClick={() => fileRef.current && fileRef.current.click()}
                disabled={uploading}
                startIcon={uploading ? <CircularProgress size={16} color="inherit" /> : <IconUpload size={18} />}
              >
                Upload invoice PDFs
              </Button>
            </>
          )}
          <Typography variant="body2" color="textSecondary">
            {invoices.length
              ? `${invoices.length} invoice${invoices.length === 1 ? '' : 's'} · latest ${dateLabel(invoices[0].invoice_date)}`
              : 'No invoices uploaded yet.'}
          </Typography>
          <Button
            variant="outlined"
            size="small"
            sx={{ ml: 'auto' }}
            onClick={doExport}
            disabled={exporting || !rows.length}
            startIcon={exporting ? <CircularProgress size={14} /> : <IconDownload size={14} />}
          >
            Download Excel
          </Button>
        </Box>
        {results && (
          <Box sx={{ mt: 1.5 }}>
            {results.map((r) => (
              <Alert key={r.filename} severity={r.ok ? (r.warnings?.length || r.no_mrp ? 'warning' : 'success') : 'error'} sx={{ mb: 0.5 }}>
                {r.ok ? (
                  <>
                    {r.filename}: invoice {r.invoice_no} of {dateLabel(r.invoice_date)}, SAP Ref {r.sap_ref || '—'} — {r.lines}{' '}
                    line{r.lines === 1 ? '' : 's'} {r.replaced ? 'replaced the earlier upload' : 'saved'}.
                    {r.no_mrp > 0 && ` ${r.no_mrp} line${r.no_mrp === 1 ? ' has' : 's have'} no MRP in the SKU master, so no Base Discount.`}
                    {(r.warnings || []).map((w) => ` ${w}`)}
                  </>
                ) : (
                  r.error
                )}
              </Alert>
            ))}
          </Box>
        )}
      </Paper>

      {error && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {error}
        </Alert>
      )}

      {loading ? (
        <Box py={4} textAlign="center">
          <CircularProgress size={24} />
        </Box>
      ) : rows.length === 0 ? (
        <Alert severity="info">{canUpload ? 'No invoices yet — upload Ebco’s tax invoice PDFs above.' : 'No invoices uploaded yet.'}</Alert>
      ) : (
        <Paper variant="outlined" sx={{ borderRadius: 2 }}>
          <Box display="flex" alignItems="center" gap={1} sx={{ px: 2, pt: 1.5 }}>
            <Typography variant="body2" color="textSecondary">
              {active.length ? `${shown.length} of ${rows.length} lines` : `${rows.length} lines`} · without GST ₹
              {nf2.format(totals.ex)} · with GST ₹{nf2.format(totals.inc)}
            </Typography>
            {active.length > 0 && (
              <Button size="small" onClick={() => setFilters({})}>
                Clear filters
              </Button>
            )}
          </Box>
          <TableContainer sx={{ maxHeight: '66vh' }}>
            <Table size="small" stickyHeader>
              <TableHead>
                <TableRow>
                  {COLS.map((c) => (
                    <TableCell key={c.key} align={c.align || 'left'} sx={{ verticalAlign: 'top', bgcolor: '#fff' }}>
                      <Box sx={{ fontWeight: 600, mb: 0.5, whiteSpace: 'nowrap' }}>{c.label}</Box>
                      <TextField
                        size="small"
                        variant="standard"
                        placeholder="Search"
                        value={filters[c.key] || ''}
                        onChange={(e) => setFilters((f) => ({ ...f, [c.key]: e.target.value }))}
                        inputProps={{ style: { textAlign: c.align || 'left' } }}
                        sx={{ minWidth: 70 }}
                        fullWidth
                      />
                    </TableCell>
                  ))}
                </TableRow>
              </TableHead>
              <TableBody>
                {shown.map((r) => (
                  <TableRow key={`${r.invoice_no}|${r.line_no}`} hover>
                    <TableCell sx={{ whiteSpace: 'nowrap' }}>{dateLabel(r.invoice_date)}</TableCell>
                    <TableCell>{r.invoice_no}</TableCell>
                    <TableCell>{r.sap_ref || '—'}</TableCell>
                    <TableCell>
                      <Box sx={{ fontWeight: 600 }}>{r.sku_code}</Box>
                      <Typography variant="caption" color="textSecondary">
                        {r.description}
                      </Typography>
                    </TableCell>
                    <TableCell align="right">{nfq.format(r.qty)}</TableCell>
                    <TableCell align="right" title={r.mrp ? `Rate ${nf2.format(r.rate)} ÷ MRP ${nf2.format(r.mrp)}` : 'No MRP in the SKU master'}>
                      {pct(r.base_disc)}
                    </TableCell>
                    <TableCell align="right">{pct(r.trade_disc)}</TableCell>
                    <TableCell align="right">{nf2.format(r.value_ex_gst)}</TableCell>
                    <TableCell align="right" title={`GST ${r.gst_pct}%`}>
                      {nf2.format(r.value_with_gst)}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        </Paper>
      )}
    </Box>
  );
};

export default PoCheck;
