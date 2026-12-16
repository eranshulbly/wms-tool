import React, { useState, useEffect, useCallback } from 'react';
import {
  Box,
  Button,
  Typography,
  CircularProgress,
  Paper,
  Chip,
  Alert,
  TextField,
  MenuItem,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Snackbar,
  Grid
} from '@material-ui/core';
import { IconRefresh } from '@tabler/icons';
import api from '../../../services/api';

// WhatsApp part-convertor bot: this deployment's group, recent files, and bot health.
// No sender allowlist — any member of the group may send files.
// Backend: api/modules/fulfillment/convertor_bot. Plan: docs/WHATSAPP_PART_CONVERTOR_BOT.md

const fmt = (v) => (v ? new Date(v).toLocaleString() : '—');

const STATUS_CHIP = {
  connected: { label: 'Connected', color: 'success' },
  connecting: { label: 'Connecting…', color: 'warning' },
  logged_out: { label: 'Logged out — re-pair needed', color: 'error' },
  not_paired: { label: 'Not paired yet', color: 'error' },
  never_connected: { label: 'Bridge never connected', color: 'default' }
};

const WhatsAppBot = () => {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [snack, setSnack] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await api.get('admin/wa-bot').then((r) => r.data));
    } catch (e) {
      setError(e?.response?.data?.msg || 'Could not load the WhatsApp bot settings.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const run = async (fn, okMsg) => {
    setBusy(true);
    try {
      await fn();
      if (okMsg) setSnack({ severity: 'success', msg: okMsg });
      await load();
    } catch (e) {
      setSnack({ severity: 'error', msg: e?.response?.data?.msg || 'Something went wrong.' });
    } finally {
      setBusy(false);
    }
  };

  const setGroup = (jid) =>
    run(() => api.put('admin/wa-bot/group', { group_jid: jid || null }), 'Group saved.');

  const retryPost = (id) => run(() => api.post(`admin/wa-bot/posts/${id}/retry`), 'Will retry shortly.');

  if (loading && !data) {
    return (
      <Box sx={{ display: 'flex', justifyContent: 'center', p: 5 }}>
        <CircularProgress />
      </Box>
    );
  }
  if (error) {
    return (
      <Box sx={{ p: 3 }}>
        <Alert severity="error">{error}</Alert>
      </Box>
    );
  }

  const h = data.health || {};
  const chip = STATUS_CHIP[h.status] || { label: h.status, color: 'default' };
  const groupInList = (data.groups || []).some((g) => g.jid === data.group_jid);

  return (
    <Box sx={{ p: 2 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 2 }}>
        <Typography variant="h4">WhatsApp Part-Convertor Bot</Typography>
        <Button size="small" startIcon={<IconRefresh size={16} />} onClick={load} disabled={busy}>
          Refresh
        </Button>
      </Box>

      {/* Status */}
      <Paper variant="outlined" sx={{ p: 2, mb: 2 }}>
        <Grid container spacing={2} alignItems="center">
          <Grid item>
            <Chip label={h.enabled ? 'Enabled' : 'Disabled (WA_BOT_ENABLED)'} color={h.enabled ? 'primary' : 'default'} />
          </Grid>
          <Grid item>
            <Chip label={chip.label} color={chip.color} />
          </Grid>
          <Grid item>
            <Typography variant="body2">
              Last heartbeat: {fmt(h.heartbeat_at)} {h.stale && h.heartbeat_at ? '(stale)' : ''}
            </Typography>
          </Grid>
          <Grid item>
            <Typography variant="body2">
              Posting orders submitted from: {data.start_at || 'not set (WA_BOT_START_AT) — nothing is posted'}
            </Typography>
          </Grid>
        </Grid>
      </Paper>

      {/* Group */}
      <Paper variant="outlined" sx={{ p: 2, mb: 2 }}>
        <Typography variant="h5" gutterBottom>
          Group
        </Typography>
        <Typography variant="body2" color="textSecondary" gutterBottom>
          Photo orders are posted to this group, and part-convertor files are only accepted from it. The list shows the
          groups the bot number is a member of — add the bot to the group on WhatsApp first.
        </Typography>
        <TextField
          select
          size="small"
          sx={{ minWidth: 360, mt: 1 }}
          label="WhatsApp group"
          value={groupInList || !data.group_jid ? data.group_jid || '' : data.group_jid}
          onChange={(e) => setGroup(e.target.value)}
          disabled={busy}
        >
          <MenuItem value="">
            <em>None — bot does nothing</em>
          </MenuItem>
          {(data.groups || []).map((g) => (
            <MenuItem key={g.jid} value={g.jid}>
              {g.name || g.jid}
            </MenuItem>
          ))}
          {data.group_jid && !groupInList && (
            <MenuItem value={data.group_jid}>{data.group_name || data.group_jid} (bot not in this group!)</MenuItem>
          )}
        </TextField>
        {data.group_jid && !groupInList && (data.groups || []).length > 0 && (
          <Alert severity="error" sx={{ mt: 1 }}>
            The bot is no longer a member of the configured group. Add it back, or pick another group.
          </Alert>
        )}
      </Paper>

      <Typography variant="body2" color="textSecondary" sx={{ mb: 2 }}>
        Every member of the group can send part-convertor files. Who sent what is under Order Tracking → Converted Order
        Tracking.
      </Typography>

      {/* Failed posts */}
      {(data.failed_posts || []).length > 0 && (
        <Paper variant="outlined" sx={{ p: 2 }}>
          <Typography variant="h5" gutterBottom>
            Posts that failed
          </Typography>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Order</TableCell>
                <TableCell>Attempts</TableCell>
                <TableCell>Error</TableCell>
                <TableCell>When</TableCell>
                <TableCell />
              </TableRow>
            </TableHead>
            <TableBody>
              {data.failed_posts.map((p) => (
                <TableRow key={p.wa_post_id}>
                  <TableCell>{p.order_number}</TableCell>
                  <TableCell>{p.attempts}</TableCell>
                  <TableCell sx={{ maxWidth: 360 }}>{p.error}</TableCell>
                  <TableCell>{fmt(p.updated_at)}</TableCell>
                  <TableCell align="right">
                    <Button size="small" disabled={busy} onClick={() => retryPost(p.wa_post_id)}>
                      Retry
                    </Button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Paper>
      )}

      <Snackbar open={!!snack} autoHideDuration={4000} onClose={() => setSnack(null)}>
        {snack ? (
          <Alert severity={snack.severity} onClose={() => setSnack(null)}>
            {snack.msg}
          </Alert>
        ) : (
          <span />
        )}
      </Snackbar>
    </Box>
  );
};

export default WhatsAppBot;
