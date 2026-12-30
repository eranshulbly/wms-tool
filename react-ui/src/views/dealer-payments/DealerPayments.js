import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  Dialog,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  Grid,
  IconButton,
  MenuItem,
  Paper,
  Switch,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography,
  useMediaQuery,
  useTheme,
} from '@material-ui/core';
import { IconDownload, IconFileInvoice, IconPlus, IconRefresh, IconUpload, IconX } from '@tabler/icons';
import {
  assignCheque,
  downloadOutstanding,
  errMsg,
  getScreen,
  reprocess,
  setReviewed,
  uploadTallyExport,
} from '../../services/dealerPaymentsService';
import { acceptsFile, wrongTypeText } from '../dms-uploads/DmsFeedUpload';
import PaymentForm from './PaymentForm';
import DealerDetail, {
  ActionChip, RemindChip, ChequeStatusChip, CHEQUE_STATUS, countedIn, OverdueList, pdcs, Received
} from './DealerDetail';
import CreditCapChip from '../../ui-component/CreditCapChip';
import BlacklistMark from '../../ui-component/BlacklistMark';

// The daily dealer screen (spec 4): who to chase, who to wait for (PDC), who is not due yet,
// who is clear.
// Tally O/S comes from the latest Outstanding export; Received, not in Tally from payments
// logged here and still OPEN; PDCs from the cheque system. Flags in Manual check never
// change a balance.

