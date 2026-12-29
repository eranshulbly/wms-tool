import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Autocomplete,
  Box,
  Button,
  Checkbox,
  CircularProgress,
  FormControlLabel,
  IconButton,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from '@material-ui/core';
import { makeStyles } from '@material-ui/styles';
import { IconCheck, IconDownload, IconPencil, IconTrash, IconUpload, IconX } from '@tabler/icons';
import { getExecBeats, parseExecBeatsFile, saveExecBeats } from '../../services/dealerPaymentsService';

// Dealer Payments -> Executive Beats: every Outlet Master beat, once each, with the one sales
// executive who owns it (the User Beats list), uploaded or set by hand here. Beat-wise downloads give each executive a file with
// the dealers on these beats. Its own table (dpt_exec_beat): Beat Outstanding's Executive
// Beats is separate and not changed from here.

const useStyles = makeStyles(() => ({
  muted: { color: '#7a869a' },
}));

const errMsg = (e, fallback) => e?.response?.data?.msg || fallback;

const nm = (s) => (s || '').split(/\s+/).filter(Boolean).join(' ').toLowerCase();

// One row per Outlet Master beat with the user it has ('' for none); a saved beat the
// Outlet Master no longer has is kept as an `orphan` row so it can be seen and removed.
const buildRows = (beats, saved) => {
  const userOf = new Map(saved.map((r) => [nm(r.beat_name), r.se_name]));
  const inMaster = new Set(beats.map((b) => nm(b.beat_name)));
  return [
    ...beats.map((b) => ({ beat_name: b.beat_name, outlets: b.outlets, se_name: userOf.get(nm(b.beat_name)) || '' })),
    ...saved.filter((r) => !inMaster.has(nm(r.beat_name))).map((r) => ({ ...r, outlets: 0, orphan: true })),
  ];
};
const sameRows = (a, b) =>
  a.length === b.length && a.every((r, i) => r.beat_name === b[i].beat_name && r.se_name === b[i].se_name);

// This MUI version fires a 'reset' input change, to '', whenever the box is not focused and
// no option is picked. Only typing, clearing and picking an option change the name.
const NameCell = ({ value, options, placeholder, onChange }) => (
  <Autocomplete
    freeSolo
    size="small"
    options={options}
    inputValue={value}
    onInputChange={(_, v, reason) => {
      if (reason !== 'reset') onChange(v || '');
    }}
    onChange={(_, v) => {
      if (typeof v === 'string') onChange(v);
    }}
    renderInput={(params) => <TextField {...params} placeholder={placeholder} variant="standard" autoFocus />}
  />
);

