// Supply Sheet History (menu: Supply Sheet → Supply Sheet History) — which invoice of which party
// went on which supply sheet, on which day. Read only. One row per invoice on a sheet; an
// invoice that came back (Supply Sheet Return) and went out again shows on both sheets.

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Box,
  Card,
  CardContent,
  Chip,
  CircularProgress,
  InputAdornment,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography
} from '@material-ui/core';
import { IconSearch } from '@tabler/icons';
import DayField, { fmtDay } from '../../ui-component/DayField';
import { getSheetHistory } from '../../services/supplySheetService';

const istToday = () => new Date(Date.now() + 5.5 * 3600 * 1000).toISOString().slice(0, 10);
const daysBefore = (iso, n) => {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() - n);
  return d.toISOString().slice(0, 10);
};
const inr = (v) => (v == null ? '' : `₹${Math.round(v).toLocaleString('en-IN')}`);

const COLS = ['Date', 'Sheet no.', 'Route', 'Party', 'Invoice', 'Order', 'Value', 'Cases', 'Made by', ''];

const SupplySheetHistory = () => {
  const [from, setFrom] = useState(() => daysBefore(istToday(), 6));
  const [to, setTo] = useState(istToday);
  const [typed, setTyped] = useState('');
  const [search, setSearch] = useState('');
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  // The search is sent a moment after typing stops.
  useEffect(() => {
    const t = setTimeout(() => setSearch(typed.trim()), 350);
    return () => clearTimeout(t);
  }, [typed]);

  const load = useCallback(() => {
    setLoading(true);
    getSheetHistory(from, to, search)
      .then((res) => {
        setData(res);
        setError(null);
      })
      .catch((e) => setError(e?.response?.data?.msg || 'Could not load the supply sheets.'))
      .finally(() => setLoading(false));
  }, [from, to, search]);

  useEffect(() => {
    load();
  }, [load]);

  const rows = useMemo(() => data?.rows || [], [data]);
  const summary = useMemo(() => {
    const sheets = new Set(rows.map((r) => r.sheet_number)).size;
    const parties = new Set(rows.map((r) => r.party)).size;
    return `${rows.length} invoice(s) on ${sheets} sheet(s), ${parties} part${parties === 1 ? 'y' : 'ies'}`;
  }, [rows]);

  return (
    <Box>
      <Typography variant="h3" gutterBottom>
        Supply Sheet History
      </Typography>
      <Typography variant="body2" color="textSecondary" sx={{ mb: 2 }}>
        Which invoice of which party went on which supply sheet, and on which day. An invoice that came back and went out
        again shows on both sheets.
      </Typography>
      <Card>
        <CardContent>
          <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center', mb: 2 }}>
            <DayField label="From" value={from} max={to} onChange={setFrom} />
            <DayField label="To" value={to} min={from} onChange={setTo} />
            <TextField
              size="small"
              label="Search"
              placeholder="Party, invoice, order, sheet no. or route"
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
              sx={{ flex: '1 1 280px' }}
              InputProps={{
                startAdornment: (
                  <InputAdornment position="start">
                    <IconSearch size={16} />
                  </InputAdornment>
                )
              }}
            />
            {loading && <CircularProgress size={20} />}
          </Box>
          {error && (
            <Alert severity="error" sx={{ mb: 2 }}>
              {error}
            </Alert>
          )}
          {data && (
            <Typography variant="body2" color="textSecondary" sx={{ mb: 1 }}>
              {fmtDay(data.from)} to {fmtDay(data.to)}: {summary}
              {data.truncated ? ' — only the latest 5,000 are shown; pick fewer days' : ''}
            </Typography>
          )}
          <TableContainer sx={{ maxHeight: '70vh' }}>
            <Table size="small" stickyHeader>
              <TableHead>
                <TableRow>
                  {COLS.map((c) => (
                    <TableCell key={c} align={c === 'Value' || c === 'Cases' ? 'right' : 'left'} sx={{ whiteSpace: 'nowrap' }}>
                      {c}
                    </TableCell>
                  ))}
                </TableRow>
              </TableHead>
              <TableBody>
                {rows.map((r) => (
                  <TableRow key={r.supply_sheet_id} hover>
                    <TableCell sx={{ whiteSpace: 'nowrap' }}>
                      {fmtDay(r.day)}
                      <Typography variant="caption" color="textSecondary" display="block">
                        {r.time}
                      </Typography>
                    </TableCell>
                    <TableCell sx={{ whiteSpace: 'nowrap' }}>{r.sheet_number}</TableCell>
                    <TableCell>{r.route || '—'}</TableCell>
                    <TableCell>
                      {r.party}
                      {r.town && (
                        <Typography variant="caption" color="textSecondary" display="block">
                          {r.town}
                        </Typography>
                      )}
                    </TableCell>
                    <TableCell sx={{ whiteSpace: 'nowrap' }}>
                      {r.invoice_number}
                      {r.invoice_date && (
                        <Typography variant="caption" color="textSecondary" display="block">
                          billed {fmtDay(r.invoice_date)}
                        </Typography>
                      )}
                    </TableCell>
                    <TableCell>{r.order_number}</TableCell>
                    <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
                      {inr(r.invoice_value)}
                    </TableCell>
                    <TableCell align="right">{r.cases ?? ''}</TableCell>
                    <TableCell>{r.made_by}</TableCell>
                    <TableCell sx={{ whiteSpace: 'nowrap' }}>
                      {r.returned_on && (
                        <Chip
                          size="small"
                          color="warning"
                          variant="outlined"
                          label={`Returned ${fmtDay(r.returned_on)}`}
                          title={r.returned_by ? `Recorded by ${r.returned_by}` : undefined}
                        />
                      )}
                    </TableCell>
                  </TableRow>
                ))}
                {data && !rows.length && (
                  <TableRow>
                    <TableCell colSpan={COLS.length}>
                      <Typography variant="body2" color="textSecondary">
                        No supply sheets {search ? 'match the search ' : ''}on these days.
                      </Typography>
                    </TableCell>
                  </TableRow>
                )}
              </TableBody>
            </Table>
          </TableContainer>
        </CardContent>
      </Card>
    </Box>
  );
};

export default SupplySheetHistory;
