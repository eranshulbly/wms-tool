import React, { Fragment, useCallback, useEffect, useMemo, useState } from 'react';
import PropTypes from 'prop-types';
import { useSelector } from 'react-redux';
import {
  Alert,
  Autocomplete,
  Box,
  Button,
  Chip,
  CircularProgress,
  IconButton,
  MenuItem,
  Paper,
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
import { IconChevronDown, IconChevronRight, IconPencil, IconTrash } from '@tabler/icons';
import { errMsg, getWarningDealers, setCreditCap, setDealerNote } from '../../services/dealerPaymentsService';
import CreditCapChip from '../../ui-component/CreditCapChip';
import { refreshBlacklist } from '../../ui-component/BlacklistMark';
import { fmtDate, inr } from './DealerDetail';

// Admin → Warning Dealers: the dealers an admin has given a credit cap — the most
// their Effective O/S (Tally outstanding less payments not in Tally yet) may be; 0 =
// blacklisted. Blacklisted and over-cap dealers are flagged here, on Dealer Payments and on
// Order Fulfilment. Effective O/S is worked out afresh each time the page opens (cheques read
// then too) — sales/dealer_payments rules.warning_dealers. Only an admin sets caps, and
// writes the note beside each (why it is capped, what was agreed — service.set_dealer_note).

const ALL = '__all__';
const NONE = '__none__';
const WARN = 'warn';
const CAPPED = 'capped';

const execLabel = (w) => (w.executives.length ? w.executives.join(', ') : 'Unassigned');

const PdcList = ({ w }) =>
  w.pdcs.length ? (
    <Box>
      {w.pdcs.map((c) => (
        <Box key={`${c.cheque_no}-${c.bank}`} sx={{ whiteSpace: 'nowrap' }}>
          PDC dated {fmtDate(c.cheque_date)}, {inr(c.amount)}
        </Box>
      ))}
    </Box>
  ) : (
    <Typography variant="body2" color="textSecondary">
      None
    </Typography>
  );

PdcList.propTypes = { w: PropTypes.object.isRequired };

const COLS = ['Dealer', 'Sales executive', 'Credit cap', 'Effective O/S', 'Over the cap by', 'Oldest unpaid bill', 'PDCs held', 'Notes', 'Set by'];
const RIGHT = new Set([2, 3, 4, 5]);

const WarningDealers = () => {
  const { user } = useSelector((state) => state.account);
  const isAdmin = user?.role === 'admin';
  const [rep, setRep] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [show, setShow] = useState(WARN);
  const [exec, setExec] = useState(ALL);
  const [search, setSearch] = useState('');
  const [open, setOpen] = useState({});
  const [pick, setPick] = useState(null); // the dealer in the Set credit cap box
  const [amount, setAmount] = useState('');
  const [note, setNote] = useState('');
  const [saving, setSaving] = useState(false);
  const [toast, setToast] = useState('');

  const load = useCallback((first) => {
    setLoading(true);
    getWarningDealers(first)
      .then((r) => {
        setRep(r);
        setError('');
      })
      .catch((e) => setError(errMsg(e, 'Could not work out the Warning Dealers.')))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => load(true), [load]);

  const dealers = useMemo(() => rep?.dealers || [], [rep]);
  const capOf = useMemo(() => Object.fromEntries(dealers.map((w) => [w.dealer_id, w])), [dealers]);
  const warnings = useMemo(() => dealers.filter((w) => w.status === 'blacklisted' || w.status === 'over_cap'), [dealers]);

  const execs = useMemo(() => {
    const names = new Set();
    dealers.forEach((w) => w.executives.forEach((e) => names.add(e)));
    return [...names].sort((a, b) => a.localeCompare(b));
  }, [dealers]);

  const rows = useMemo(() => {
    const term = search.trim().toLowerCase();
    return (show === WARN ? warnings : dealers).filter(
      (w) =>
        (exec === ALL || (exec === NONE ? !w.executives.length : w.executives.includes(exec))) &&
        (!term || w.dealer.toLowerCase().includes(term))
    );
  }, [dealers, warnings, show, exec, search]);

  // The cap a listed dealer has now (null: none — it may be listed for its note alone).
  const capNow = (dealerId) => {
    const c = capOf[dealerId]?.cap;
    return c === null || c === undefined ? null : Number(c);
  };

  const choose = (d) => {
    setPick(d);
    const w = d && capOf[d.dealer_id];
    const c = d ? capNow(d.dealer_id) : null;
    setAmount(c === null ? '' : String(c));
    setNote(w?.note || '');
  };

  // Run the writes one after another, then reload. `steps`: functions returning a promise.
  const run = (steps, done) => {
    setSaving(true);
    steps
      .reduce((p, step) => p.then(step), Promise.resolve())
      .then(() => {
        setToast(done);
        setPick(null);
        setAmount('');
        setNote('');
        load(false);
        refreshBlacklist();
      })
      .catch((e) => setToast(errMsg(e, 'Could not save the credit cap or the note.')))
      .finally(() => setSaving(false));
  };

  // The box: a cap, a note, or both — each optional. A blank cap is no cap (taken off if it
  // had one); a DMS dealer not in Tally can only be blacklisted (0) or have none.
  const capText = amount.replace(/,/g, '').trim();
  const capVal = capText === '' ? null : Number(capText);
  const capValid = capText === '' || (Number.isFinite(capVal) && capVal >= 0 && (!pick?.dms_only || capVal === 0));
  const capChanged = !!pick && capVal !== capNow(pick.dealer_id);
  const noteChanged = !!pick && note.trim() !== (capOf[pick.dealer_id]?.note || '').trim();
  const canSave = !!pick && capValid && (capChanged || noteChanged) && !saving;

  const saveBox = () => {
    const id = pick.dealer_id;
    const steps = [];
    const said = [];
    if (capChanged) {
      steps.push(() => setCreditCap(id, capVal));
      said.push(capVal === null ? 'credit cap taken off' : capVal === 0 ? 'blacklisted' : `credit cap ${inr(capVal)}`);
    }
    if (noteChanged) {
      steps.push(() => setDealerNote(id, note));
      said.push(note.trim() ? 'note saved' : 'note removed');
    }
    run(steps, `${pick.dealer}: ${said.join(', ')}.`);
  };

  // A row's bin: off the page altogether — cap and note both.
  const removeRow = (w) => {
    if (!window.confirm(`Remove ${w.dealer} from Warning Dealers (its credit cap and its note)?`)) return;
    const steps = [];
    if (capNow(w.dealer_id) !== null) steps.push(() => setCreditCap(w.dealer_id, null));
    if (w.note) steps.push(() => setDealerNote(w.dealer_id, ''));
    run(steps, `${w.dealer} removed from Warning Dealers.`);
  };

  return (
    <Box>
      <Typography variant="h3" gutterBottom>
        Warning Dealers
      </Typography>
      <Typography variant="body2" color="textSecondary" sx={{ mb: 2 }}>
        Dealers with a credit cap, a note, or both. The cap is the most their Effective O/S (Tally outstanding less payments not in Tally yet) may be. A cap of ₹0 means
        blacklisted. A dealer only in the DMS (not in Tally) can be blacklisted too: its orders are flagged on Order Fulfilment by its
        DMS name. <b>Check with Sir before dispatching any new order to a blacklisted or over-cap dealer.</b>{' '}
        {rep?.tally_as_of ? `Outstanding from the Tally Outstanding of ${fmtDate(rep.tally_as_of)}, counted to today (${fmtDate(rep.today)}).` : ''}
      </Typography>

      {error && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {error}
        </Alert>
      )}
      {rep && !rep.tally_as_of && (
        <Alert severity="info" sx={{ mb: 2 }}>
          No Tally Outstanding uploaded yet — upload it under Dealer Payments → Outstanding.
        </Alert>
      )}
      {rep?.cheques_note && /could not/i.test(rep.cheques_note) && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          PDCs may be missing: {rep.cheques_note}
        </Alert>
      )}

      {isAdmin ? (
        <Paper variant="outlined" sx={{ p: 2, borderRadius: 2, mb: 2 }}>
          <Typography variant="subtitle1" sx={{ fontWeight: 600, mb: 1.5 }}>
            Set a credit cap, a note, or both
          </Typography>
          <Box display="flex" gap={1.5} flexWrap="wrap" alignItems="center">
            <Autocomplete
              size="small"
              sx={{ minWidth: 340, flex: '1 1 340px' }}
              options={rep?.all_dealers || []}
              getOptionLabel={(d) => (d.dms_only ? `${d.dealer} · DMS only, not in Tally` : d.dealer)}
              isOptionEqualToValue={(a, b) => a.dealer_id === b.dealer_id}
              value={pick}
              onChange={(_, d) => choose(d)}
              renderInput={(p) => <TextField {...p} label="Dealer" placeholder="Search a dealer" />}
            />
            <TextField
              size="small"
              label="Credit cap (₹)"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              error={!!pick && !capValid}
              helperText={pick?.dms_only ? 'Not in Tally: 0 to blacklist, or blank' : 'Optional · 0 = blacklisted'}
              sx={{ width: 200 }}
              inputProps={{ inputMode: 'decimal' }}
            />
            <Button variant="contained" disableElevation disabled={!canSave} onClick={saveBox}>
              Save
            </Button>
            {saving && <CircularProgress size={20} />}
          </Box>
          <TextField
            size="small"
            label="Notes"
            placeholder="Why this cap, what was agreed with the dealer…"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            disabled={!pick}
            multiline
            minRows={2}
            fullWidth
            inputProps={{ maxLength: 2000 }}
            sx={{ mt: 1.5 }}
          />
        </Paper>
      ) : (
        <Alert severity="info" sx={{ mb: 2 }}>
          Only an admin can set or change a credit cap or a note.
        </Alert>
      )}

      <Paper variant="outlined" sx={{ p: 2, borderRadius: 2 }}>
        <Box display="flex" gap={1.5} flexWrap="wrap" alignItems="center" sx={{ mb: 2 }}>
          <TextField select size="small" label="Show" value={show} onChange={(e) => setShow(e.target.value)} sx={{ minWidth: 260 }}>
            <MenuItem value={WARN}>Blacklisted and over the cap ({warnings.length})</MenuItem>
            <MenuItem value={CAPPED}>Every dealer with a cap or a note ({dealers.length})</MenuItem>
          </TextField>
          <TextField select size="small" label="Sales executive" value={exec} onChange={(e) => setExec(e.target.value)} sx={{ minWidth: 220 }}>
            <MenuItem value={ALL}>All executives</MenuItem>
            {execs.map((e) => (
              <MenuItem key={e} value={e}>
                {e}
              </MenuItem>
            ))}
            <MenuItem value={NONE}>Unassigned</MenuItem>
          </TextField>
          <TextField size="small" label="Search dealer" value={search} onChange={(e) => setSearch(e.target.value)} sx={{ ml: 'auto', minWidth: 220 }} />
        </Box>

        {loading && !rep ? (
          <Box py={4} textAlign="center">
            <CircularProgress size={24} />
          </Box>
        ) : (
          <TableContainer sx={{ maxHeight: '70vh' }}>
            <Table size="small" stickyHeader>
              <TableHead>
                <TableRow>
                  {COLS.map((h, i) => (
                    <TableCell key={h} align={RIGHT.has(i) ? 'right' : 'left'} sx={{ fontWeight: 600, bgcolor: '#fff', whiteSpace: 'nowrap' }}>
                      {h}
                    </TableCell>
                  ))}
                  {isAdmin && <TableCell sx={{ bgcolor: '#fff' }} />}
                </TableRow>
              </TableHead>
              <TableBody>
                {rows.map((w) => (
                  <Fragment key={w.dealer_id}>
                    <TableRow
                      hover
                      sx={{ cursor: 'pointer', verticalAlign: 'top' }}
                      onClick={() => setOpen((x) => ({ ...x, [w.dealer_id]: !x[w.dealer_id] }))}
                    >
                      <TableCell sx={{ fontWeight: 600 }}>
                        <Box display="flex" alignItems="center" gap={0.5}>
                          {open[w.dealer_id] ? <IconChevronDown size={14} /> : <IconChevronRight size={14} />}
                          {w.dealer}
                          {w.dms_only && <Chip size="small" variant="outlined" label="DMS only" sx={{ ml: 0.5 }} />}
                        </Box>
                        <Box sx={{ mt: 0.5, ml: 2.5 }}>
                          <CreditCapChip status={w.status} cap={w.cap} owed={w.effective_os} showWithin />
                        </Box>
                      </TableCell>
                      <TableCell title={w.unassigned_why || w.beat}>
                        {w.executives.length ? (
                          execLabel(w)
                        ) : w.dms_only ? (
                          <Typography variant="body2" color="textSecondary">
                            Not in Tally
                          </Typography>
                        ) : (
                          <Chip size="small" label="Unassigned" variant="outlined" />
                        )}
                      </TableCell>
                      <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
                        {w.cap === null || w.cap === undefined ? (
                          <Typography variant="body2" color="textSecondary" component="span">
                            No cap
                          </Typography>
                        ) : Number(w.cap) === 0 ? (
                          '₹0 (blacklisted)'
                        ) : (
                          inr(w.cap)
                        )}
                      </TableCell>
                      <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
                        {inr(w.effective_os)}
                      </TableCell>
                      <TableCell align="right" sx={{ whiteSpace: 'nowrap', fontWeight: 600, color: Number(w.over_by) > 0 ? 'error.main' : undefined }}>
                        {Number(w.over_by) > 0 ? inr(w.over_by) : '—'}
                      </TableCell>
                      <TableCell align="right">{w.oldest_days !== null && w.oldest_days !== undefined ? `${w.oldest_days} days` : '—'}</TableCell>
                      <TableCell>
                        <PdcList w={w} />
                      </TableCell>
                      <TableCell sx={{ minWidth: 180, maxWidth: 320 }}>
                        {w.note ? (
                          <>
                            <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
                              {w.note}
                            </Typography>
                            <Typography variant="caption" color="textSecondary">
                              {[w.note_by, w.note_on ? fmtDate(w.note_on) : ''].filter(Boolean).join(' · ')}
                            </Typography>
                          </>
                        ) : (
                          <Typography variant="body2" color="textSecondary">
                            —
                          </Typography>
                        )}
                      </TableCell>
                      <TableCell sx={{ whiteSpace: 'nowrap' }}>
                        <Typography variant="body2">{w.set_by || '—'}</Typography>
                        <Typography variant="caption" color="textSecondary">
                          {w.set_on ? fmtDate(w.set_on) : ''}
                        </Typography>
                      </TableCell>
                      {isAdmin && (
                        <TableCell sx={{ whiteSpace: 'nowrap' }} onClick={(e) => e.stopPropagation()}>
                          <IconButton
                            size="small"
                            title="Change the cap or the note"
                            onClick={() => {
                              choose({ dealer_id: w.dealer_id, dealer: w.dealer, dms_only: w.dms_only });
                              window.scrollTo({ top: 0, behavior: 'smooth' });
                            }}
                          >
                            <IconPencil size={16} />
                          </IconButton>
                          <IconButton
                            size="small"
                            title="Remove the cap and the note"
                            disabled={saving}
                            onClick={() => removeRow(w)}
                          >
                            <IconTrash size={16} />
                          </IconButton>
                        </TableCell>
                      )}
                    </TableRow>
                    {open[w.dealer_id] && (
                      <TableRow>
                        <TableCell colSpan={COLS.length + (isAdmin ? 1 : 0)} sx={{ bgcolor: '#fafbfc', py: 1 }}>
                          {w.bills.length ? (
                            <Table size="small">
                              <TableHead>
                                <TableRow>
                                  {['Bill', 'Bill date', 'Days since bill', 'Still unpaid'].map((h, i) => (
                                    <TableCell key={h} align={i >= 2 ? 'right' : 'left'} sx={{ fontWeight: 600 }}>
                                      {h}
                                    </TableCell>
                                  ))}
                                </TableRow>
                              </TableHead>
                              <TableBody>
                                {w.bills.map((b) => (
                                  <TableRow key={b.ref_no}>
                                    <TableCell sx={{ fontFamily: 'monospace' }}>{b.ref_no}</TableCell>
                                    <TableCell>{fmtDate(b.bill_date)}</TableCell>
                                    <TableCell align="right">{b.days ?? '—'}</TableCell>
                                    <TableCell align="right">{inr(b.amount)}</TableCell>
                                  </TableRow>
                                ))}
                              </TableBody>
                            </Table>
                          ) : (
                            <Typography variant="body2" color="textSecondary">
                              {w.dms_only ? 'Not in Tally — no bills to show.' : 'No unpaid bill in the Tally Outstanding.'}
                            </Typography>
                          )}
                          {!w.executives.length && w.unassigned_why && (
                            <Typography variant="body2" color="textSecondary" sx={{ mt: 1 }}>
                              No executive: {w.unassigned_why}
                            </Typography>
                          )}
                        </TableCell>
                      </TableRow>
                    )}
                  </Fragment>
                ))}
                {rep && !rows.length && (
                  <TableRow>
                    <TableCell colSpan={COLS.length + (isAdmin ? 1 : 0)} sx={{ color: 'text.secondary' }}>
                      {!dealers.length
                        ? 'No dealer has a credit cap or a note yet.'
                        : show === WARN && !warnings.length
                        ? 'No dealer is blacklisted or over their cap.'
                        : 'No dealer matches.'}
                    </TableCell>
                  </TableRow>
                )}
              </TableBody>
            </Table>
          </TableContainer>
        )}
      </Paper>
      <Snackbar open={!!toast} autoHideDuration={4000} onClose={() => setToast('')} message={toast} />
    </Box>
  );
};

export default WarningDealers;
