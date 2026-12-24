import React, { useCallback, useEffect, useRef, useState } from 'react';
import PropTypes from 'prop-types';
import {
  Alert,
  Autocomplete,
  Box,
  Button,
  Checkbox,
  Chip,
  CircularProgress,
  Collapse,
  IconButton,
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
import { IconChevronDown, IconChevronRight, IconDownload, IconFileZip } from '@tabler/icons';
import { downloadBeatFile, errMsg, getBeats } from '../../services/dealerPaymentsService';
import { setDayBeats } from '../../services/beatOutstandingService';
import BlacklistMark from '../../ui-component/BlacklistMark';

// Beat-wise, laid out as Beat Outstanding: each sales executive gets the Outstanding file of
// the dealers on the beats they cover TODAY, ticked in their row. The day's beats are Beat
// Outstanding's day plan — ticking one here ticks it there too. A dealer is placed on a beat
// by its name in the DMS Outlet Master, else by its town when that town is wholly one
// executive's; dealers on no executive's beats are in Unassigned, each with why. Shown on
// the Outstanding page.

const inr = (v) =>
  v === null || v === undefined ? '—' : `₹${Number(v).toLocaleString('en-IN', { maximumFractionDigits: 0 })}`;
const UNASSIGNED = 'Unassigned';
const NUM = { whiteSpace: 'nowrap' };
const H = { fontWeight: 600, whiteSpace: 'nowrap' };
const COLS = 8;

// '2026-12-07' -> 'Monday, 7th Dec 2026' (as on Beat Outstanding)
const dayLabel = (iso) => {
  const d = new Date(`${iso}T00:00:00`);
  if (Number.isNaN(d.getTime())) return iso || '';
  const n = d.getDate();
  const th = n % 10 === 1 && n !== 11 ? 'st' : n % 10 === 2 && n !== 12 ? 'nd' : n % 10 === 3 && n !== 13 ? 'rd' : 'th';
  const weekday = d.toLocaleDateString('en-IN', { weekday: 'long' });
  const month = d.toLocaleDateString('en-IN', { month: 'short' });
  return `${weekday}, ${n}${th} ${month} ${d.getFullYear()}`;
};

// The dealers in one executive's file, worst first — as on the dealer screen.
const Dealers = ({ items, noteHead }) => (
  <Table size="small">
    <TableHead>
      <TableRow>
        {['Dealer', 'Tally O/S', 'Received, not in Tally', 'PDCs held', 'Effective O/S', 'Overdue days', noteHead].map((h, i) => (
          <TableCell key={h} sx={H} align={i >= 1 && i <= 5 ? 'right' : 'left'}>{h}</TableCell>
        ))}
      </TableRow>
    </TableHead>
    <TableBody>
      {items.map((d) => (
        <TableRow key={d.dealer_id}>
          <TableCell>{d.dealer}<BlacklistMark name={d.dealer} townInBrackets /></TableCell>
          <TableCell align="right" sx={NUM}>{inr(d.tally_os)}</TableCell>
          <TableCell align="right" sx={NUM}>{d.received_not_in_tally ? inr(d.received_not_in_tally) : '—'}</TableCell>
          <TableCell align="right" sx={NUM}>{d.pdc_amount ? inr(d.pdc_amount) : '—'}</TableCell>
          <TableCell align="right" sx={{ ...NUM, fontWeight: 600 }}>{inr(d.effective_os)}</TableCell>
          <TableCell align="right">{d.oldest_overdue_days > 0 ? d.oldest_overdue_days : '—'}</TableCell>
          <TableCell><Typography variant="caption" color="textSecondary">{d.note}</Typography></TableCell>
        </TableRow>
      ))}
    </TableBody>
  </Table>
);

Dealers.propTypes = { items: PropTypes.arrayOf(PropTypes.object).isRequired, noteHead: PropTypes.string.isRequired };

// Today's beats for one executive: ticking or unticking a beat saves it at once (the list
// stays open), then the amounts are fetched again. A failed save puts the row back.
const DayBeats = ({ exec, beatNames, onSaved, onError }) => {
  const saved = exec.todays_beats || [];
  const savedKey = saved.join('|');
  const [current, setCurrent] = useState(saved);
  // Saves still in flight: while any is, a reload from an earlier one must not undo a tick made since.
  const pending = useRef(0);
  useEffect(() => {
    if (!pending.current) setCurrent(savedKey ? savedKey.split('|') : []);
  }, [savedKey]);
  const save = async (names) => {
    setCurrent(names);
    pending.current += 1;
    try {
      await setDayBeats(exec.se_name, names);
    } catch (e) {
      setCurrent(savedKey ? savedKey.split('|') : []);
      onError(errMsg(e, 'Could not save the beats.'));
    } finally {
      pending.current -= 1;
      if (!pending.current) onSaved();
    }
  };
  // The executive's own beats (Executive Beats) first, then every other beat.
  const options = [...new Set([...current, ...exec.beats, ...beatNames])];
  return (
    <Autocomplete
      multiple
      disableCloseOnSelect
      disableClearable
      size="small"
      options={options}
      value={current}
      onChange={(_, v) => save(v)}
      renderOption={(props, option, { selected }) => (
        <li {...props}>
          <Checkbox size="small" checked={selected} style={{ marginRight: 4, padding: 2 }} />
          {option}
        </li>
      )}
      renderTags={(value, getTagProps) =>
        value.map((name, index) => <Chip {...getTagProps({ index })} key={name} size="small" variant="outlined" label={name} />)
      }
      style={{ width: 260 }}
      renderInput={(params) => <TextField {...params} variant="standard" placeholder={current.length ? '' : 'Select beats'} />}
    />
  );
};

DayBeats.propTypes = {
  exec: PropTypes.object.isRequired,
  beatNames: PropTypes.arrayOf(PropTypes.string).isRequired,
  onSaved: PropTypes.func.isRequired,
  onError: PropTypes.func.isRequired,
};

const BeatDownloads = ({ reloadKey = 0 }) => {
  const [info, setInfo] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(''); // which file is downloading; '*' for the zip
  const [open, setOpen] = useState({}); // se_name -> expanded

  // The first load (the page opening) reads the cheque system; reloads reuse that read.
  const opened = useRef(false);
  const load = useCallback((quiet) => {
    if (!quiet) setLoading(true);
    const read = !opened.current;
    opened.current = true;
    getBeats(read)
      .then((r) => {
        setInfo(r);
        setError('');
      })
      .catch((e) => {
        if (!quiet) setInfo(null);
        setError(errMsg(e, 'Could not load the beats.'));
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    load(false);
  }, [load, reloadKey]);

  // ageing: the same file in the ageing view (Tally's Group Outstandings, ageing-wise).
  const get = async (se, ageing = false) => {
    setBusy(`${se || '*'}${ageing ? ':ageing' : ''}`);
    setError('');
    try {
      await downloadBeatFile(se, ageing);
    } catch (e) {
      setError(errMsg(e, 'Could not download the file.'));
    } finally {
      setBusy('');
    }
  };

  if (loading && !info) return <Box textAlign="center" py={4}><CircularProgress size={24} /></Box>;
  if (!info) return <Alert severity="warning">{error}</Alert>;
  const un = info.unassigned || {};
  const execs = info.executives || [];
  const rows = [...execs, ...(un.dealers ? [{ ...un, se_name: UNASSIGNED, beats: [] }] : [])];
  // Download all: one file per executive with a dealer on any of their beats (the file has
  // a sheet for today's beats and one for all beats), plus Unassigned's.
  const zipFiles = execs.filter((e) => (e.all_dealers ?? e.dealers) > 0).length + (un.dealers ? 1 : 0);

  return (
    <Box>
      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
      <Paper variant="outlined" sx={{ p: 2, mb: 2, borderRadius: 2 }}>
        <Box display="flex" alignItems="center" flexWrap="wrap" sx={{ gap: 2 }}>
          <Box sx={{ flexGrow: 1 }}>
            <Typography variant="h5">{dayLabel(info.today)}</Typography>
            <Typography variant="caption" color="textSecondary" component="div">
              PDCs: {info.cheques_note}.
            </Typography>
          </Box>
          <Button
            variant="contained"
            disableElevation
            onClick={() => get('')}
            disabled={!!busy || !zipFiles}
            startIcon={busy === '*' ? <CircularProgress size={14} color="inherit" /> : <IconFileZip size={16} />}
          >
            Download all ({zipFiles})
          </Button>
          <Button
            variant="outlined"
            onClick={() => get('', true)}
            disabled={!!busy || !zipFiles}
            startIcon={busy === '*:ageing' ? <CircularProgress size={14} /> : <IconFileZip size={16} />}
          >
            Download all, ageing ({zipFiles})
          </Button>
        </Box>
      </Paper>

      <Paper variant="outlined" sx={{ borderRadius: 2 }}>
        <TableContainer>
          <Table size="small">
            <TableHead>
              <TableRow>
                {['', 'Executive', 'Beats this day', 'Dealers', 'Tally O/S', 'Effective O/S', 'Outstanding', 'Ageing'].map((h, i) => (
                  <TableCell key={`${h}-${i}`} sx={H} align={i >= 3 && i <= 5 ? 'right' : i >= 6 ? 'center' : 'left'}>{h}</TableCell>
                ))}
              </TableRow>
            </TableHead>
            <TableBody>
              {rows.map((e) => {
                const un2 = e.se_name === UNASSIGNED;
                const has = e.dealers > 0;
                const canExcel = un2 ? has : (e.all_dealers ?? e.dealers) > 0;
                return (
                  <React.Fragment key={e.se_name}>
                    <TableRow hover sx={un2 ? { bgcolor: '#fff7ed' } : undefined}>
                      <TableCell sx={{ width: 40 }}>
                        {has && (
                          <IconButton size="small" onClick={() => setOpen((o) => ({ ...o, [e.se_name]: !o[e.se_name] }))} aria-label="Show dealers">
                            {open[e.se_name] ? <IconChevronDown size={16} /> : <IconChevronRight size={16} />}
                          </IconButton>
                        )}
                      </TableCell>
                      <TableCell sx={{ fontWeight: 600, whiteSpace: 'nowrap' }}>{e.se_name}</TableCell>
                      <TableCell>
                        {un2 ? (
                          <Typography variant="caption" color="textSecondary">Not on any executive&apos;s beats — open to see why</Typography>
                        ) : (
                          <DayBeats exec={e} beatNames={info.beat_names || []} onSaved={() => load(true)} onError={setError} />
                        )}
                      </TableCell>
                      <TableCell align="right">
                        {e.dealers}
                        {e.by_town ? <Typography variant="caption" component="div" color="textSecondary">{e.by_town} by town</Typography> : null}
                      </TableCell>
                      <TableCell align="right" sx={NUM}>{has ? inr(e.tally_os) : '—'}</TableCell>
                      <TableCell align="right" sx={{ ...NUM, fontWeight: 600 }}>{has ? inr(e.effective_os) : '—'}</TableCell>
                      <TableCell align="center">
                        <Button
                          size="small"
                          variant="outlined"
                          onClick={() => get(e.se_name)}
                          disabled={!!busy || !canExcel}
                          title={un2 ? undefined : "Two sheets: today's beats, and all their beats"}
                          startIcon={busy === e.se_name ? <CircularProgress size={14} /> : <IconDownload size={16} />}
                        >
                          Excel
                        </Button>
                      </TableCell>
                      <TableCell align="center">
                        <Button
                          size="small"
                          variant="outlined"
                          onClick={() => get(e.se_name, true)}
                          disabled={!!busy || !canExcel}
                          title="Ageing view of all their beats: one line per dealer, Debit and Credit by age"
                          startIcon={busy === `${e.se_name}:ageing` ? <CircularProgress size={14} /> : <IconDownload size={16} />}
                        >
                          Ageing
                        </Button>
                      </TableCell>
                    </TableRow>
                    {has && (
                      <TableRow>
                        <TableCell colSpan={COLS} sx={{ p: 0, borderBottom: open[e.se_name] ? undefined : 'none' }}>
                          <Collapse in={!!open[e.se_name]} unmountOnExit>
                            <Box px={2} py={1} sx={{ bgcolor: '#fafbfc' }}>
                              <Dealers items={e.items || []} noteHead={un2 ? 'Why unassigned' : 'Placed'} />
                            </Box>
                          </Collapse>
                        </TableCell>
                      </TableRow>
                    )}
                  </React.Fragment>
                );
              })}
              {!execs.length && (
                <TableRow>
                  <TableCell colSpan={COLS} sx={{ color: 'text.secondary' }}>
                    No executives yet — add them and their beats under Dealer Payments → Executive Beats.
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </TableContainer>
      </Paper>
    </Box>
  );
};

BeatDownloads.propTypes = { reloadKey: PropTypes.number };

export default BeatDownloads;
