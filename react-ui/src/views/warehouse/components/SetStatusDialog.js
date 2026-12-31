import React, { useEffect, useState } from 'react';
import {
  Button,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  FormControl,
  InputLabel,
  MenuItem,
  Select,
  TextField,
  Typography
} from '@material-ui/core';
import { STATUS_LABELS } from '../constants/statuses';

// {from status: the statuses an admin may move it to} — the server's admin_status.ALLOWED_MOVES.
export const ALLOWED_MOVES = {
  picking: ['open', 'cancelled'],
  open: ['cancelled'],
  'dispatch-ready': ['cancelled']
};

// The note under the choice, per target.
const EFFECT = {
  open: 'The printed picklist is voided, so the order can be printed again on Picklist Print.',
  cancelled: 'The order is closed for good: a printed picklist is voided and its IRN\'d invoice will be refused.'
};
// Dispatch Ready → Cancelled says more: the invoice is already stored.
const EFFECT_FROM = {
  'dispatch-ready': {
    cancelled: 'The order is closed for good: it leaves the Supply Sheet and its stored IRN\'d invoice is marked cancelled.'
  }
};

/**
 * Admin only: move an Open, Picking or Dispatch Ready order to one of ALLOWED_MOVES, with an
 * optional reason.
 *
 * Props:
 *   order     — the order (null = closed)
 *   onClose   — () => void
 *   onConfirm — (order, statusSlug, reason) => Promise
 */
const SetStatusDialog = ({ order, onClose, onConfirm }) => {
  const [status, setStatus] = useState('');
  const [reason, setReason] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setStatus('');
    setReason('');
  }, [order]);

  if (!order) return null;
  const current = order.status;

  const save = async () => {
    setSaving(true);
    try {
      await onConfirm(order, status, reason.trim());
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open onClose={saving ? undefined : onClose} maxWidth="xs" fullWidth onClick={(e) => e.stopPropagation()}>
      <DialogTitle>Set status — order {order.original_order_id || order.order_request_id}</DialogTitle>
      <DialogContent>
        <Typography variant="body2" gutterBottom>
          {order.dealer_name} · now <b>{STATUS_LABELS[current] || current}</b>
        </Typography>
        <FormControl fullWidth size="small" sx={{ mt: 2 }}>
          <InputLabel id="set-status-label">Move to</InputLabel>
          <Select labelId="set-status-label" label="Move to" value={status} onChange={(e) => setStatus(e.target.value)}>
            {(ALLOWED_MOVES[current] || []).map((s) => (
              <MenuItem key={s} value={s}>{STATUS_LABELS[s]}</MenuItem>
            ))}
          </Select>
        </FormControl>
        <TextField
          fullWidth
          size="small"
          sx={{ mt: 2 }}
          label="Reason (optional)"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          inputProps={{ maxLength: 500 }}
        />
        <Typography variant="caption" color="textSecondary" component="p" sx={{ mt: 2 }}>
          {status ? EFFECT_FROM[current]?.[status] || EFFECT[status] : 'Only the status changes. No invoice or supply sheet is made or undone.'}
        </Typography>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} disabled={saving}>Cancel</Button>
        <Button variant="contained" onClick={save} disabled={!status || saving}>
          {saving ? 'Saving…' : 'Move'}
        </Button>
      </DialogActions>
    </Dialog>
  );
};

export default SetStatusDialog;
