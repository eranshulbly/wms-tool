// Supply Sheet → Routes → Cities: the route (transporter) of each city. Every dealer in a
// city goes on its route, unless the dealer is set on a route of its own (shown on the
// route's dealer list). A dealer's city is its Outlet Master city, by GSTIN.
// Open a city to see its dealers and each one's route — the city's, or one set for the
// dealer — and change it there.
// Set here city by city, or all at once by uploading a City | Transporter file (checked and
// shown first; confirming REPLACES the whole city mapping, new transporters become routes).

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  IconButton,
  MenuItem,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography
} from '@material-ui/core';
import { IconChevronDown, IconChevronRight, IconUpload } from '@tabler/icons';

import {
  addRouteDealer,
  getRouteCities,
  removeRouteDealer,
  setCityRoute,
  uploadCityMapping
} from '../../services/supplySheetService';

const errMsg = (e, fallback) => e?.response?.data?.msg || fallback;

const STATUS = {
  ok: { label: 'Unchanged', color: 'default' },
  add: { label: 'Given a route', color: 'success' },
  move: { label: 'Changed', color: 'warning' },
  blank: { label: 'No transporter', color: 'default' },
  duplicate: { label: 'Repeated', color: 'default' },
  error: { label: 'Error', color: 'error' }
};
const STATUS_ORDER = ['error', 'move', 'add', 'blank', 'duplicate', 'ok'];

