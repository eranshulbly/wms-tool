// Supply Sheet → Routes: which dealers go out together — a route is a transporter.
//
// A dealer's route: the one set for the dealer itself, else its city's (Cities, below —
// RouteCities.js). Kept here by hand — add / rename / make inactive a route, set a dealer on
// it (one on another route is moved only after asking), take that off (back to its city's
// route) — or all at once: the city mapping by a City | Transporter upload, the dealers set
// on their own by downloading the dealer mapping, editing it and uploading it back (checked
// first; confirming REPLACES the whole dealer mapping).
//
// The Supply Sheet page lists one route's waiting invoices; a dealer on no route is on the
// Unmapped route there.
//
// Two tabs: "Create & view routes" (add, rename, make inactive; a route's cities and dealers)
// and "Set route" (each city's route and the dealers in it — RouteCities.js — and the dealer
// mapping download / upload).

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSelector } from 'react-redux';
import {
  Alert,
  Autocomplete,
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
  Divider,
  FormControlLabel,
  Grid,
  IconButton,
  List,
  ListItemButton,
  ListItemText,
  MenuItem,
  Snackbar,
  Switch,
  Tab,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Tabs,
  TextField,
  Tooltip,
  Typography
} from '@material-ui/core';
import { IconDownload, IconHistory, IconPencil, IconPlus, IconTrash, IconUpload } from '@tabler/icons';

import MainCard from '../../ui-component/cards/MainCard';
import RouteCities from './RouteCities';
import {
  addRouteDealer,
  createRoute,
  downloadRouteMapping,
  getRouteDealers,
  getRouteHistory,
  getRoutes,
  getUnroutedDealers,
  removeRouteDealer,
  searchRouteDealers,
  updateRoute,
  uploadRouteMapping
} from '../../services/supplySheetService';
import BlacklistMark from '../../ui-component/BlacklistMark';

const TAB_KEY = 'supplyRoutesTab';
// The Unmapped "route": the dealers on no route, listed with the routes; not a real route.
const UNMAPPED = 'unmapped';

const errMsg = (e, fallback) => e?.response?.data?.msg || fallback;

const fmtWhen = (iso) => {
  if (!iso) return '—';
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? '—'
    : d.toLocaleString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
};

const saveBlob = (blob, filename) => {
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.URL.revokeObjectURL(url);
};

const STATUS = {
  ok: { label: 'Unchanged', color: 'default' },
  add: { label: 'Added', color: 'success' },
  move: { label: 'Moved', color: 'warning' },
  new: { label: 'New dealer', color: 'info' },
  duplicate: { label: 'Repeated', color: 'default' },
  route_only: { label: 'Route only', color: 'default' },
  error: { label: 'Error', color: 'error' }
};
const STATUS_ORDER = ['error', 'move', 'new', 'add', 'duplicate', 'route_only', 'ok'];