// A blank file to fill in, with the two columns the upload reads.
const downloadTemplate = () => {
  const url = URL.createObjectURL(new Blob(['User,Beat\r\n'], { type: 'text/csv' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = 'user_beats.csv';
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
};

const ExecBeatsTable = ({ saved, beats, executiveNames, onSaved }) => {
  const classes = useStyles();
  const initial = useMemo(() => buildRows(beats, saved), [beats, saved]);
  const [rows, setRows] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  // A read file waiting for Replace / Add: {filename, rows, warnings, warning_count}
  const [pending, setPending] = useState(null);
  const [reading, setReading] = useState(false);
  const [editing, setEditing] = useState(null); // {beat_name, se_name}
  const [filter, setFilter] = useState({ se_name: '', beat_name: '' });
  const [noUserOnly, setNoUserOnly] = useState(false);

  // Reloading must not throw away unsaved edits — only a change to what is stored resets it.
  const initialKey = JSON.stringify(initial);
  useEffect(() => {
    setRows(JSON.parse(initialKey));
    setEditing(null);
  }, [initialKey]);

  const dirty = !sameRows(rows, initial);
  const orphans = rows.filter((r) => r.orphan);
  const master = rows.filter((r) => !r.orphan);
  const withUser = master.filter((r) => r.se_name).length;

  const setUser = (beat, se) => setRows((rs) => rs.map((r) => (r.beat_name === beat ? { ...r, se_name: se } : r)));
  const doneEdit = () => {
    setUser(editing.beat_name, editing.se_name.split(/\s+/).filter(Boolean).join(' '));
    setEditing(null);
    setMsg(null);
  };
  const removeOrphan = (beat) => setRows((rs) => rs.filter((r) => !(r.orphan && r.beat_name === beat)));

  const matches = (r) =>
    ['se_name', 'beat_name'].every((k) => r[k].toLowerCase().includes(filter[k].trim().toLowerCase())) &&
    (!noUserOnly || !r.se_name);
  const filtering = Boolean(filter.se_name.trim() || filter.beat_name.trim() || noUserOnly);
  const shown = rows.filter((r) => editing?.beat_name === r.beat_name || matches(r));

  const readFile = async (file) => {
    setReading(true);
    setMsg(null);
    setPending(null);
    try {
      const res = await parseExecBeatsFile(file);
      setPending({ filename: file.name, ...res });
    } catch (e) {
      setMsg({ type: 'error', text: errMsg(e, 'Could not read this file.') });
    } finally {
      setReading(false);
    }
  };

  // The file's users go onto the Outlet Master's beats in the table only; Save stores them.
  // A beat the Outlet Master does not have, or one the file gives to two users, is skipped.
  const applyFile = (replace) => {
    const byBeat = new Map();
    const clash = new Set();
    pending.rows.forEach((r) => {
      const k = nm(r.beat_name);
      if (byBeat.has(k) && nm(byBeat.get(k)) !== nm(r.se_name)) clash.add(k);
      else if (!byBeat.has(k)) byBeat.set(k, r.se_name);
    });
    const inMaster = new Set(master.map((r) => nm(r.beat_name)));
    const unknown = [...new Set(pending.rows.filter((r) => !inMaster.has(nm(r.beat_name))).map((r) => r.beat_name))];
    const clashed = pending.rows.filter((r, i, a) => clash.has(nm(r.beat_name)) && a.findIndex((x) => nm(x.beat_name) === nm(r.beat_name)) === i);
    setEditing(null);
    setRows((rs) =>
      rs.map((r) => {
        if (r.orphan) return r;
        const k = nm(r.beat_name);
        if (byBeat.has(k) && !clash.has(k)) return { ...r, se_name: byBeat.get(k) };
        return replace ? { ...r, se_name: '' } : r;
      })
    );
    const notes = [
      ...clashed.map((r) => `${r.beat_name}: given to more than one user in the file — not changed`),
      ...unknown.map((b) => `${b}: not a beat in the Outlet Master — skipped`),
    ];
    setMsg({
      type: notes.length ? 'warning' : 'info',
      text: `${pending.filename} is in the table below — check it and press Save to keep it.`,
      warnings: notes,
    });
    setPending(null);
  };

  const save = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const res = await saveExecBeats(rows.filter((r) => r.se_name).map(({ se_name, beat_name }) => ({ se_name, beat_name })));
      setMsg({ type: 'success', text: `Saved — ${res.saved} beat(s) have a user.` });
      onSaved();
    } catch (e) {
      setMsg({ type: 'error', text: errMsg(e, 'Could not save — nothing was changed.') });
    } finally {
      setBusy(false);
    }
  };

  if (!beats.length) {
    return (
      <Alert severity="info">
        No DMS Outlet Master yet — upload it under Beat Outstanding. Its beats are listed here, one row each.
      </Alert>
    );
  }

  return (
    <Paper variant="outlined" style={{ padding: 16 }}>
      <Box display="flex" alignItems="center" flexWrap="wrap" style={{ gap: 8, marginBottom: 8 }}>
        <Typography variant="subtitle2">Bulk upload</Typography>
        <Typography variant="caption" className={classes.muted}>
          .csv or .xlsx with two columns, User and Beat — one row per beat
        </Typography>
        <Box flexGrow={1} />
        <Button size="small" startIcon={<IconDownload size={14} />} onClick={downloadTemplate}>
          Template
        </Button>
        <label htmlFor="dpt-exec-beats-file">
          <input
            id="dpt-exec-beats-file"
            type="file"
            accept=".csv,.xlsx"
            style={{ display: 'none' }}
            onChange={(e) => {
              const f = e.target.files?.[0];
              e.target.value = '';
              if (f) readFile(f);
            }}
          />
          <Button
            component="span"
            size="small"
            variant="outlined"
            disabled={reading || busy}
            startIcon={reading ? <CircularProgress size={14} /> : <IconUpload size={14} />}
          >
            Upload file
          </Button>
        </label>
      </Box>
      {pending && (
        <Alert
          severity={pending.warning_count ? 'warning' : 'info'}
          style={{ marginBottom: 8 }}
          action={
            <Box display="flex" style={{ gap: 4 }}>
              <Button size="small" variant="contained" onClick={() => applyFile(true)}>
                Replace table
              </Button>
              <Button size="small" variant="outlined" onClick={() => applyFile(false)}>
                Add to table
              </Button>
              <Button size="small" onClick={() => setPending(null)}>
                Cancel
              </Button>
            </Box>
          }
        >
          {pending.filename}: {pending.rows.length} user / beat row(s) read. Replace table clears the users of beats
          not in the file; Add to table changes only the beats in it.
          {pending.warning_count ? ` ${pending.warning_count} row(s) skipped:` : ''}
          {pending.warnings.slice(0, 10).map((w) => (
            <div key={w}>{w}</div>
          ))}
        </Alert>
      )}
      <Box display="flex" alignItems="center" style={{ gap: 8 }}>
        <Typography variant="body2" className={classes.muted}>
          {withUser} of {master.length} Outlet Master beats have a user.
        </Typography>
        <Box flexGrow={1} />
        <FormControlLabel
          control={<Checkbox size="small" checked={noUserOnly} onChange={(e) => setNoUserOnly(e.target.checked)} />}
          label={<Typography variant="body2">Only beats with no user</Typography>}
        />
      </Box>
      <Table size="small">
        <TableHead>
          <TableRow>
            <TableCell>Beat</TableCell>
            <TableCell align="right" style={{ width: 80 }}>
              Outlets
            </TableCell>
            <TableCell style={{ width: '40%' }}>User</TableCell>
            <TableCell />
          </TableRow>
          <TableRow>
            {['beat_name', '', 'se_name'].map((k, i) => (
              <TableCell key={k || i} style={{ paddingTop: 0 }}>
                {k && (
                  <TextField
                    size="small"
                    variant="standard"
                    fullWidth
                    placeholder="Filter…"
                    value={filter[k]}
                    onChange={(e) => setFilter((f) => ({ ...f, [k]: e.target.value }))}
                    InputProps={{
                      endAdornment: filter[k] ? (
                        <IconButton size="small" onClick={() => setFilter((f) => ({ ...f, [k]: '' }))} aria-label="Clear filter">
                          <IconX size={14} />
                        </IconButton>
                      ) : null,
                    }}
                  />
                )}
              </TableCell>
            ))}
            <TableCell style={{ paddingTop: 0, whiteSpace: 'nowrap' }} className={classes.muted}>
              {filtering ? `${shown.length} of ${rows.length}` : ''}
            </TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {shown.map((r) =>
            editing?.beat_name === r.beat_name && !r.orphan ? (
              <TableRow key={r.beat_name} style={{ background: '#fafbfc' }}>
                <TableCell>{r.beat_name}</TableCell>
                <TableCell align="right">{r.outlets}</TableCell>
                <TableCell>
                  <NameCell
                    value={editing.se_name}
                    options={executiveNames}
                    placeholder="User (blank for none)"
                    onChange={(v) => setEditing((d) => ({ ...d, se_name: v }))}
                  />
                </TableCell>
                <TableCell style={{ whiteSpace: 'nowrap', width: 1 }}>
                  <IconButton size="small" color="primary" onClick={doneEdit} aria-label="Done">
                    <IconCheck size={16} />
                  </IconButton>
                  <IconButton size="small" onClick={() => setEditing(null)} aria-label="Cancel">
                    <IconX size={16} />
                  </IconButton>
                </TableCell>
              </TableRow>
            ) : (
              <TableRow key={`${r.orphan ? 'x' : ''}${r.beat_name}`} hover>
                <TableCell>
                  {r.beat_name}
                  {r.orphan && (
                    <Typography variant="caption" color="error" display="block">
                      Not in the Outlet Master any more — remove it to save
                    </Typography>
                  )}
                </TableCell>
                <TableCell align="right">{r.orphan ? '' : r.outlets}</TableCell>
                <TableCell className={r.se_name ? undefined : classes.muted}>{r.se_name || 'No user'}</TableCell>
                <TableCell style={{ whiteSpace: 'nowrap', width: 1 }}>
                  {!r.orphan && (
                    <IconButton
                      size="small"
                      onClick={() => setEditing({ beat_name: r.beat_name, se_name: r.se_name })}
                      disabled={Boolean(editing)}
                      aria-label="Set user"
                    >
                      <IconPencil size={16} />
                    </IconButton>
                  )}
                  {(r.orphan || r.se_name) && (
                    <IconButton
                      size="small"
                      onClick={() => (r.orphan ? removeOrphan(r.beat_name) : setUser(r.beat_name, ''))}
                      disabled={Boolean(editing)}
                      aria-label={r.orphan ? 'Remove row' : 'Clear user'}
                    >
                      <IconTrash size={16} />
                    </IconButton>
                  )}
                </TableCell>
              </TableRow>
            )
          )}
          {!shown.length && (
            <TableRow>
              <TableCell colSpan={4} className={classes.muted}>
                No beats match the filter.
              </TableCell>
            </TableRow>
          )}
        </TableBody>
      </Table>
      <Box display="flex" alignItems="center" style={{ gap: 8, marginTop: 12 }}>
        {orphans.length > 0 && (
          <Typography variant="caption" color="error">
            {orphans.length} beat(s) are no longer in the Outlet Master — remove them before saving.
          </Typography>
        )}
        <Box flexGrow={1} />
        {dirty && (
          <Button
            size="small"
            onClick={() => {
              setRows(initial);
              setEditing(null);
            }}
            disabled={busy}
          >
            Undo changes
          </Button>
        )}
        <Button
          size="small"
          variant="contained"
          disabled={!dirty || busy || Boolean(editing) || orphans.length > 0}
          onClick={save}
          startIcon={busy ? <CircularProgress size={14} /> : null}
        >
          Save
        </Button>
      </Box>
      {msg && (
        <Alert severity={msg.type} style={{ marginTop: 8 }}>
          {msg.text}
          {msg.warnings?.map((w) => (
            <div key={w}>{w}</div>
          ))}
        </Alert>
      )}
    </Paper>
  );
};


const ExecutiveBeats = () => {
  const classes = useStyles();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(() => {
    getExecBeats()
      .then((res) => {
        setData(res);
        setError(null);
      })
      .catch((e) => setError(errMsg(e, 'Could not load the executive beats.')));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <Box>
      <Typography variant="h4" gutterBottom>
        Executive Beats
      </Typography>
      <Typography variant="body2" className={classes.muted} style={{ marginBottom: 16 }}>
        Every beat in the DMS Outlet Master, once each, with the one user it belongs to — set it with the pencil or
        upload the User Beats file (User and Beat columns). A beat can have only one user.
        The Outstanding page gives each executive a file with the dealers on these beats. Beats are
        matched to dealers through the DMS Outlet Master uploaded under Beat Outstanding. This is the same list as
        Beat Outstanding → Executive Beats: a change here changes it there too.
      </Typography>
      {error && (
        <Alert severity="error" style={{ marginBottom: 16 }}>
          {error}
        </Alert>
      )}
      {!data && !error && <CircularProgress size={24} />}
      {data && (
        <ExecBeatsTable
          saved={data.exec_beats}
          beats={data.beats || []}
          executiveNames={data.executive_names}
          onSaved={load}
        />
      )}
    </Box>
  );
};

export default ExecutiveBeats;
