// Bizom's Cancelled Invoices report upload: its invoices in Picking or Dispatch Ready are
// cancelled (api/modules/logistics/supply_sheet/cancelled_report.py). Shown on Upload IRN
// Invoices and on Analytics → Upload Reports (Order Tracking). The button, then a table of
// the invoices this upload cancelled; an error shows here too.

import React, { useRef, useState } from 'react';
import PropTypes from 'prop-types';
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow
} from '@material-ui/core';
import { IconFileUpload } from '@tabler/icons';

import { uploadCancelledInvoices } from '../../../services/supplySheetService';
import BlacklistMark from '../../../ui-component/BlacklistMark';

export const CancelledInvoicesButton = ({ busy, onClick, variant, color }) => (
  <Button
    variant={variant}
    color={color}
    disabled={busy}
    startIcon={busy ? <CircularProgress size={16} color="inherit" /> : <IconFileUpload size={18} />}
    onClick={onClick}
  >
    {busy ? 'Uploading…' : 'Upload Cancelled Invoices report'}
  </Button>
);

CancelledInvoicesButton.propTypes = {
  busy: PropTypes.bool,
  onClick: PropTypes.func,
  variant: PropTypes.string,
  color: PropTypes.string
};

// `useCancelledInvoicesUpload(onUploaded)`: the hidden file input, the button's state and
// the result — so a page can place the button and the result where it wants.
export const useCancelledInvoicesUpload = (onUploaded) => {
  const inputRef = useRef(null);
  const [busy, setBusy] = useState(false);
  const [report, setReport] = useState(null); // { file, results }
  const [error, setError] = useState('');

  const onPick = async (e) => {
    const file = (e.target.files || [])[0];
    e.target.value = '';
    if (!file) return;
    setError('');
    if (!/\.(csv|xlsx|xls)$/i.test(file.name)) {
      setError(`${file.name} is not a CSV or Excel file.`);
      return;
    }
    setBusy(true);
    try {
      const data = await uploadCancelledInvoices(file);
      if (!data.success) {
        setError(data.msg || 'Upload failed.');
        return;
      }
      // Only the invoices this upload cancelled (they were in Picking or Dispatch Ready).
      setReport({ file: data.file, results: (data.results || []).filter((r) => r.outcome === 'cancelled') });
      if (onUploaded) onUploaded();
    } catch (err) {
      setError(err?.response?.data?.msg || 'Upload failed.');
    } finally {
      setBusy(false);
    }
  };

  const input = <input ref={inputRef} type="file" accept=".csv,.xlsx,.xls" hidden onChange={onPick} />;
  const open = () => inputRef.current && inputRef.current.click();
  return { input, open, busy, report, error };
};

export const CancelledInvoicesResult = ({ report, error }) => (
  <>
    {error && (
      <Box mt={2}>
        <Alert severity="error">{error}</Alert>
      </Box>
    )}
    {report && (
      <Box mt={2}>
        {report.results.length === 0 ? (
          <Alert severity="info">No invoice in {report.file} was in Picking or Dispatch Ready — nothing was cancelled.</Alert>
        ) : (
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Party</TableCell>
                  <TableCell>Invoice No</TableCell>
                  <TableCell>Order No</TableCell>
                  <TableCell>Was</TableCell>
                  <TableCell>Status</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {report.results.map((r) => (
                  <TableRow key={r.invoice_number} hover>
                    <TableCell>
                      {r.dealer || '—'}
                      <BlacklistMark name={r.dealer} />
                    </TableCell>
                    <TableCell sx={{ fontWeight: 600 }}>{r.invoice_number}</TableCell>
                    <TableCell>{r.order_number || '—'}</TableCell>
                    <TableCell>{r.from_status || '—'}</TableCell>
                    <TableCell>
                      <Chip size="small" label="Cancelled" color="secondary" />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        )}
      </Box>
    )}
  </>
);

CancelledInvoicesResult.propTypes = {
  report: PropTypes.shape({ file: PropTypes.string, results: PropTypes.array }),
  error: PropTypes.string
};