const RouteCities = ({ routes, notify, onChanged }) => {
  const [cities, setCities] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [onlyUnset, setOnlyUnset] = useState(false);
  const [onlyOwn, setOnlyOwn] = useState(false);
  const [open, setOpen] = useState({}); // {CITY: true}
  const [saving, setSaving] = useState('');
  const [upload, setUpload] = useState(null); // { file, check }
  const [uploading, setUploading] = useState(false);
  const fileRef = useRef(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await getRouteCities();
      setCities(data.cities || []);
    } catch (e) {
      notify(errMsg(e, 'Could not load the cities.'), 'error');
    } finally {
      setLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    load();
  }, [load]);

  const active = routes.filter((r) => r.is_active);
  const q = search.trim().toUpperCase();
  const dealerHit = useCallback((d) => q.length >= 2 && (d.name || '').toUpperCase().includes(q), [q]);
  const shown = useMemo(
    () =>
      cities.filter(
        (c) =>
          (!q || c.city.includes(q) || (c.dealer_list || []).some(dealerHit)) &&
          (!onlyUnset || !c.route_id) &&
          (!onlyOwn || c.own_route_dealers > 0)
      ),
    [cities, q, dealerHit, onlyUnset, onlyOwn]
  );
  const unset = cities.filter((c) => !c.route_id && (c.outlets || c.dealers)).length;
  const ownCount = cities.reduce((n, c) => n + (c.own_route_dealers || 0), 0);
  // A city is open when clicked, when the dealer search matches one of its dealers, or
  // when showing only dealers set on their own route.
  const isOpen = (c) =>
    open[c.city] ?? (onlyOwn || (!!q && !c.city.includes(q) && (c.dealer_list || []).some(dealerHit)));

  const changeDealer = async (d, value) => {
    setSaving(`d${d.dealer_id}`);
    try {
      if (value === 'city') {
        await removeRouteDealer(d.route_id, d.dealer_id);
        notify(`${d.name}: back on its city's route.`);
      } else {
        await addRouteDealer(value, d.dealer_id, true);
        notify(`${d.name}: ${routes.find((r) => r.route_id === value)?.name}.`);
      }
      await load();
      onChanged();
    } catch (e) {
      notify(errMsg(e, 'Could not change the dealer.'), 'error');
    } finally {
      setSaving('');
    }
  };

  const change = async (c, routeId) => {
    setSaving(c.city);
    try {
      await setCityRoute(c.city, routeId);
      const name = active.find((r) => r.route_id === routeId)?.name;
      notify(routeId ? `${c.city}: ${name}.` : `${c.city}: no route.`);
      await load();
      onChanged();
    } catch (e) {
      notify(errMsg(e, 'Could not change the city.'), 'error');
    } finally {
      setSaving('');
    }
  };

  const checkFile = async (file) => {
    if (!file) return;
    setUploading(true);
    try {
      setUpload({ file, check: await uploadCityMapping(file, false) });
    } catch (e) {
      notify(errMsg(e, 'Could not read the file.'), 'error');
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = '';
    }
  };

  const applyFile = async () => {
    setUploading(true);
    try {
      const data = await uploadCityMapping(upload.file, true);
      const s = data.summary || {};
      setUpload(null);
      notify(`City mapping saved: ${s.cities} cities on ${s.routes} routes${s.new_routes?.length ? `, ${s.new_routes.length} new` : ''}.`);
      await load();
      onChanged();
    } catch (e) {
      const d = e?.response?.data;
      if (d?.check) setUpload((u) => ({ ...u, check: d.check }));
      notify(errMsg(e, 'Could not save the city mapping.'), 'error');
    } finally {
      setUploading(false);
    }
  };

  const sum = upload?.check?.summary;
  const rows = useMemo(
    () =>
      upload
        ? [...(upload.check.rows || [])].sort(
            (a, b) => STATUS_ORDER.indexOf(a.status) - STATUS_ORDER.indexOf(b.status) || a.row - b.row
          )
        : [],
    [upload]
  );

  return (
    <Card variant="outlined">
      <CardContent>
        <Box display="flex" alignItems="center" gap={1} flexWrap="wrap" mb={1}>
          <Typography variant="h4" sx={{ flexGrow: 1 }}>
            Cities
          </Typography>
          <Button
            variant="outlined"
            startIcon={uploading && !upload ? <CircularProgress size={16} /> : <IconUpload size={18} />}
            disabled={uploading}
            onClick={() => fileRef.current && fileRef.current.click()}
          >
            Upload city mapping
          </Button>
          <input
            ref={fileRef}
            type="file"
            hidden
            accept=".xlsx,.xls,.csv"
            onChange={(e) => checkFile(e.target.files && e.target.files[0])}
          />
        </Box>
        <Typography variant="body2" color="textSecondary" mb={1.5}>
          Every dealer in a city goes on the city&apos;s route (transporter), unless the dealer is set on a route of its own.
          The city is the dealer&apos;s Outlet Master city. The upload is a City | Transporter file and replaces all cities.
        </Typography>
        <Box display="flex" gap={1} mb={1.5} flexWrap="wrap" alignItems="center">
          <TextField
            size="small"
            placeholder="Search city or dealer"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <Chip
            label={`${unset} cit${unset === 1 ? 'y' : 'ies'} with outlets and no route`}
            color={onlyUnset ? 'warning' : 'default'}
            variant={onlyUnset ? 'filled' : 'outlined'}
            onClick={() => setOnlyUnset((v) => !v)}
          />
          <Chip
            label={`${ownCount} dealer${ownCount === 1 ? '' : 's'} set on a route of their own`}
            color={onlyOwn ? 'primary' : 'default'}
            variant={onlyOwn ? 'filled' : 'outlined'}
            onClick={() => {
              setOnlyOwn((v) => !v);
              setOpen({});
            }}
          />
        </Box>
        {loading ? (
          <Box display="flex" justifyContent="center" py={3}>
            <CircularProgress size={24} />
          </Box>
        ) : (
          <TableContainer sx={{ maxHeight: 480 }}>
            <Table size="small" stickyHeader>
              <TableHead>
                <TableRow>
                  <TableCell>City</TableCell>
                  <TableCell align="right">Outlets</TableCell>
                  <TableCell align="right">Dealers</TableCell>
                  <TableCell sx={{ width: 260 }}>Route (transporter)</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {shown.map((c) => (
                  <React.Fragment key={c.city}>
                  <TableRow hover>
                    <TableCell sx={{ fontWeight: 600 }}>
                      {c.dealer_list?.length ? (
                        <Box
                          component="span"
                          sx={{ cursor: 'pointer', display: 'inline-flex', alignItems: 'center' }}
                          onClick={() => setOpen((o) => ({ ...o, [c.city]: !isOpen(c) }))}
                        >
                          <IconButton size="small" sx={{ mr: 0.5 }}>
                            {isOpen(c) ? <IconChevronDown size={16} /> : <IconChevronRight size={16} />}
                          </IconButton>
                          {c.city}
                        </Box>
                      ) : (
                        <Box component="span" sx={{ pl: 4.5 }}>
                          {c.city}
                        </Box>
                      )}
                    </TableCell>
                    <TableCell align="right">{c.outlets || '—'}</TableCell>
                    <TableCell align="right">
                      {c.dealers || '—'}
                      {c.own_route_dealers > 0 && (
                        <Typography variant="caption" color="textSecondary" component="div">
                          {c.own_route_dealers} set on their own
                        </Typography>
                      )}
                    </TableCell>
                    <TableCell>
                      <TextField
                        select
                        size="small"
                        fullWidth
                        value={c.route_id || ''}
                        disabled={saving === c.city}
                        onChange={(e) => change(c, e.target.value ? Number(e.target.value) : null)}
                        SelectProps={{ displayEmpty: true }}
                      >
                        <MenuItem value="">
                          <em>No route</em>
                        </MenuItem>
                        {active.map((r) => (
                          <MenuItem key={r.route_id} value={r.route_id}>
                            {r.name}
                          </MenuItem>
                        ))}
                      </TextField>
                    </TableCell>
                  </TableRow>
                  {isOpen(c) &&
                    (c.dealer_list || [])
                      .filter((d) => !onlyOwn || d.via === 'dealer')
                      .map((d) => {
                        const own = d.via === 'dealer';
                        const extra = own && !active.some((r) => r.route_id === d.route_id);
                        return (
                          <TableRow key={`d${d.dealer_id}`} sx={{ bgcolor: dealerHit(d) ? 'action.selected' : 'action.hover' }}>
                            <TableCell colSpan={3} sx={{ pl: 7 }}>
                              {d.name}
                              {d.gstin && (
                                <Typography variant="caption" color="textSecondary" sx={{ ml: 1 }}>
                                  {d.gstin}
                                </Typography>
                              )}
                              {own && <Chip size="small" color="primary" variant="outlined" label="Set for this dealer" sx={{ ml: 1 }} />}
                            </TableCell>
                            <TableCell>
                              <TextField
                                select
                                size="small"
                                fullWidth
                                value={own ? d.route_id : 'city'}
                                disabled={saving === `d${d.dealer_id}`}
                                onChange={(e) => changeDealer(d, e.target.value === 'city' ? 'city' : Number(e.target.value))}
                              >
                                <MenuItem value="city">
                                  <em>City&apos;s route{c.route_name ? ` (${c.route_name})` : ' (none)'}</em>
                                </MenuItem>
                                {extra && <MenuItem value={d.route_id}>{d.route_name} (inactive)</MenuItem>}
                                {active.map((r) => (
                                  <MenuItem key={r.route_id} value={r.route_id}>
                                    {r.name}
                                  </MenuItem>
                                ))}
                              </TextField>
                            </TableCell>
                          </TableRow>
                        );
                      })}
                  </React.Fragment>
                ))}
                {!shown.length && (
                  <TableRow>
                    <TableCell colSpan={4} sx={{ color: 'text.secondary' }}>
                      No city matches.
                    </TableCell>
                  </TableRow>
                )}
              </TableBody>
            </Table>
          </TableContainer>
        )}
      </CardContent>

      <Dialog open={!!upload} onClose={() => !uploading && setUpload(null)} maxWidth="md" fullWidth>
        <DialogTitle>Upload city mapping — {upload?.file?.name}</DialogTitle>
        <DialogContent dividers>
          {sum && (
            <>
              {sum.errors > 0 ? (
                <Alert severity="error" sx={{ mb: 2 }}>
                  {sum.errors} row{sum.errors === 1 ? ' has an error' : 's have errors'} (listed first). Fix the file and
                  upload it again — nothing is saved until every row is good.
                </Alert>
              ) : (
                <Alert severity="warning" sx={{ mb: 2 }}>
                  Saving REPLACES the route of every city with this file&apos;s. Nothing has changed yet.
                </Alert>
              )}
              <Box display="flex" gap={1} flexWrap="wrap" mb={2}>
                <Chip label={`${sum.cities} cities on ${sum.routes} routes`} />
                {sum.added > 0 && <Chip color="success" label={`${sum.added} given a route`} />}
                {sum.moved > 0 && <Chip color="warning" label={`${sum.moved} changed`} />}
                {sum.unchanged > 0 && <Chip label={`${sum.unchanged} unchanged`} />}
                {sum.blank > 0 && <Chip label={`${sum.blank} with no transporter`} />}
                {sum.removed > 0 && <Chip color="warning" label={`${sum.removed} lose their route`} />}
                {sum.errors > 0 && <Chip color="error" label={`${sum.errors} errors`} />}
              </Box>
              {sum.new_routes.length > 0 && (
                <Typography variant="body2" mb={1}>
                  <b>New routes:</b> {sum.new_routes.join(', ')}
                </Typography>
              )}
              {upload.check.removed.length > 0 && (
                <Typography variant="body2" mb={1} color="warning.main">
                  <b>Lose their route:</b> {upload.check.removed.map((x) => `${x.city} (${x.route})`).join(', ')}
                </Typography>
              )}
              <TableContainer sx={{ maxHeight: 420 }}>
                <Table size="small" stickyHeader>
                  <TableHead>
                    <TableRow>
                      <TableCell>Row</TableCell>
                      <TableCell>Status</TableCell>
                      <TableCell>City</TableCell>
                      <TableCell>Transporter</TableCell>
                      <TableCell>Note</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {rows.map((r) => (
                      <TableRow key={r.row}>
                        <TableCell>{r.row}</TableCell>
                        <TableCell>
                          <Chip size="small" color={STATUS[r.status]?.color || 'default'} label={STATUS[r.status]?.label || r.status} />
                        </TableCell>
                        <TableCell>{r.city}</TableCell>
                        <TableCell>{r.route || '—'}</TableCell>
                        <TableCell>{r.message}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </TableContainer>
            </>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setUpload(null)} disabled={uploading}>
            Cancel
          </Button>
          <Button
            variant="contained"
            color="warning"
            disabled={uploading || !sum || sum.errors > 0}
            startIcon={uploading ? <CircularProgress size={16} color="inherit" /> : null}
            onClick={applyFile}
          >
            Replace the city mapping
          </Button>
        </DialogActions>
      </Dialog>
    </Card>
  );
};

export default RouteCities;
