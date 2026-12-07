import React, { Fragment, useEffect, useMemo, useState } from 'react';
import PropTypes from 'prop-types';
import {
  Alert,
  Box,
  Chip,
  CircularProgress,
  MenuItem,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from '@material-ui/core';
import { IconChevronDown, IconChevronRight } from '@tabler/icons';
import { errMsg, getWarningDealers } from '../../services/dealerPaymentsService';
import { fmtDate, inr } from './DealerDetail';

// Dealer Payments → Warning Dealers: every dealer with a bill still unpaid more than 30 days
// after its BILL date, from the latest Tally Outstanding upload, counted to today. Unpaid is
// as on the dealer screen (credits and payments not in Tally yet settle the oldest bills
// first). Any new order of theirs needs Sir's say-so before dispatch; the PDCs held are
// listed beside them, they do not clear the warning. Worked out afresh each time the page
// opens (cheques read then too); nothing is stored (sales/dealer_payments rules.warning_dealers).

const ALL = '__all__';
const NONE = '__none__';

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

const WarningDealers = () => {
  const [rep, setRep] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [exec, setExec] = useState(ALL);
  const [search, setSearch] = useState('');
  const [open, setOpen] = useState({});

  useEffect(() => {
    getWarningDealers()
      .then(setRep)
      .catch((e) => setError(errMsg(e, 'Could not work out the Warning Dealers.')))
      .finally(() => setLoading(false));
  }, []);

  const execs = useMemo(() => {
    const names = new Set();
    (rep?.dealers || []).forEach((w) => w.executives.forEach((e) => names.add(e)));
    return [...names].sort((a, b) => a.localeCompare(b));
  }, [rep]);

  const rows = useMemo(() => {
    const term = search.trim().toLowerCase();
    return (rep?.dealers || []).filter(
      (w) =>
        (exec === ALL || (exec === NONE ? !w.executives.length : w.executives.includes(exec))) &&
        (!term || w.dealer.toLowerCase().includes(term))
    );
  }, [rep, exec, search]);

  const total = rows.reduce((a, w) => a + Number(w.late_amount || 0), 0);

  return (
    <Box>
      <Typography variant="h3" gutterBottom>
        Warning Dealers
      </Typography>
      <Typography variant="body2" color="textSecondary" sx={{ mb: 2 }}>
        Dealers with a bill unpaid more than {rep?.days || 30} days after its bill date (₹{Number(rep?.min_amount || 200).toLocaleString('en-IN')} or more
        unpaid).{' '}
        <b>Check with Sir before dispatching any new order to them.</b>{' '}
        {rep?.tally_as_of
          ? `From the Tally Outstanding of ${fmtDate(rep.tally_as_of)}, counted to today (${fmtDate(rep.today)}), less payments logged here that are not in Tally yet.`
          : ''}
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

      <Paper variant="outlined" sx={{ p: 2, borderRadius: 2 }}>
        <Box display="flex" gap={1.5} flexWrap="wrap" alignItems="center" sx={{ mb: 2 }}>
          <TextField select size="small" label="Sales executive" value={exec} onChange={(e) => setExec(e.target.value)} sx={{ minWidth: 220 }}>
            <MenuItem value={ALL}>All executives</MenuItem>
            {execs.map((e) => (
              <MenuItem key={e} value={e}>
                {e}
              </MenuItem>
            ))}
            <MenuItem value={NONE}>Unassigned</MenuItem>
          </TextField>
          {rep && (
            <Typography variant="body2">
              <b>{rows.length}</b> dealer{rows.length === 1 ? '' : 's'} · unpaid over {rep.days} days <b>{inr(total)}</b>
            </Typography>
          )}
          <TextField size="small" label="Search dealer" value={search} onChange={(e) => setSearch(e.target.value)} sx={{ ml: 'auto', minWidth: 220 }} />
        </Box>

        {loading ? (
          <Box py={4} textAlign="center">
            <CircularProgress size={24} />
          </Box>
        ) : (
          <TableContainer sx={{ maxHeight: '70vh' }}>
            <Table size="small" stickyHeader>
              <TableHead>
                <TableRow>
                  {['Dealer', 'Sales executive', 'Oldest unpaid bill', `Unpaid over ${rep?.days || 30} days`, 'Effective O/S', 'PDCs held'].map((h, i) => (
                    <TableCell key={h} align={i >= 2 && i <= 4 ? 'right' : 'left'} sx={{ fontWeight: 600, bgcolor: '#fff' }}>
                      {h}
                    </TableCell>
                  ))}
                </TableRow>
              </TableHead>
              <TableBody>
                {rows.map((w) => (
                  <Fragment key={w.dealer_id}>
                    <TableRow hover sx={{ cursor: 'pointer', verticalAlign: 'top' }} onClick={() => setOpen((x) => ({ ...x, [w.dealer_id]: !x[w.dealer_id] }))}>
                      <TableCell sx={{ fontWeight: 600 }}>
                        <Box display="flex" alignItems="center" gap={0.5}>
                          {open[w.dealer_id] ? <IconChevronDown size={14} /> : <IconChevronRight size={14} />}
                          {w.dealer}
                        </Box>
                      </TableCell>
                      <TableCell title={w.unassigned_why || w.beat}>
                        {w.executives.length ? execLabel(w) : <Chip size="small" label="Unassigned" variant="outlined" />}
                      </TableCell>
                      <TableCell align="right">
                        <Chip size="small" color={w.oldest_days > 60 ? 'error' : 'warning'} label={`${w.oldest_days} days`} />
                      </TableCell>
                      <TableCell align="right" sx={{ fontWeight: 600 }}>
                        {inr(w.late_amount)}
                      </TableCell>
                      <TableCell align="right">{inr(w.effective_os)}</TableCell>
                      <TableCell>
                        <PdcList w={w} />
                      </TableCell>
                    </TableRow>
                    {open[w.dealer_id] && (
                      <TableRow>
                        <TableCell colSpan={6} sx={{ bgcolor: '#fafbfc', py: 1 }}>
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
                                  <TableCell align="right">{b.days}</TableCell>
                                  <TableCell align="right">{inr(b.amount)}</TableCell>
                                </TableRow>
                              ))}
                            </TableBody>
                          </Table>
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
                    <TableCell colSpan={6} sx={{ color: 'text.secondary' }}>
                      {(rep.dealers || []).length ? 'No dealer matches.' : `No dealer has a bill unpaid more than ${rep.days} days.`}
                    </TableCell>
                  </TableRow>
                )}
              </TableBody>
            </Table>
          </TableContainer>
        )}
      </Paper>
    </Box>
  );
};

export default WarningDealers;