const inr = (v) =>
  v === null || v === undefined ? '—' : `₹${Number(v).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;
const fmtTime = (iso) => String(iso).slice(11, 16);
const fmtDate = (iso) =>
  iso ? new Date(`${String(iso).slice(0, 10)}T00:00:00`).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: '2-digit' }) : '—';
const fmtWhen = (iso) =>
  iso ? new Date(iso).toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' }) : '';


// Header filters on the dealer table.
const NO_FILTERS = { dealer: '', tally: '', received: '', pdc: '', effective: '', overdue: '', action: '' };
const FILTER_CELL = { py: 0.5, borderBottomWidth: 2 };
const FILTER_INPUT = { size: 'small', variant: 'standard', fullWidth: true };

// Whether `value` passes a number filter: ">50000", "<= 1,000", "=0", "10000-50000", or a
// plain number (matched as text, so "56" finds 56,000). Blank passes everything; a missing
// value counts as 0.
export const numberMatches = (expr, value) => {
  const e = String(expr || '').replace(/[₹,\s]/g, '').replace(/^days/i, '');
  if (!e) return true;
  const v = Number(value || 0);
  let m = /^(>=|<=|>|<|=)(-?\d+(?:\.\d+)?)$/.exec(e);
  if (m) {
    const n = Number(m[2]);
    return { '>': v > n, '<': v < n, '>=': v >= n, '<=': v <= n, '=': v === n }[m[1]];
  }
  m = /^(-?\d+(?:\.\d+)?)-(-?\d+(?:\.\d+)?)$/.exec(e);
  if (m) return v >= Number(m[1]) && v <= Number(m[2]);
  return String(Math.round(v * 100) / 100).includes(e);
};

export const FILES = [
  {
    key: 'outstanding',
    title: 'Tally Outstanding (Export 1)',
    hint: 'Tally → Bills Receivable, pending bills, 1-Apr to today',
    accept: '.xlsx',
    upload: (f) => uploadTallyExport('outstanding', f),
    describe: (u) => `as of ${fmtDate(u.as_of)} · ${u.row_count} bills`,
    done: (r) => `Loaded ${r.bills} pending bills as of ${fmtDate(r.as_of)} (grand total ${inr(r.grand_total)}).`,
  },
  {
    key: 'receipts',
    title: 'Receipt Register (Export 2)',
    hint: 'Last 60 days to today (first time: 1-Apr). Replaces every receipt dated in the file’s period.',
    accept: '.xlsx',
    upload: (f) => uploadTallyExport('receipts', f),
    describe: (u) => `${fmtDate(u.period_from)} to ${fmtDate(u.period_to)} · ${u.row_count} receipts`,
    done: (r) =>
      `Replaced receipts ${fmtDate(r.period_from)} to ${fmtDate(r.period_to)}: removed ${r.deleted}, loaded ${r.inserted}.`,
  },
];

// Laid out as the DMS uploads' UploadRow (dms-uploads/DmsFeedUpload.js): name, where the
// file comes from, the red Last Updated line, then one button — picking a file uploads it.
export const FileRow = ({ def, last, onDone }) => {
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const inputId = `tally-upload-${def.key}`;
  const upload = async (picked) => {
    if (!picked) return;
    setFile(picked);
    setMsg(null);
    if (!acceptsFile(picked, def.accept)) {
      setMsg({ severity: 'error', text: wrongTypeText(picked, def.accept), extra: [] });
      return;
    }
    setBusy(true);
    try {
      const res = await def.upload(picked);
      const r = res.result || {};
      const extra = [];
      if (r.new_dealers?.length) extra.push(`New dealers added from this file: ${r.new_dealers.join(', ')}.`);
      (r.warnings || []).forEach((w) => extra.push(w));
      setMsg({ severity: extra.length ? 'warning' : 'success', text: def.done(r), extra });
      setFile(null);
      onDone();
    } catch (err) {
      setMsg({ severity: 'error', text: errMsg(err, 'Upload failed — nothing was changed.'), extra: [] });
    } finally {
      setBusy(false);
    }
  };
  return (
    <Box py={1.5} sx={{ borderBottom: '1px solid #eef0f3' }}>
      <Grid container spacing={1} alignItems="center">
        <Grid item xs={12} sm={5}>
          <Typography variant="subtitle2">{def.title}</Typography>
          <Typography variant="caption" component="div" sx={{ color: '#7a869a' }}>{def.hint}</Typography>
          <Typography variant="caption" component="div" sx={{ color: '#b91c1c', fontWeight: 600 }}>
            Last Updated:{' '}
            {last
              ? `${fmtWhen(last.uploaded_on)}${last.uploaded_by ? ` by ${last.uploaded_by}` : ''} · ${def.describe(last)}`
              : 'Not uploaded yet'}
          </Typography>
        </Grid>
        <Grid item xs={12} sm={7}>
          <Box display="flex" alignItems="center" flexWrap="wrap" sx={{ gap: 1 }}>
            <label htmlFor={inputId}>
              <input id={inputId} type="file" accept={def.accept} style={{ display: 'none' }} disabled={busy}
                onChange={(e) => {
                  const picked = e.target.files?.[0] || null;
                  e.target.value = '';
                  upload(picked);
                }} />
              <Button component="span" size="small" variant="contained" disabled={busy}
                startIcon={busy ? <CircularProgress size={14} /> : <IconUpload size={14} />}>
                {busy ? 'Uploading…' : 'Upload file'}
              </Button>
            </label>
            {file && <Typography variant="body2" sx={{ fontFamily: 'monospace', fontSize: '0.85rem' }}>{file.name}</Typography>}
          </Box>
        </Grid>
      </Grid>
      {msg && (
        <Alert severity={msg.severity} onClose={() => setMsg(null)} sx={{ mt: 1 }}>
          {msg.text}
          {msg.extra.map((t) => (
            <div key={t}>{t}</div>
          ))}
        </Alert>
      )}
    </Box>
  );
};

// An Unmapped cheque fits more than one dealer: pick whose it is. The choice holds for later
// cheques under the same party name too (service.assign_cheque).
const AssignCell = ({ item, onChanged }) => {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const pick = async (dealerId) => {
    if (!dealerId) return;
    setBusy(true);
    setErr('');
    try {
      await assignCheque(item.id, dealerId);
      onChanged();
    } catch (e) {
      setErr(errMsg(e, 'Could not assign the cheque.'));
      setBusy(false);
    }
  };
  return (
    <Box>
      <Typography variant="body2">{item.details.party_name}</Typography>
      <TextField select size="small" label="Assign to" value="" disabled={busy}
        onChange={(e) => pick(e.target.value)} sx={{ mt: 1, minWidth: 220 }}
        helperText={err || 'Later cheques from this name go there too'} error={!!err}>
        {item.details.candidates.map((c) => (
          <MenuItem key={c.dealer_id} value={c.dealer_id}>{c.label}</MenuItem>
        ))}
      </TextField>
    </Box>
  );
};

const ReviewCell = ({ item, onChanged }) => {
  const [note, setNote] = useState(item.review_note || '');
  const [busy, setBusy] = useState(false);
  const toggle = async (reviewed) => {
    setBusy(true);
    try {
      await setReviewed(item.id, reviewed, note);
      onChanged();
    } finally {
      setBusy(false);
    }
  };
  return (
    <Box display="flex" alignItems="center" sx={{ gap: 1 }}>
      <TextField size="small" placeholder="Note (optional)" value={note} onChange={(e) => setNote(e.target.value)}
        inputProps={{ maxLength: 500 }} sx={{ minWidth: 140 }} />
      <FormControlLabel
        control={<Switch size="small" checked={item.reviewed} disabled={busy} onChange={(e) => toggle(e.target.checked)} />}
        label="Reviewed"
      />
    </Box>
  );
};

// Total of one money column over these rows.
const sumOf = (rows, key) => rows.reduce((t, r) => t + Number(r[key] || 0), 0);

const DealerPayments = () => {
  const theme = useTheme();
  const phone = useMediaQuery(theme.breakpoints.down('sm'));
  const [screen, setScreen] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [showReviewed, setShowReviewed] = useState(false);
  const [logOpen, setLogOpen] = useState(false);
  const [detail, setDetail] = useState(null); // {id, label} of the dealer opened
  const [chequesOpen, setChequesOpen] = useState(false);
  const [chequeStatus, setChequeStatus] = useState('');
  const [downloading, setDownloading] = useState(false);
  const [filters, setFilters] = useState(NO_FILTERS);
  const setFilter = (key) => (e) => setFilters((f) => ({ ...f, [key]: e.target.value }));

  const download = async (ageing = false) => {
    setDownloading(ageing ? 'ageing' : 'bills');
    try {
      await downloadOutstanding(ageing);
    } catch (e) {
      setError(errMsg(e, 'Could not download the Outstanding file.'));
    } finally {
      setDownloading(false);
    }
  };

  // wareops (the cheque system) is read only on the first load, when the tile is opened;
  // later reloads reuse the cheques read then.
  const firstLoad = useRef(true);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    const readCheques = firstLoad.current;
    firstLoad.current = false;
    try {
      setScreen(await getScreen(showReviewed, readCheques));
    } catch (e) {
      setError(errMsg(e, 'Could not load the dealer screen.'));
    } finally {
      setLoading(false);
    }
  }, [showReviewed]);

  useEffect(() => {
    load();
  }, [load]);

  const refresh = async () => {
    setLoading(true);
    try {
      await reprocess();
    } catch (e) {
      setError(errMsg(e, 'Could not re-run the matching.'));
    }
    load();
  };

  const s = screen || {};
  const allRows = s.rows || [];
  // The filters in the table header, all applied together.
  const active = Object.values(filters).some((v) => String(v).trim());
  const rows = active
    ? allRows.filter((r) => {
        const words = filters.dealer.trim().toLowerCase().split(/\s+/).filter(Boolean);
        const hay = `${r.dealer} ${r.dealer_id} ${(r.executives || []).join(' ')}`.toLowerCase();
        return words.every((w) => hay.includes(w))
          && numberMatches(filters.tally, r.tally_os)
          && numberMatches(filters.received, r.received_not_in_tally)
          && numberMatches(filters.pdc, r.pdc_amount)
          && numberMatches(filters.effective, r.effective_os)
          && numberMatches(filters.overdue, r.oldest_overdue_days)
          && (!filters.action || (filters.action === 'REMIND' ? r.remind : r.action === filters.action));
      })
    : allRows;
  const cheque = s.cheque_system || {};

  return (
    <Box>
      <Box display="flex" alignItems="center" flexWrap="wrap" sx={{ gap: 1, mb: 1 }}>
        <Box flexGrow={1}>
          <Typography variant="h3">Dealer Payments</Typography>
          <Typography variant="body2" sx={{ color: '#b91c1c', fontWeight: 600 }}>
            Tally as of: {fmtDate(s.tally_as_of)} · Vouchers loaded to: {fmtDate(s.vouchers_loaded_to)}
          </Typography>
        </Box>
        <Button variant="contained" disableElevation startIcon={<IconPlus size={16} />} onClick={() => setLogOpen(true)}>
          Log payment
        </Button>
        <Button variant="outlined" startIcon={<IconFileInvoice size={16} />} onClick={() => setChequesOpen(true)}>
          PDC cheques{s.cheques ? ` (${s.cheques.length})` : ''}
        </Button>
        <Button variant="outlined" startIcon={downloading === 'bills' ? <CircularProgress size={14} /> : <IconDownload size={16} />}
          onClick={() => download(false)} disabled={!!downloading || !s.tally_as_of}>
          Download outstanding
        </Button>
        <Button variant="outlined" startIcon={downloading === 'ageing' ? <CircularProgress size={14} /> : <IconDownload size={16} />}
          onClick={() => download(true)} disabled={!!downloading || !s.tally_as_of}
          title="As Tally's Group Outstandings: one line per dealer, Debit and Credit by age">
          Download ageing
        </Button>
        <Button variant="outlined" startIcon={loading ? <CircularProgress size={14} /> : <IconRefresh size={16} />}
          onClick={refresh} disabled={loading}>
          Refresh
        </Button>
      </Box>
      {error && <Alert severity="error" sx={{ mb: 1 }}>{error}</Alert>}

      {/* Totals of the dealers in the table below (with its filters, when any). */}
      <Grid container spacing={2} sx={{ mb: 2 }}>
        {[
          ['Tally O/S', sumOf(rows, 'tally_os')],
          ['Effective O/S', sumOf(rows, 'effective_os')],
          ['Effective O/S over 30 days', sumOf(rows, 'over_30')]
        ].map(([label, value]) => (
          <Grid item xs={12} sm={4} key={label}>
            <Paper variant="outlined" sx={{ p: 2, borderRadius: 2, height: '100%' }}>
              <Typography variant="body2" color="textSecondary">
                {label}
                {active ? ' (filtered)' : ''}
              </Typography>
              <Typography variant="h3" sx={{ mt: 0.5 }}>{inr(value)}</Typography>
              <Typography variant="caption" color="textSecondary">
                {rows.length} dealer{rows.length === 1 ? '' : 's'}
              </Typography>
            </Paper>
          </Grid>
        ))}
      </Grid>
      {cheque.error && <Alert severity="warning" sx={{ mb: 1 }}>{cheque.error}</Alert>}

      <Paper variant="outlined" sx={{ p: 2, borderRadius: 2, mb: 2 }}>
        <Box display="flex" alignItems="center" sx={{ mb: 1 }}>
          <Typography variant="subtitle1" sx={{ fontWeight: 600, flexGrow: 1 }}>
            Manual check {(s.manual_checks || []).length ? <Chip size="small" label={(s.manual_checks || []).length} /> : null}
          </Typography>
          <FormControlLabel control={<Switch size="small" checked={showReviewed} onChange={(e) => setShowReviewed(e.target.checked)} />}
            label="Show reviewed" />
        </Box>
        <Typography variant="caption" color="textSecondary" component="div" sx={{ mb: 1 }}>
          Flags for a person to look at. They never change a balance.
        </Typography>
        {!(s.manual_checks || []).length ? (
          <Typography variant="body2" color="textSecondary">Nothing to check.</Typography>
        ) : (
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell sx={{ fontWeight: 600 }}>Type</TableCell>
                  <TableCell sx={{ fontWeight: 600 }}>Dealer</TableCell>
                  <TableCell sx={{ fontWeight: 600 }}>Voucher(s)</TableCell>
                  <TableCell sx={{ fontWeight: 600 }}>Dates</TableCell>
                  <TableCell sx={{ fontWeight: 600 }}>Amounts</TableCell>
                  <TableCell sx={{ fontWeight: 600 }}>Reason</TableCell>
                  <TableCell />
                </TableRow>
              </TableHead>
              <TableBody>
                {(s.manual_checks || []).map((m) => (
                  <TableRow key={m.id} sx={m.reviewed ? { opacity: 0.6 } : undefined}>
                    <TableCell sx={{ whiteSpace: 'nowrap' }}>{m.type_label}</TableCell>
                    <TableCell>
                      {m.flag_type === 'unmapped_cheque' && !m.reviewed && (m.details.candidates || []).length ? (
                        <AssignCell item={m} onChanged={load} />
                      ) : m.dealer_name ? (
                        `${m.dealer_name}${m.town ? ` (${m.town})` : ''}`
                      ) : (
                        m.details.party_name || '—'
                      )}
                    </TableCell>
                    <TableCell>{(m.details.vouchers || []).join(', ') || '—'}</TableCell>
                    <TableCell sx={{ whiteSpace: 'nowrap' }}>{(m.details.dates || []).filter(Boolean).map(fmtDate).join(', ') || '—'}</TableCell>
                    <TableCell sx={{ whiteSpace: 'nowrap' }}>{(m.details.amounts || []).filter((a) => a !== null).map(inr).join(', ') || '—'}</TableCell>
                    <TableCell>{m.reason}</TableCell>
                    <TableCell><ReviewCell item={m} onChanged={load} /></TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        )}
      </Paper>

      {active && (
        <Box display="flex" alignItems="center" sx={{ gap: 1, mb: 0.5 }}>
          <Typography variant="body2" color="textSecondary">{rows.length} of {allRows.length} dealers</Typography>
          <Button size="small" onClick={() => setFilters(NO_FILTERS)}>Clear filters</Button>
        </Box>
      )}
      <TableContainer component={Paper} variant="outlined" sx={{ borderRadius: 2, mb: 2 }}>
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell sx={{ fontWeight: 600 }}>Dealer</TableCell>
              <TableCell align="right" sx={{ fontWeight: 600 }}>Tally O/S</TableCell>
              <TableCell align="right" sx={{ fontWeight: 600 }}>Received, not in Tally</TableCell>
              <TableCell align="right" sx={{ fontWeight: 600 }}>
                PDCs held{cheque.connected === false ? ' *' : ''}
              </TableCell>
              <TableCell align="right" sx={{ fontWeight: 600 }}>Effective O/S</TableCell>
              <TableCell align="right" sx={{ fontWeight: 600 }}>Overdue (amount · days)</TableCell>
              <TableCell sx={{ fontWeight: 600 }}>Action</TableCell>
            </TableRow>
            {/* One filter per column. Amounts and days take >, <, >=, <=, = or a range a-b. */}
            <TableRow>
              <TableCell sx={FILTER_CELL}>
                <TextField {...FILTER_INPUT} placeholder="Name, town, ID or DSR" value={filters.dealer} onChange={setFilter('dealer')} />
              </TableCell>
              {[['tally', '>50000'], ['received', '>0'], ['pdc', '>0'], ['effective', '>50000'], ['overdue', 'days >30']].map(([key, hint]) => (
                <TableCell key={key} sx={FILTER_CELL} align="right">
                  <TextField {...FILTER_INPUT} placeholder={hint} value={filters[key]} onChange={setFilter(key)}
                    inputProps={{ style: { textAlign: 'right' } }} />
                </TableCell>
              ))}
              <TableCell sx={FILTER_CELL}>
                <TextField {...FILTER_INPUT} select value={filters.action} onChange={setFilter('action')}
                  SelectProps={{ displayEmpty: true }}>
                  <MenuItem value="">All</MenuItem>
                  {['CHASE', 'WAIT', 'CLEAR'].map((a) => (
                    <MenuItem key={a} value={a}>{a}</MenuItem>
                  ))}
                  <MenuItem value="REMIND">REMIND (not due, bill 20+ days old)</MenuItem>
                </TextField>
              </TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {loading && !screen && (
              <TableRow>
                <TableCell colSpan={7} align="center" sx={{ py: 4 }}><CircularProgress size={24} /></TableCell>
              </TableRow>
            )}
            {screen && !rows.length && (
              <TableRow>
                <TableCell colSpan={7} align="center" sx={{ py: 4, color: 'text.secondary' }}>
                  {active && allRows.length ? 'No dealer matches the filters.'
                    : s.dealer_count ? 'No active dealers to show.' : 'Upload the Tally files under Dealer Payments → Outstanding to start: dealers are created from them.'}
                </TableCell>
              </TableRow>
            )}
            {rows.map((r) => (
              <TableRow key={r.dealer_id} hover sx={{ cursor: 'pointer', ...(r.remind ? { bgcolor: '#fff7e6' } : {}) }}
                onClick={() => setDetail({ id: r.dealer_id, label: r.dealer })}>
                <TableCell>
                  <Box component="span" sx={{ color: 'primary.main', fontWeight: 500 }}>{r.dealer}</Box><BlacklistMark name={r.dealer} townInBrackets />
                  <Box sx={{ fontSize: 12, color: 'text.secondary' }}>
                    {r.executives?.length ? r.executives.join(', ') : 'No DSR'}
                  </Box>
                  {r.cap_status && (
                    <Box sx={{ mt: 0.5 }}>
                      <CreditCapChip status={r.cap_status} cap={r.credit_cap} owed={r.effective_os} showWithin />
                    </Box>
                  )}
                </TableCell>
                <TableCell align="right">{inr(r.tally_os)}</TableCell>
                <TableCell align="right"><Received s={r} /></TableCell>
                <TableCell align="right">
                  {r.pdc_count ? (
                    <>
                      <Box component="span" sx={{ fontWeight: 600, whiteSpace: 'nowrap' }}>{pdcs(r.pdc_count)} · {inr(r.pdc_amount)}</Box>
                      <Typography variant="caption" color="textSecondary" component="div">next {fmtDate(r.next_pdc_date)}</Typography>
                    </>
                  ) : '—'}
                </TableCell>
                <TableCell align="right" sx={{ fontWeight: 600 }}>{inr(r.effective_os)}</TableCell>
                <TableCell align="right"><OverdueList overdue={r.overdue} /></TableCell>
                <TableCell>
                  <ActionChip r={r} />
                  <RemindChip r={r} />
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>
      {cheque.connected === false && (
        <Typography variant="caption" color="textSecondary" component="div" sx={{ mb: 2 }}>
          * The cheque system could not be read, so PDCs held is empty for every dealer.
        </Typography>
      )}
      {cheque.connected && (
        <Typography variant="caption" color="textSecondary" component="div" sx={{ mb: 2 }}>
          PDCs from {cheque.name}{cheque.read_at ? `, read at ${fmtTime(cheque.read_at)} when this page was opened` : ''}:{' '}
          {cheque.cheques || 0} cheque(s) matched to {s.company_name || 'our'} dealers
          {cheque.other_parties ? `; cheques from ${cheque.other_parties} other parties (not ${s.company_name || 'our'} dealers) skipped` : ''}.
        </Typography>
      )}


      <Dialog open={!!detail} onClose={() => setDetail(null)} fullScreen={phone} fullWidth maxWidth="lg">
        <DialogTitle sx={{ display: 'flex', alignItems: 'center' }}>
          <Box flexGrow={1}>{detail?.label}</Box>
          <IconButton onClick={() => setDetail(null)} size="small"><IconX size={18} /></IconButton>
        </DialogTitle>
        <DialogContent>{detail && <DealerDetail dealerId={detail.id} />}</DialogContent>
      </Dialog>

      <Dialog open={chequesOpen} onClose={() => setChequesOpen(false)} fullScreen={phone} fullWidth maxWidth="lg">
        <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <Box flexGrow={1}>PDC cheques of {s.company_name || 'our'} dealers</Box>
          <TextField select size="small" label="Status" value={chequeStatus} onChange={(e) => setChequeStatus(e.target.value)}
            sx={{ minWidth: 140 }} SelectProps={{ displayEmpty: true }} InputLabelProps={{ shrink: true }}>
            <MenuItem value="">All</MenuItem>
            {Object.entries(CHEQUE_STATUS).map(([k, v]) => <MenuItem key={k} value={k}>{v.label}</MenuItem>)}
          </TextField>
          <IconButton onClick={() => setChequesOpen(false)} size="small"><IconX size={18} /></IconButton>
        </DialogTitle>
        <DialogContent>
          <Typography variant="caption" color="textSecondary" component="div" sx={{ mb: 1 }}>
            {cheque.error || (cheque.read_at ? `Read from ${cheque.name} at ${fmtTime(cheque.read_at)} when this page was opened.` : '')}
            {' '}Click a dealer to open it.
          </Typography>
          <TableContainer component={Paper} variant="outlined" sx={{ borderRadius: 2 }}>
            <Table size="small">
              <TableHead>
                <TableRow>
                  {['Cheque date', 'Dealer', 'Cheque no.', 'Bank', 'Amount', 'Status', 'Counted in'].map((h) => (
                    <TableCell key={h} align={h === 'Amount' ? 'right' : 'left'} sx={{ fontWeight: 600, whiteSpace: 'nowrap' }}>{h}</TableCell>
                  ))}
                </TableRow>
              </TableHead>
              <TableBody>
                {(s.cheques || []).filter((c) => !chequeStatus || c.status === chequeStatus).map((c) => (
                  <TableRow key={`${c.cheque_no}-${c.bank}`} hover sx={{ cursor: 'pointer' }}
                    onClick={() => setDetail({ id: c.dealer_id, label: c.dealer })}>
                    <TableCell sx={{ whiteSpace: 'nowrap' }}>{fmtDate(c.cheque_date)}</TableCell>
                    <TableCell sx={{ color: 'primary.main' }}>{c.dealer}<BlacklistMark name={c.dealer} townInBrackets /></TableCell>
                    <TableCell>
                      {c.cheque_no}
                      {c.logged && <Typography variant="caption" color="textSecondary" component="div">Logged on Log Payment, not in wareops</Typography>}
                    </TableCell>
                    <TableCell>{c.bank || '—'}</TableCell>
                    <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>{inr(c.amount)}</TableCell>
                    <TableCell><ChequeStatusChip c={c} /></TableCell>
                    <TableCell>
                      {countedIn(c)}
                      {c.boo_ref && <Typography variant="caption" color="error" component="div">Reversed in Tally by {c.boo_ref}</Typography>}
                    </TableCell>
                  </TableRow>
                ))}
                {!(s.cheques || []).filter((c) => !chequeStatus || c.status === chequeStatus).length && (
                  <TableRow><TableCell colSpan={7} sx={{ color: 'text.secondary' }}>No cheques.</TableCell></TableRow>
                )}
              </TableBody>
            </Table>
          </TableContainer>
        </DialogContent>
      </Dialog>

      <Dialog open={logOpen} onClose={() => setLogOpen(false)} fullScreen={phone} fullWidth maxWidth="sm">
        <DialogTitle sx={{ display: 'flex', alignItems: 'center' }}>
          <Box flexGrow={1}>Log payment</Box>
          <IconButton onClick={() => setLogOpen(false)} size="small"><IconX size={18} /></IconButton>
        </DialogTitle>
        <DialogContent>
          <Box pt={1}>
            <PaymentForm onSaved={load} />
          </Box>
        </DialogContent>
      </Dialog>
    </Box>
  );
};

export default DealerPayments;