const SupplyRoutes = () => {
  // City and dealer route changes are for admins only (the server refuses them otherwise).
  const { user } = useSelector((state) => state.account);
  const canEdit = user?.role === 'admin';
  const [tab, setTab] = useState(() => (window.localStorage.getItem(TAB_KEY) === 'set' ? 'set' : 'routes'));
  const chooseTab = (t) => {
    setTab(t);
    window.localStorage.setItem(TAB_KEY, t);
  };
  const [routes, setRoutes] = useState([]);
  const [lastMapping, setLastMapping] = useState(null);
  const [unroutedCount, setUnroutedCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [showInactive, setShowInactive] = useState(false);
  const [routeId, setRouteId] = useState(null);
  const [detail, setDetail] = useState(null); // { route, dealers }
  const [detailLoading, setDetailLoading] = useState(false);
  const [newName, setNewName] = useState('');
  const [busy, setBusy] = useState(false);
  const [rename, setRename] = useState(null); // { route_id, name }
  const [search, setSearch] = useState('');
  const [options, setOptions] = useState([]);
  const [searching, setSearching] = useState(false);
  const [moveAsk, setMoveAsk] = useState(null); // { dealer, from_route }
  const [unrouted, setUnrouted] = useState(null); // list, dialog open when not null
  const [history, setHistory] = useState(null);
  const [upload, setUpload] = useState(null); // { file, check } — the checked file, dialog open
  const [uploading, setUploading] = useState(false);
  const [snackbar, setSnackbar] = useState({ open: false, message: '', severity: 'success' });
  const fileRef = useRef(null);

  const notify = useCallback((message, severity = 'success') => setSnackbar({ open: true, message, severity }), []);

  const loadRoutes = useCallback(async () => {
    setLoading(true);
    try {
      const data = await getRoutes();
      setRoutes(data.routes || []);
      setLastMapping(data.last_mapping || null);
      setUnroutedCount(data.unrouted_count || 0);
    } catch (e) {
      notify(errMsg(e, 'Could not load the routes.'), 'error');
    } finally {
      setLoading(false);
    }
  }, [notify]);

  const loadDetail = useCallback(async (id) => {
    if (!id) {
      setDetail(null);
      return;
    }
    setDetailLoading(true);
    try {
      if (id === UNMAPPED) {
        const data = await getUnroutedDealers();
        setDetail({ route: { route_id: UNMAPPED, name: 'Unmapped', unmapped: true }, cities: [], dealers: data.dealers || [] });
      } else {
        setDetail(await getRouteDealers(id));
      }
    } catch (e) {
      setDetail(null);
      notify(errMsg(e, 'Could not load the route.'), 'error');
    } finally {
      setDetailLoading(false);
    }
  }, [notify]);

  useEffect(() => {
    loadRoutes();
  }, [loadRoutes]);

  useEffect(() => {
    loadDetail(routeId);
  }, [routeId, loadDetail]);

  const refresh = useCallback(() => {
    loadRoutes();
    loadDetail(routeId);
  }, [loadRoutes, loadDetail, routeId]);

  // Dealer search, as the user types (2+ characters).
  useEffect(() => {
    const q = search.trim();
    if (q.length < 2) {
      setOptions([]);
      return undefined;
    }
    let live = true;
    setSearching(true);
    const t = setTimeout(async () => {
      try {
        const data = await searchRouteDealers(q);
        if (live) setOptions(data.dealers || []);
      } catch (e) {
        if (live) setOptions([]);
      } finally {
        if (live) setSearching(false);
      }
    }, 300);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [search]);

  const shown = useMemo(() => routes.filter((r) => showInactive || r.is_active), [routes, showInactive]);
  const inactiveCount = routes.filter((r) => !r.is_active).length;

  const add = async () => {
    setBusy(true);
    try {
      const data = await createRoute(newName);
      setNewName('');
      notify(`Route ${data.route.name} added.`);
      await loadRoutes();
      setRouteId(data.route.route_id);
    } catch (e) {
      notify(errMsg(e, 'Could not add the route.'), 'error');
    } finally {
      setBusy(false);
    }
  };

  const saveRename = async () => {
    setBusy(true);
    try {
      await updateRoute(rename.route_id, { name: rename.name });
      setRename(null);
      notify('Route renamed.');
      refresh();
    } catch (e) {
      notify(errMsg(e, 'Could not rename the route.'), 'error');
    } finally {
      setBusy(false);
    }
  };

  const setActive = async (route, active) => {
    setBusy(true);
    try {
      await updateRoute(route.route_id, { is_active: active });
      notify(active ? `${route.name} is active again.` : `${route.name} is now inactive.`);
      refresh();
    } catch (e) {
      notify(errMsg(e, 'Could not change the route.'), 'error');
    } finally {
      setBusy(false);
    }
  };

  const addDealer = async (dealer, move = false) => {
    if (!dealer || !routeId) return;
    setBusy(true);
    try {
      const data = await addRouteDealer(routeId, dealer.dealer_id, move);
      notify(data.moved_from ? `${dealer.name} moved here from ${data.moved_from}.` : `${dealer.name} set on this route.`);
      setMoveAsk(null);
      setSearch('');
      setOptions([]);
      refresh();
      if (unrouted) setUnrouted((u) => (u || []).filter((d) => d.dealer_id !== dealer.dealer_id));
    } catch (e) {
      const d = e?.response?.data;
      if (d?.code === 'on_other_route') setMoveAsk({ dealer, from_route: d.from_route });
      else notify(errMsg(e, 'Could not add the dealer.'), 'error');
    } finally {
      setBusy(false);
    }
  };

  const removeDealer = async (dealer) => {
    if (!window.confirm(`Take ${dealer.name} off ${detail.route.name}? It goes back to its city's route (if its city has one).`))
      return;
    setBusy(true);
    try {
      await removeRouteDealer(routeId, dealer.dealer_id);
      notify(`${dealer.name} taken off ${detail.route.name} — back to its city's route.`);
      refresh();
    } catch (e) {
      notify(errMsg(e, 'Could not remove the dealer.'), 'error');
    } finally {
      setBusy(false);
    }
  };

  // Unmapped: put the dealer on a route of its own.
  const setOnRoute = async (dealer, rid) => {
    setBusy(true);
    try {
      await addRouteDealer(rid, dealer.dealer_id, true);
      notify(`${dealer.name} set on ${routes.find((r) => r.route_id === rid)?.name}.`);
      refresh();
    } catch (e) {
      notify(errMsg(e, 'Could not set the route.'), 'error');
    } finally {
      setBusy(false);
    }
  };

  const openUnrouted = async () => {
    setUnrouted([]);
    try {
      const data = await getUnroutedDealers();
      setUnrouted(data.dealers || []);
    } catch (e) {
      setUnrouted(null);
      notify(errMsg(e, 'Could not load the dealers.'), 'error');
    }
  };

  const openHistory = async () => {
    setHistory([]);
    try {
      const data = await getRouteHistory();
      setHistory(data.history || []);
    } catch (e) {
      setHistory(null);
      notify(errMsg(e, 'Could not load the history.'), 'error');
    }
  };

  const download = async () => {
    try {
      const { blob, filename } = await downloadRouteMapping();
      saveBlob(blob, filename);
    } catch (e) {
      notify('Could not download the mapping.', 'error');
    }
  };

  const checkFile = async (file) => {
    if (!file) return;
    setUploading(true);
    try {
      const data = await uploadRouteMapping(file, false);
      setUpload({ file, check: data });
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
      const data = await uploadRouteMapping(upload.file, true);
      const s = data.summary || {};
      setUpload(null);
      notify(`New mapping saved: ${s.routes} route(s), ${s.dealers} dealer(s)${s.new_dealers ? `, ${s.new_dealers} new dealer(s)` : ''}.`);
      setRouteId(null);
      loadRoutes();
    } catch (e) {
      const d = e?.response?.data;
      if (d?.check) setUpload((u) => ({ ...u, check: d.check }));
      notify(errMsg(e, 'Could not save the mapping.'), 'error');
    } finally {
      setUploading(false);
    }
  };

  const route = detail?.route;
  const sortedRows = useMemo(
    () =>
      upload
        ? [...(upload.check.rows || [])].sort(
            (a, b) => STATUS_ORDER.indexOf(a.status) - STATUS_ORDER.indexOf(b.status) || a.row - b.row
          )
        : [],
    [upload]
  );
  const sum = upload?.check?.summary;

  return (
    <MainCard title="Routes">
      <Box display="flex" alignItems="center" gap={1} mb={2}>
        <Tabs value={tab} onChange={(_, t) => chooseTab(t)} sx={{ flexGrow: 1 }}>
          <Tab value="routes" label="Create & view routes" />
          <Tab value="set" label="Set route" />
        </Tabs>
        <Button startIcon={<IconHistory size={18} />} onClick={openHistory}>
          History
        </Button>
      </Box>
      {!canEdit && (
        <Alert severity="info" sx={{ mb: 2 }}>
          Only an admin can change the route of a city or a dealer. You can see them here.
        </Alert>
      )}
      <Grid container spacing={2}>
        {tab === 'set' && (
          <>
        <Grid item xs={12}>
          <Typography variant="body2" color="textSecondary">
            A route is a transporter. Every dealer in a city goes on the city&apos;s route, unless the dealer is set on a
            route of its own: open a city to see its dealers and change any of them. To set many dealers on their own routes
            at once, download the dealer mapping, edit it in Excel and upload it back: that upload replaces all the dealers
            set on their own (not the cities).
          </Typography>
        </Grid>

        <Grid item xs={12}>
          <Box display="flex" gap={1} flexWrap="wrap" alignItems="center">
            <Button variant="outlined" startIcon={<IconDownload size={18} />} onClick={download}>
              Download dealer mapping
            </Button>
            <Button
              variant="outlined"
              startIcon={uploading && !upload ? <CircularProgress size={16} /> : <IconUpload size={18} />}
              disabled={uploading || !canEdit}
              onClick={() => fileRef.current && fileRef.current.click()}
            >
              Upload dealer mapping
            </Button>
            <input
              ref={fileRef}
              type="file"
              hidden
              accept=".xlsx,.xls,.csv"
              onChange={(e) => checkFile(e.target.files && e.target.files[0])}
            />
            <Box flexGrow={1} />
            {lastMapping && (
              <Typography variant="caption" color="textSecondary">
                Last mapping uploaded {fmtWhen(lastMapping.uploaded_at)} by {lastMapping.uploaded_by || '—'} (
                {lastMapping.route_count} routes, {lastMapping.dealer_count} dealers)
              </Typography>
            )}
          </Box>
        </Grid>

        {unroutedCount > 0 && (
          <Grid item xs={12}>
            <Alert
              severity="warning"
              action={
                <Button color="inherit" size="small" onClick={openUnrouted}>
                  Show
                </Button>
              }
            >
              {unroutedCount} dealer{unroutedCount === 1 ? ' is' : 's are'} on no route (no city, or a city with no route).
              Their invoices go on the Unmapped route until their city gets a route or they are set on one.
            </Alert>
          </Grid>
        )}


        {/* Cities: the route of every dealer in the city */}
        <Grid item xs={12}>
          <RouteCities routes={routes} notify={notify} onChanged={refresh} canEdit={canEdit} />
        </Grid>
          </>
        )}

        {tab === 'routes' && (
          <>
        <Grid item xs={12}>
          <Typography variant="body2" color="textSecondary">
            A route is a transporter. Add routes here, rename them or make them inactive, and choose one to see its cities
            and dealers. Give routes their cities and dealers under Set route.
          </Typography>
        </Grid>

        {/* Routes */}
        <Grid item xs={12} md={4}>
          <Card variant="outlined">
            <CardContent>
              <Typography variant="h4" gutterBottom>
                Routes
              </Typography>
              <Box display="flex" gap={1} mb={1}>
                <TextField
                  size="small"
                  fullWidth
                  placeholder="New route name"
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && newName.trim() && add()}
                  inputProps={{ maxLength: 100 }}
                />
                <Button variant="contained" startIcon={<IconPlus size={18} />} disabled={!newName.trim() || busy} onClick={add}>
                  Add
                </Button>
              </Box>
              {loading ? (
                <Box display="flex" justifyContent="center" py={3}>
                  <CircularProgress size={24} />
                </Box>
              ) : shown.length === 0 ? (
                <Alert severity="info">No routes yet. Add one above, or upload a mapping.</Alert>
              ) : (
                <List dense sx={{ maxHeight: 520, overflow: 'auto' }}>
                  {shown.map((r) => (
                    <ListItemButton key={r.route_id} selected={r.route_id === routeId} onClick={() => setRouteId(r.route_id)}>
                      <ListItemText
                        primary={r.name}
                        secondary={`${r.cities.length} cit${r.cities.length === 1 ? 'y' : 'ies'} · ${r.dealer_count} dealer${
                          r.dealer_count === 1 ? '' : 's'
                        }${r.own_dealer_count ? ` (${r.own_dealer_count} set on it)` : ''}${r.is_active ? '' : ' · inactive'}`}
                        primaryTypographyProps={{ sx: { fontWeight: 600, color: r.is_active ? 'inherit' : 'text.disabled' } }}
                      />
                    </ListItemButton>
                  ))}
                  <Divider sx={{ my: 0.5 }} />
                  <ListItemButton selected={routeId === UNMAPPED} onClick={() => setRouteId(UNMAPPED)}>
                    <ListItemText
                      primary="Unmapped"
                      secondary={`${unroutedCount} dealer${unroutedCount === 1 ? '' : 's'} on no route`}
                      primaryTypographyProps={{ sx: { fontWeight: 600, fontStyle: 'italic' } }}
                    />
                  </ListItemButton>
                </List>
              )}
              {inactiveCount > 0 && (
                <FormControlLabel
                  control={<Switch size="small" checked={showInactive} onChange={(e) => setShowInactive(e.target.checked)} />}
                  label={`Show ${inactiveCount} inactive`}
                />
              )}
            </CardContent>
          </Card>
        </Grid>

        {/* The chosen route's dealers */}
        <Grid item xs={12} md={8}>
          <Card variant="outlined">
            <CardContent>
              {!routeId ? (
                <Typography color="textSecondary">Choose a route to see and change its dealers.</Typography>
              ) : detailLoading && !detail ? (
                <Box display="flex" justifyContent="center" py={3}>
                  <CircularProgress size={24} />
                </Box>
              ) : route?.unmapped ? (
                <>
                  <Typography variant="h4" gutterBottom>
                    Unmapped
                  </Typography>
                  <Typography variant="body2" color="textSecondary" mb={1.5}>
                    Dealers on no route: no city found, or their city has no route. On the Supply Sheet their invoices are on
                    the Unmapped route. Give one a route here, or give its city a route under Set route.
                  </Typography>
                  {detail.dealers.length === 0 ? (
                    <Alert severity="success">Every dealer is on a route.</Alert>
                  ) : (
                    <TableContainer sx={{ maxHeight: 480 }}>
                      <Table size="small" stickyHeader>
                        <TableHead>
                          <TableRow>
                            <TableCell>Dealer</TableCell>
                            <TableCell>City</TableCell>
                            <TableCell>GSTIN</TableCell>
                            <TableCell sx={{ width: 220 }}>Set on route</TableCell>
                          </TableRow>
                        </TableHead>
                        <TableBody>
                          {detail.dealers.map((d) => (
                            <TableRow key={d.dealer_id} hover>
                              <TableCell sx={{ fontWeight: 600 }}>{d.name}<BlacklistMark name={d.name} /></TableCell>
                              <TableCell>{d.town || '—'}</TableCell>
                              <TableCell>{d.gstin || '—'}</TableCell>
                              <TableCell>
                                <TextField
                                  select
                                  size="small"
                                  fullWidth
                                  value=""
                                  disabled={busy || !canEdit}
                                  onChange={(e) => setOnRoute(d, Number(e.target.value))}
                                  SelectProps={{ displayEmpty: true }}
                                >
                                  <MenuItem value="">
                                    <em>Choose a route</em>
                                  </MenuItem>
                                  {routes
                                    .filter((r) => r.is_active)
                                    .map((r) => (
                                      <MenuItem key={r.route_id} value={r.route_id}>
                                        {r.name}
                                      </MenuItem>
                                    ))}
                                </TextField>
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </TableContainer>
                  )}
                  <Typography variant="caption" color="textSecondary" component="div" mt={1}>
                    {detail.dealers.length} dealer{detail.dealers.length === 1 ? '' : 's'}
                  </Typography>
                </>
              ) : route ? (
                <>
                  <Box display="flex" alignItems="center" gap={1} mb={1} flexWrap="wrap">
                    <Typography variant="h4" sx={{ flexGrow: 1 }}>
                      {route.name}
                      {!route.is_active && <Chip size="small" label="inactive" sx={{ ml: 1 }} />}
                    </Typography>
                    <Tooltip title="Rename">
                      <IconButton size="small" onClick={() => setRename({ route_id: route.route_id, name: route.name })}>
                        <IconPencil size={18} />
                      </IconButton>
                    </Tooltip>
                    {route.is_active ? (
                      <Tooltip title={detail.dealers.length || detail.cities.length ? 'Move its cities and dealers first' : ''}>
                        <span>
                          <Button
                            size="small"
                            disabled={busy || detail.dealers.length > 0 || detail.cities.length > 0}
                            onClick={() => setActive(route, false)}
                          >
                            Make inactive
                          </Button>
                        </span>
                      </Tooltip>
                    ) : (
                      <Button size="small" disabled={busy} onClick={() => setActive(route, true)}>
                        Make active
                      </Button>
                    )}
                  </Box>

                  <Box display="flex" gap={0.5} flexWrap="wrap" alignItems="center" mb={1.5}>
                    <Typography variant="body2" color="textSecondary" mr={0.5}>
                      Cities:
                    </Typography>
                    {detail.cities.length ? (
                      detail.cities.map((c) => <Chip key={c} size="small" label={c} />)
                    ) : (
                      <Typography variant="body2" color="textSecondary">
                        none — give it cities under Set route
                      </Typography>
                    )}
                  </Box>

                  {route.is_active && canEdit && (
                    <Autocomplete
                      sx={{ mb: 2 }}
                      options={options}
                      loading={searching}
                      value={null}
                      inputValue={search}
                      onInputChange={(e, v, reason) => reason !== 'reset' && setSearch(v)}
                      onChange={(e, d) => d && addDealer(d)}
                      filterOptions={(x) => x}
                      getOptionLabel={(d) => d.name || ''}
                      getOptionDisabled={(d) => d.route_id === route.route_id}
                      renderOption={(props, d) => (
                        <li {...props} key={d.dealer_id}>
                          <Box display="flex" justifyContent="space-between" width="100%" gap={2}>
                            <span>
                              {d.name}
                              <Typography component="span" variant="caption" color="textSecondary">
                                {d.town ? ` — ${d.town}` : ''}
                                {d.gstin ? ` · ${d.gstin}` : ''}
                              </Typography>
                            </span>
                            <Typography component="span" variant="caption" color={d.route_name ? 'warning.main' : 'textSecondary'}>
                              {d.route_id === route.route_id
                                ? `on this route${d.via === 'city' ? ' (by city)' : ''}`
                                : d.route_name
                                ? `on ${d.route_name}${d.via === 'city' ? ' (by city)' : ''}`
                                : 'no route'}
                            </Typography>
                          </Box>
                        </li>
                      )}
                      noOptionsText={search.trim().length < 2 ? 'Type 2 or more letters of the name or GSTIN' : 'No dealer found'}
                      renderInput={(params) => (
                        <TextField {...params} size="small" placeholder="Set a dealer on this route (over its city's) — search by name or GSTIN" />
                      )}
                    />
                  )}

                  {detail.dealers.length === 0 ? (
                    <Alert severity="info">No dealers on this route yet — give it cities, or set dealers on it.</Alert>
                  ) : (
                    <TableContainer sx={{ maxHeight: 480 }}>
                      <Table size="small" stickyHeader>
                        <TableHead>
                          <TableRow>
                            <TableCell>Dealer</TableCell>
                            <TableCell>City</TableCell>
                            <TableCell>On this route</TableCell>
                            <TableCell>GSTIN</TableCell>
                            <TableCell align="right" sx={{ width: 60 }} />
                          </TableRow>
                        </TableHead>
                        <TableBody>
                          {detail.dealers.map((d) => (
                            <TableRow key={d.dealer_id} hover>
                              <TableCell sx={{ fontWeight: 600 }}>{d.name}<BlacklistMark name={d.name} /></TableCell>
                              <TableCell>{d.town || '—'}</TableCell>
                              <TableCell>
                                {d.via === 'dealer' ? (
                                  <Chip size="small" color="info" label="Set for this dealer" />
                                ) : (
                                  <Typography variant="body2" color="textSecondary">
                                    By its city
                                  </Typography>
                                )}
                              </TableCell>
                              <TableCell>{d.gstin || '—'}</TableCell>
                              <TableCell align="right">
                                {d.via === 'dealer' && canEdit && (
                                  <Tooltip title="Take off this route — back to its city's route">
                                    <IconButton size="small" color="error" disabled={busy} onClick={() => removeDealer(d)}>
                                      <IconTrash size={18} />
                                    </IconButton>
                                  </Tooltip>
                                )}
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </TableContainer>
                  )}
                  <Typography variant="caption" color="textSecondary" component="div" mt={1}>
                    {detail.dealers.length} dealer{detail.dealers.length === 1 ? '' : 's'}
                  </Typography>
                </>
              ) : null}
            </CardContent>
          </Card>
        </Grid>

          </>
        )}
      </Grid>

      {/* Rename */}
      <Dialog open={!!rename} onClose={() => setRename(null)} maxWidth="xs" fullWidth>
        <DialogTitle>Rename route</DialogTitle>
        <DialogContent>
          <TextField
            autoFocus
            fullWidth
            size="small"
            sx={{ mt: 1 }}
            value={rename?.name || ''}
            onChange={(e) => setRename((r) => ({ ...r, name: e.target.value }))}
            inputProps={{ maxLength: 100 }}
          />
          <Typography variant="caption" color="textSecondary">
            Sheets already printed keep the old name.
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setRename(null)}>Cancel</Button>
          <Button variant="contained" disabled={busy || !rename?.name?.trim()} onClick={saveRename}>
            Save
          </Button>
        </DialogActions>
      </Dialog>

      {/* Move a dealer from another route */}
      <Dialog open={!!moveAsk} onClose={() => setMoveAsk(null)} maxWidth="xs" fullWidth>
        <DialogTitle>Move dealer?</DialogTitle>
        <DialogContent>
          <Typography>
            <b>{moveAsk?.dealer?.name}</b> is on route <b>{moveAsk?.from_route}</b>. A dealer can be on one route only —
            move it to <b>{route?.name}</b>?
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setMoveAsk(null)}>Cancel</Button>
          <Button variant="contained" color="warning" disabled={busy} onClick={() => addDealer(moveAsk.dealer, true)}>
            Move
          </Button>
        </DialogActions>
      </Dialog>

      {/* Dealers on no route */}
      <Dialog open={!!unrouted} onClose={() => setUnrouted(null)} maxWidth="md" fullWidth>
        <DialogTitle>Dealers on no route ({unrouted ? unrouted.length : 0})</DialogTitle>
        <DialogContent dividers>
          {route?.is_active ? (
            <Typography variant="body2" color="textSecondary" mb={1}>
              Add to the chosen route, {route.name}, with the + button.
            </Typography>
          ) : (
            <Typography variant="body2" color="textSecondary" mb={1}>
              Choose an active route first to add dealers to it from here.
            </Typography>
          )}
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Dealer</TableCell>
                <TableCell>Town</TableCell>
                <TableCell>GSTIN</TableCell>
                <TableCell />
              </TableRow>
            </TableHead>
            <TableBody>
              {(unrouted || []).map((d) => (
                <TableRow key={d.dealer_id}>
                  <TableCell>{d.name}<BlacklistMark name={d.name} /></TableCell>
                  <TableCell>{d.town || '—'}</TableCell>
                  <TableCell>{d.gstin || '—'}</TableCell>
                  <TableCell align="right">
                    <Tooltip title={route?.is_active ? `Add to ${route.name}` : ''}>
                      <span>
                        <IconButton size="small" disabled={busy || !route?.is_active || !canEdit} onClick={() => addDealer(d)}>
                          <IconPlus size={18} />
                        </IconButton>
                      </span>
                    </Tooltip>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setUnrouted(null)}>Close</Button>
        </DialogActions>
      </Dialog>

      {/* History */}
      <Dialog open={!!history} onClose={() => setHistory(null)} maxWidth="md" fullWidth>
        <DialogTitle>Route changes</DialogTitle>
        <DialogContent dividers>
          {history && history.length === 0 ? (
            <Typography color="textSecondary">No changes yet.</Typography>
          ) : (
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>When</TableCell>
                  <TableCell>Change</TableCell>
                  <TableCell>Route</TableCell>
                  <TableCell>Dealer</TableCell>
                  <TableCell>Note</TableCell>
                  <TableCell>By</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {(history || []).map((h, i) => (
                  // eslint-disable-next-line react/no-array-index-key
                  <TableRow key={i}>
                    <TableCell sx={{ whiteSpace: 'nowrap' }}>{fmtWhen(h.at)}</TableCell>
                    <TableCell>{h.action.replace('_', ' ')}</TableCell>
                    <TableCell>{h.route_name || '—'}</TableCell>
                    <TableCell>{h.dealer_name || '—'}</TableCell>
                    <TableCell>{h.detail || ''}</TableCell>
                    <TableCell>{h.user_name || '—'}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setHistory(null)}>Close</Button>
        </DialogActions>
      </Dialog>

      {/* Upload: the check, then confirm */}
      <Dialog open={!!upload} onClose={() => !uploading && setUpload(null)} maxWidth="lg" fullWidth>
        <DialogTitle>Upload mapping — {upload?.file?.name}</DialogTitle>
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
                  Saving REPLACES the whole route mapping with this file. Nothing has changed yet.
                </Alert>
              )}
              <Box display="flex" gap={1} flexWrap="wrap" mb={2}>
                <Chip label={`${sum.routes} routes`} />
                <Chip label={`${sum.dealers} dealers`} />
                {sum.unchanged > 0 && <Chip label={`${sum.unchanged} unchanged`} />}
                {sum.added > 0 && <Chip color="success" label={`${sum.added} added`} />}
                {sum.moved > 0 && <Chip color="warning" label={`${sum.moved} moved`} />}
                {sum.new_dealers > 0 && <Chip color="info" label={`${sum.new_dealers} new dealers from the Outlet Master`} />}
                {sum.removed > 0 && <Chip color="warning" label={`${sum.removed} taken off their route`} />}
                {sum.errors > 0 && <Chip color="error" label={`${sum.errors} errors`} />}
              </Box>
              {sum.new_routes.length > 0 && (
                <Typography variant="body2" mb={1}>
                  <b>New routes:</b> {sum.new_routes.join(', ')}
                </Typography>
              )}
              {sum.deactivated_routes.length > 0 && (
                <Typography variant="body2" mb={1} color="warning.main">
                  <b>Not in the file, so made inactive:</b> {sum.deactivated_routes.join(', ')}
                </Typography>
              )}
              {upload.check.removed.length > 0 && (
                <Typography variant="body2" mb={1} color="warning.main">
                  <b>Not in the file, so taken off their route:</b>{' '}
                  {upload.check.removed.map((x) => `${x.dealer_name} (${x.route})`).join(', ')}
                </Typography>
              )}
              <Divider sx={{ my: 1 }} />
              <TableContainer sx={{ maxHeight: 420 }}>
                <Table size="small" stickyHeader>
                  <TableHead>
                    <TableRow>
                      <TableCell>Row</TableCell>
                      <TableCell>Status</TableCell>
                      <TableCell>Route</TableCell>
                      <TableCell>In the file</TableCell>
                      <TableCell>Dealer</TableCell>
                      <TableCell>Note</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {sortedRows.map((r) => (
                      <TableRow key={r.row}>
                        <TableCell>{r.row}</TableCell>
                        <TableCell>
                          <Chip size="small" color={STATUS[r.status]?.color || 'default'} label={STATUS[r.status]?.label || r.status} />
                        </TableCell>
                        <TableCell>{r.route}</TableCell>
                        <TableCell>{r.given || '—'}</TableCell>
                        <TableCell>{r.dealer_name || '—'}</TableCell>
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
            Replace the mapping
          </Button>
        </DialogActions>
      </Dialog>

      <Snackbar
        open={snackbar.open}
        autoHideDuration={6000}
        onClose={() => setSnackbar((s) => ({ ...s, open: false }))}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}
      >
        <Alert onClose={() => setSnackbar((s) => ({ ...s, open: false }))} severity={snackbar.severity}>
          {snackbar.message}
        </Alert>
      </Snackbar>
    </MainCard>
  );
};

export default SupplyRoutes;
