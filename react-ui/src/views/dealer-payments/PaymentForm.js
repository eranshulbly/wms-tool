import React, { useEffect, useRef, useState } from 'react';
import {
  Alert,
  Autocomplete,
  Box,
  Button,
  CircularProgress,
  IconButton,
  InputAdornment,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from '@material-ui/core';
import { IconCalendar, IconPhoto } from '@tabler/icons';
import { errMsg, getDealers, logPayment } from '../../services/dealerPaymentsService';

// Log a dealer payment the moment you hear of it (spec 2.4). Built to fill in under ten
// seconds on a phone: the dealer search has focus, choosing a dealer moves to the amount,
// the mode remembers the last one used and the date is today. Reference, note and proof
// are optional and sit below the Save button.

const MODE_KEY = 'dpt.lastMode';

const todayIso = () => {
  const d = new Date(Date.now() + 5.5 * 3600 * 1000); // IST
  return d.toISOString().slice(0, 10);
};

// The payment date is shown and typed day first, with the month as a name ("9 Dec 2026"),
// whatever language the computer is set to. The browser's own date box follows the
// computer's setting, so on an English (US) machine 9/12/2026 was read as 12 September.
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

const fmtDay = (iso) => {
  const [y, m, d] = (iso || '').split('-').map(Number);
  return y && m && d ? `${d} ${MONTHS[m - 1]} ${y}` : '';
};

// Day first: "9/12/2026", "9-12-26", "9.12", "9 Dec", "9 dec 2026", "9 December 2026".
// No year means this year. Returns YYYY-MM-DD, or '' when it is not a real date.
const parseDay = (text) => {
  const m = /^\s*(\d{1,2})\s*[/\-. ]\s*(\d{1,2}|[a-z]{3,})\.?\s*(?:[/\-., ]\s*(\d{2}|\d{4}))?\s*$/i.exec(text || '');
  if (!m) return '';
  const day = Number(m[1]);
  let month = Number(m[2]);
  if (Number.isNaN(month)) month = MONTHS.findIndex((n) => m[2].toLowerCase().startsWith(n.toLowerCase())) + 1;
  let year = m[3] ? Number(m[3]) : Number(todayIso().slice(0, 4));
  if (year < 100) year += 2000;
  const d = new Date(Date.UTC(year, month - 1, day));
  if (!month || d.getUTCFullYear() !== year || d.getUTCMonth() !== month - 1 || d.getUTCDate() !== day) return '';
  return d.toISOString().slice(0, 10);
};

const readMode = () => {
  try {
    return localStorage.getItem(MODE_KEY) || 'BT';
  } catch (_) {
    return 'BT';
  }
};

const dealerLabel = (d) => (d ? `${d.dealer_name}${d.town ? ` (${d.town})` : ''}` : '');

const PaymentForm = ({ onSaved, compact = false }) => {
  const [dealers, setDealers] = useState([]);
  const [loadError, setLoadError] = useState('');
  const [dealer, setDealer] = useState(null);
  const [mode, setMode] = useState(readMode);
  const [amount, setAmount] = useState('');
  const [paymentDate, setPaymentDate] = useState(todayIso);
  const [dateText, setDateText] = useState(() => fmtDay(todayIso()));
  const pickerRef = useRef(null);
  const [reference, setReference] = useState('');
  const [chequeNo, setChequeNo] = useState('');
  const [bank, setBank] = useState('');
  const [chequeText, setChequeText] = useState('');
  const chequeDate = parseDay(chequeText);
  const isCheque = mode === 'CHEQUE';
  const [note, setNote] = useState('');
  const [proof, setProof] = useState(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [saved, setSaved] = useState(null);
  const amountRef = useRef(null);
  const dealerRef = useRef(null);

  useEffect(() => {
    getDealers()
      .then((res) => setDealers((res.dealers || []).filter((d) => d.active)))
      .catch((e) => setLoadError(errMsg(e, 'Could not load the dealer list.')));
  }, []);

  const reset = () => {
    setDealer(null);
    setAmount('');
    setReference('');
    setChequeNo('');
    setBank('');
    setChequeText('');
    setNote('');
    setProof(null);
    setPaymentDate(todayIso());
    setDateText(fmtDay(todayIso()));
    setTimeout(() => dealerRef.current && dealerRef.current.focus(), 0);
  };

  const submit = async (e) => {
    e.preventDefault();
    if (!dealer) {
      setError('Choose the dealer.');
      return;
    }
    if (!parseDay(dateText)) {
      setError('Enter the payment date day first, e.g. 9/12/2026 or 9 Dec.');
      return;
    }
    if (isCheque && (!chequeNo.trim() || !chequeDate)) {
      setError('Enter the cheque number and the date written on the cheque.');
      return;
    }
    setSaving(true);
    setError('');
    try {
      const res = await logPayment(
        {
          dealer_id: dealer.dealer_id,
          mode,
          amount,
          payment_date: paymentDate,
          reference,
          note,
          ...(isCheque ? { cheque_no: chequeNo.trim(), bank: bank.trim(), cheque_date: chequeDate } : {})
        },
        proof
      );
      try {
        localStorage.setItem(MODE_KEY, mode);
      } catch (_) {
        /* a remembered mode is a convenience only */
      }
      setSaved(res.payment);
      reset();
      if (onSaved) onSaved(res.payment);
    } catch (err) {
      setError(errMsg(err, 'Could not save the payment.'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Box component="form" onSubmit={submit} sx={{ display: 'flex', flexDirection: 'column', gap: 1.5 }}>
      {loadError && <Alert severity="error">{loadError}</Alert>}
      {saved && (
        <Alert severity={saved.status === 'POSTED' ? 'success' : 'info'} onClose={() => setSaved(null)}>
          Saved: {saved.dealer_name} · ₹{Number(saved.amount).toLocaleString('en-IN')} · {saved.mode}.{' '}
          {saved.status === 'POSTED'
            ? `Already in Tally (receipt ${saved.matched_vch_no}) — POSTED.`
            : saved.status === 'BOUNCED'
            ? `Tally shows it reversed (${saved.bounced_by_ref}) — BOUNCED.`
            : saved.mode === 'CHEQUE'
            ? 'Counted with the PDCs until Tally posts it; if wareops has the same cheque, only wareops\'s is counted.'
            : 'OPEN until Tally posts it.'}
        </Alert>
      )}
      <Autocomplete
        options={dealers}
        value={dealer}
        onChange={(_, v) => {
          setDealer(v);
          if (v) setTimeout(() => amountRef.current && amountRef.current.focus(), 0);
        }}
        getOptionLabel={dealerLabel}
        isOptionEqualToValue={(o, v) => o.dealer_id === v.dealer_id}
        filterOptions={(opts, { inputValue }) => {
          const q = inputValue.trim().toLowerCase();
          if (!q) return opts;
          return opts.filter((o) => `${o.dealer_name} ${o.town} ${o.dealer_id}`.toLowerCase().includes(q));
        }}
        renderInput={(params) => (
          <TextField {...params} inputRef={dealerRef} label="Dealer" autoFocus required size={compact ? 'small' : 'medium'} />
        )}
      />
      <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap' }}>
        <ToggleButtonGroup
          exclusive
          color="primary"
          value={mode}
          onChange={(_, v) => v && setMode(v)}
          size={compact ? 'small' : 'medium'}
        >
          <ToggleButton value="BT">BT (NEFT/RTGS/UPI)</ToggleButton>
          <ToggleButton value="CASH">Cash</ToggleButton>
          <ToggleButton value="CHEQUE">Cheque</ToggleButton>
        </ToggleButtonGroup>
        <TextField
          inputRef={amountRef}
          label="Amount (₹)"
          value={amount}
          onChange={(e) => setAmount(e.target.value.replace(/[^\d.]/g, ''))}
          inputProps={{ inputMode: 'decimal' }}
          required
          size={compact ? 'small' : 'medium'}
          sx={{ flex: '1 1 140px' }}
        />
        <TextField
          label={isCheque ? 'Received on' : 'Payment date'}
          value={dateText}
          onChange={(e) => {
            setDateText(e.target.value);
            setPaymentDate(parseDay(e.target.value));
          }}
          // Typed 9/12/2026 settles to "9 Dec 2026" once you leave the box.
          onBlur={() => paymentDate && setDateText(fmtDay(paymentDate))}
          error={!!dateText && !paymentDate}
          helperText={
            !dateText ? 'Day first, e.g. 9/12/2026' : paymentDate ? fmtDay(paymentDate) : 'Not a date — type it day first, e.g. 9/12/2026'
          }
          InputLabelProps={{ shrink: true }}
          InputProps={{
            endAdornment: (
              <InputAdornment position="end">
                <IconButton
                  size="small"
                  aria-label="Pick the date from a calendar"
                  onClick={() => {
                    const el = pickerRef.current;
                    if (!el) return;
                    if (el.showPicker) el.showPicker();
                    else el.click();
                  }}
                >
                  <IconCalendar size={18} />
                </IconButton>
                {/* The browser calendar, hidden: only its pop-up is used, so its number
                    layout never shows. */}
                <input
                  ref={pickerRef}
                  type="date"
                  value={paymentDate || ''}
                  onChange={(e) => {
                    setPaymentDate(e.target.value);
                    setDateText(fmtDay(e.target.value));
                  }}
                  tabIndex={-1}
                  aria-hidden="true"
                  style={{ position: 'absolute', right: 0, bottom: 0, width: 0, height: 0, opacity: 0, border: 0, padding: 0 }}
                />
              </InputAdornment>
            )
          }}
          required
          size={compact ? 'small' : 'medium'}
          sx={{ flex: '1 1 150px' }}
        />
      </Box>
      {isCheque && (
        <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap' }}>
          <TextField
            label="Cheque no."
            value={chequeNo}
            onChange={(e) => setChequeNo(e.target.value.replace(/[^\d]/g, ''))}
            inputProps={{ inputMode: 'numeric', maxLength: 32 }}
            required
            size={compact ? 'small' : 'medium'}
            sx={{ flex: '1 1 140px' }}
          />
          <TextField
            label="Cheque date"
            value={chequeText}
            onChange={(e) => setChequeText(e.target.value)}
            onBlur={() => chequeDate && setChequeText(fmtDay(chequeDate))}
            error={!!chequeText && !chequeDate}
            helperText={!chequeText ? 'Date written on the cheque, day first' : chequeDate ? fmtDay(chequeDate) : 'Not a date — day first, e.g. 15/1/2027'}
            InputLabelProps={{ shrink: true }}
            required
            size={compact ? 'small' : 'medium'}
            sx={{ flex: '1 1 150px' }}
          />
          <TextField
            label="Bank"
            value={bank}
            onChange={(e) => setBank(e.target.value)}
            inputProps={{ maxLength: 128 }}
            size={compact ? 'small' : 'medium'}
            sx={{ flex: '1 1 140px' }}
          />
        </Box>
      )}
      {error && <Alert severity="error">{error}</Alert>}
      <Button
        type="submit"
        variant="contained"
        size="large"
        disableElevation
        disabled={saving || !dealer || !amount || (isCheque && (!chequeNo || !chequeDate))}
        startIcon={saving ? <CircularProgress size={16} color="inherit" /> : null}
      >
        {saving ? 'Saving…' : 'Save payment'}
      </Button>
      <Typography variant="caption" color="textSecondary">
        Optional
      </Typography>
      <TextField
        label={isCheque ? 'Reference' : 'Reference (UTR)'}
        value={reference}
        onChange={(e) => setReference(e.target.value)}
        size="small"
        inputProps={{ maxLength: 64 }}
      />
      <TextField label="Note" value={note} onChange={(e) => setNote(e.target.value)} size="small" inputProps={{ maxLength: 500 }} />
      <Button component="label" variant="outlined" size="small" startIcon={<IconPhoto size={16} />} sx={{ alignSelf: 'flex-start' }}>
        {proof ? `Proof: ${proof.name}` : 'Add proof photo'}
        <input hidden type="file" accept="image/*" capture="environment" onChange={(e) => setProof(e.target.files?.[0] || null)} />
      </Button>
    </Box>
  );
};

export default PaymentForm;
