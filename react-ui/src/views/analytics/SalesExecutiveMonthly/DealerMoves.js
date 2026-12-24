// Sales Executive Monthly → Dealers moved to another executive: a dealer (Outlet Master
// outlet) given by hand to an executive other than its beat's owner. Kept through Outlet
// Master and User Beats uploads; Sales Executive Monthly and Dealer Payments both use it.

import React, { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Autocomplete,
  Box,
  Button,
  CircularProgress,
  IconButton,
  MenuItem,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Tooltip,
  Typography
} from '@material-ui/core';
import { IconTrash } from '@tabler/icons';

import { getDealerExecutives, setDealerExecutive } from '../../../services/dealerSalesService';
import BlacklistMark from '../../../ui-component/BlacklistMark';

const errMsg = (e, fallback) => e?.response?.data?.msg || fallback;
const fmtWhen = (iso) => {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
};

const DealerMoves = ({ onChanged }) => {
  const [page, setPage] = useState(null);
  const [outlet, setOutlet] = useState(null);
  const [se, setSe] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const load = useCallback(() => {
    getDealerExecutives()
      .then(setPage)
      .catch((e) => setError(errMsg(e, 'Could not load the moved dealers.')));
  }, []);
  useEffect(load, [load]);

  const save = async (outletId, seName) => {
    setBusy(true);
    setError('');
    try {
      setPage(await setDealerExecutive(outletId, seName));
      setOutlet(null);
      setSe('');
      onChanged();
    } catch (e) {
      setError(errMsg(e, 'Could not save.'));
    } finally {
      setBusy(false);
    }
  };

  if (!page) return null;
  return (
    <Paper variant="outlined" sx={{ borderRadius: 2, mt: 2, p: 2 }}>
      <Typography variant="subtitle2">Dealers moved to another executive</Typography>
      <Typography variant="caption" color="textSecondary" component="div" sx={{ mb: 1 }}>
        Used instead of the beat&apos;s owner here and in Dealer Payments. Kept through Outlet Master and User Beats uploads.
      </Typography>
      <Box display="flex" flexWrap="wrap" gap={1} alignItems="center" sx={{ mb: 1 }}>
        <Autocomplete
          size="small"
          sx={{ minWidth: 340, flex: 1 }}
          options={page.outlets || []}
          value={outlet}
          onChange={(_, v) => setOutlet(v)}
          getOptionLabel={(o) => `${o.outlet_name} (${o.outlet_id})`}
          isOptionEqualToValue={(a, b) => a.outlet_id === b.outlet_id}
          renderOption={(props, o) => (
            <li {...props} key={o.outlet_id}>
              <Box minWidth={0}>
                <Typography variant="body2">{o.outlet_name}<BlacklistMark name={o.outlet_name} /></Typography>
                <Typography variant="caption" color="textSecondary">
                  {o.outlet_id} · {o.beat_name || 'no beat'}
                </Typography>
              </Box>
            </li>
          )}
          renderInput={(params) => <TextField {...params} placeholder="Dealer — type a name" />}
        />
        <Typography variant="body2">goes to</Typography>
        <TextField select size="small" value={se} onChange={(e) => setSe(e.target.value)} sx={{ minWidth: 180 }} label="Executive">
          {(page.executives || []).map((x) => (
            <MenuItem key={x} value={x}>
              {x}
            </MenuItem>
          ))}
        </TextField>
        <Button variant="contained" disabled={busy || !outlet || !se} onClick={() => save(outlet.outlet_id, se)}>
          {busy ? <CircularProgress size={18} color="inherit" /> : 'Move'}
        </Button>
      </Box>
      {error && (
        <Alert severity="error" sx={{ mb: 1 }} onClose={() => setError('')}>
          {error}
        </Alert>
      )}
      {page.rows.length > 0 && (
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell sx={{ fontWeight: 600 }}>Dealer</TableCell>
              <TableCell sx={{ fontWeight: 600 }}>Beat</TableCell>
              <TableCell sx={{ fontWeight: 600 }}>Executive</TableCell>
              <TableCell sx={{ fontWeight: 600 }}>Last changed</TableCell>
              <TableCell />
            </TableRow>
          </TableHead>
          <TableBody>
            {page.rows.map((r) => (
              <TableRow key={r.outlet_id} hover>
                <TableCell>
                  {r.outlet_name}
                  <BlacklistMark name={r.outlet_name} />{' '}
                  <Typography component="span" variant="caption" color="textSecondary">
                    ({r.outlet_id})
                  </Typography>
                </TableCell>
                <TableCell>{r.beat_name || '—'}</TableCell>
                <TableCell sx={{ fontWeight: 600 }}>{r.se_name}</TableCell>
                <TableCell>
                  <Typography variant="caption" color="textSecondary">
                    {fmtWhen(r.updated_on)}
                    {r.updated_by ? ` · ${r.updated_by}` : ''}
                  </Typography>
                </TableCell>
                <TableCell align="right">
                  <Tooltip title="Remove — the beat's owner has this dealer again">
                    <span>
                      <IconButton size="small" disabled={busy} onClick={() => save(r.outlet_id, null)}>
                        <IconTrash size={16} />
                      </IconButton>
                    </span>
                  </Tooltip>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </Paper>
  );
};

export default DealerMoves;
