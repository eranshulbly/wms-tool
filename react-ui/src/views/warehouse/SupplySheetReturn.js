// Supply Sheet Return (menu: Supply Sheet → Supply Sheet Return) — invoices on a supply sheet
// that were not delivered that day.
//
// 1. Supply sheet: a recent sheet with invoices still out (dispatched, not yet returned).
// 2. Party on that sheet, then the invoices that came back and the cases of each.
// 3. Record: the invoices go back to the Supply Sheet list (Dispatch Ready) for a later sheet,
//    their cases filled in. The sheet they came back from is not changed.

import React, { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Autocomplete,
  Box,
  Button,
  Card,
  CardContent,
  Checkbox,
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
import { IconArrowBackUp, IconRefresh } from '@tabler/icons';

import MainCard from '../../ui-component/cards/MainCard';

import { getRecentSheetReturns, getReturnSheets, recordSheetReturn } from '../../services/supplySheetService';
import BlacklistMark from '../../ui-component/BlacklistMark';

const fmtMoney = (v) => (v == null ? '—' : `₹${Number(v).toLocaleString('en-IN', { maximumFractionDigits: 0 })}`);
const fmtDate = (iso) => {
  if (!iso) return '—';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
};
const fmtDateTime = (iso) => {
  if (!iso) return '—';
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? '—'
    : d.toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', hour12: true });
};

const SupplySheetReturnBody = ({ notify }) => {
  const [sheets, setSheets] = useState([]);
  const [loading, setLoading] = useState(true);
  const [sheet, setSheet] = useState(null);
  const [party, setParty] = useState(null);
  const [selected, setSelected] = useState([]); // supply_sheet_id[]
  const [cases, setCases] = useState({}); // supply_sheet_id -> typed cases
  const [saving, setSaving] = useState(false);
  const [recent, setRecent] = useState([]);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [s, r] = await Promise.all([getReturnSheets(), getRecentSheetReturns()]);
      setSheets(s.success ? s.sheets || [] : []);
      setRecent(r.success ? r.returns || [] : []);
    } catch (e) {
      setSheets([]);
      notify(e?.response?.data?.msg || 'Could not load the supply sheets.', 'error');
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    load();
  }, [load]);

  const chooseSheet = (s) => {
    setSheet(s);
    const only = s && s.parties.length === 1 ? s.parties[0] : null;
    setParty(only);
    setSelected([]);
    setCases({});
  };

  const chooseParty = (p) => {
    setParty(p);
    setSelected([]);
    setCases({});
  };

  const invoices = party?.invoices || [];
  const toggle = (inv) => {
    const id = inv.supply_sheet_id;
    if (selected.includes(id)) {
      setSelected((s) => s.filter((x) => x !== id));
      return;
    }
    // all its cases came back unless typed otherwise
    setCases((c) => ({ ...c, [id]: c[id] || (inv.cases != null ? String(inv.cases) : '') }));
    setSelected((s) => [...s, id]);
  };
  const setCase = (id, value) => setCases((c) => ({ ...c, [id]: value.replace(/[^0-9]/g, '').slice(0, 4) }));

  const chosen = invoices.filter((i) => selected.includes(i.supply_sheet_id));
  const badCases = chosen.filter((i) => {
    const n = Number(cases[i.supply_sheet_id]);
    return !/^\d+$/.test(cases[i.supply_sheet_id] || '') || n < 1 || (i.cases != null && n > i.cases);
  });

  const record = async () => {
    setSaving(true);
    try {
      const out = await recordSheetReturn(chosen.map((i) => ({ supply_sheet_id: i.supply_sheet_id, cases: Number(cases[i.supply_sheet_id]) })));
      if (!out.success) throw new Error(out.msg);
      notify(
        `${out.invoices.length} invoice(s) from ${out.sheet_number} back on the Supply Sheet list: ${out.invoices
          .map((i) => `${i.invoice_number} (${i.cases} case${i.cases === 1 ? '' : 's'})`)
          .join(', ')}.`
      );
      // party first: outside an event handler React redraws after each of these, and a
      // party without its sheet must never be drawn
      setParty(null);
      setSheet(null);
      setSelected([]);
      setCases({});
      load();
    } catch (e) {
      notify(e?.response?.data?.msg || e.message || 'Could not record the return.', 'error');
    } finally {
      setSaving(false);
    }
  };

  return (
    <Grid container spacing={2}>
      <Grid item xs={12}>
        <Typography variant="body2" color="textSecondary">
          For invoices on a supply sheet that were not delivered that day. Choose the sheet, the party and the invoices
          that came back with their cases: they go back on the Supply Sheet list, to go out on a later sheet. Sheets of
          the last 60 days are listed.
        </Typography>
      </Grid>

      <Grid item xs={12}>
        <Card variant="outlined">
          <CardContent>
            <Typography variant="h4" gutterBottom>
              1. Supply sheet and party
            </Typography>
            <Box display="flex" gap={1} alignItems="center" flexWrap="wrap">
              <Autocomplete
                sx={{ width: 320 }}
                options={sheets}
                value={sheet}
                loading={loading}
                onChange={(e, s) => chooseSheet(s)}
                getOptionLabel={(s) => `${s.sheet_number} · ${fmtDate(s.made_at)}`}
                isOptionEqualToValue={(a, b) => a.key === b.key}
                renderOption={(props, s) => (
                  <li {...props} key={s.key}>
                    <Box>
                      <b>{s.sheet_number}</b> · {fmtDate(s.made_at)}
                      <Typography variant="caption" color="textSecondary" component="div">
                        {s.parties.map((p) => p.name).join(', ')}
                      </Typography>
                    </Box>
                  </li>
                )}
                noOptionsText="No recent supply sheet with invoices out"
                renderInput={(params) => <TextField {...params} size="small" placeholder="Supply sheet (SS no.)" />}
              />
              <Autocomplete
                sx={{ flexGrow: 1, maxWidth: 420 }}
                options={sheet?.parties || []}
                value={party}
                disabled={!sheet}
                onChange={(e, p) => chooseParty(p)}
                getOptionLabel={(p) => p.name}
                isOptionEqualToValue={(a, b) => a.name === b.name}
                renderInput={(params) => <TextField {...params} size="small" placeholder="Party" />}
              />
              <Button variant="outlined" startIcon={<IconRefresh size={18} />} onClick={load} disabled={loading}>
                Refresh
              </Button>
            </Box>
          </CardContent>
        </Card>
      </Grid>

      {party && sheet && (
        <Grid item xs={12}>
          <Card variant="outlined">
            <CardContent>
              <Typography variant="h4" gutterBottom>
                2. Invoices of {party.name} on {sheet.sheet_number} that came back
              </Typography>
              <TableContainer>
                <Table size="small">
                  <TableHead>
                    <TableRow>
                      <TableCell padding="checkbox" />
                      <TableCell>Invoice No</TableCell>
                      <TableCell>Order No</TableCell>
                      <TableCell>Invoice Date</TableCell>
                      <TableCell align="right">Invoice Value</TableCell>
                      <TableCell align="right">Cases on sheet</TableCell>
                      <TableCell align="right" sx={{ width: 140 }}>
                        Cases came back
                      </TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {invoices.map((i) => {
                      const on = selected.includes(i.supply_sheet_id);
                      return (
                        <TableRow key={i.supply_sheet_id} hover onClick={() => toggle(i)} sx={{ cursor: 'pointer' }}>
                          <TableCell padding="checkbox">
                            <Checkbox checked={on} />
                          </TableCell>
                          <TableCell sx={{ fontWeight: 600 }}>{i.invoice_number}</TableCell>
                          <TableCell>{i.order_number}</TableCell>
                          <TableCell>{fmtDate(i.invoice_date)}</TableCell>
                          <TableCell align="right">{fmtMoney(i.invoice_value)}</TableCell>
                          <TableCell align="right">{i.cases ?? '—'}</TableCell>
                          <TableCell align="right" onClick={(e) => e.stopPropagation()}>
                            <TextField
                              size="small"
                              value={cases[i.supply_sheet_id] || ''}
                              onChange={(e) => setCase(i.supply_sheet_id, e.target.value)}
                              disabled={!on}
                              error={on && badCases.includes(i)}
                              placeholder="Cases"
                              inputProps={{ inputMode: 'numeric', style: { textAlign: 'right', width: 60 } }}
                            />
                          </TableCell>
                        </TableRow>
                      );
                    })}
                  </TableBody>
                </Table>
              </TableContainer>
              <Box display="flex" gap={1} alignItems="center" mt={2}>
                <Typography variant="body2" sx={{ flexGrow: 1 }} color={badCases.length ? 'error' : 'textSecondary'}>
                  {badCases.length
                    ? `Cases for ${badCases.map((i) => i.invoice_number).join(', ')}: 1 to the cases on the sheet.`
                    : `${chosen.length} invoice${chosen.length === 1 ? '' : 's'} chosen`}
                </Typography>
                <Button
                  variant="contained"
                  startIcon={saving ? <CircularProgress size={16} color="inherit" /> : <IconArrowBackUp size={18} />}
                  disabled={!chosen.length || badCases.length > 0 || saving}
                  onClick={record}
                >
                  Record return
                </Button>
              </Box>
            </CardContent>
          </Card>
        </Grid>
      )}

      <Grid item xs={12}>
        <Card variant="outlined">
          <CardContent>
            <Typography variant="h4" gutterBottom>
              Recent returns
            </Typography>
            {recent.length === 0 ? (
              <Typography variant="body2" color="textSecondary">
                None recorded yet.
              </Typography>
            ) : (
              <TableContainer>
                <Table size="small">
                  <TableHead>
                    <TableRow>
                      <TableCell>When</TableCell>
                      <TableCell>Sheet</TableCell>
                      <TableCell>Party</TableCell>
                      <TableCell>Invoice No</TableCell>
                      <TableCell align="right">Cases back / on sheet</TableCell>
                      <TableCell>By</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {recent.map((r) => (
                      <TableRow key={r.return_id}>
                        <TableCell>{fmtDateTime(r.returned_at)}</TableCell>
                        <TableCell>{r.sheet_number}</TableCell>
                        <TableCell>{r.party}<BlacklistMark name={r.party} /></TableCell>
                        <TableCell>{r.invoice_number}</TableCell>
                        <TableCell align="right">
                          {r.cases} / {r.sheet_cases ?? '—'}
                        </TableCell>
                        <TableCell>{r.returned_by || '—'}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </TableContainer>
            )}
          </CardContent>
        </Card>
      </Grid>
    </Grid>
  );
};

const SupplySheetReturn = () => {
  const [snackbar, setSnackbar] = useState({ open: false, message: '', severity: 'success' });
  const notify = useCallback((message, severity = 'success') => setSnackbar({ open: true, message, severity }), []);
  const close = () => setSnackbar((s) => ({ ...s, open: false }));
  return (
    <MainCard title="Supply Sheet Return">
      <SupplySheetReturnBody notify={notify} />
      <Snackbar open={snackbar.open} autoHideDuration={8000} onClose={close} anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}>
        <Alert onClose={close} severity={snackbar.severity}>
          {snackbar.message}
        </Alert>
      </Snackbar>
    </MainCard>
  );
};

export default SupplySheetReturn;
