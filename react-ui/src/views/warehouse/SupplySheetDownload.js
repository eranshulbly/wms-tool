// Supply Sheet — one sheet for the chosen invoices of one route's dealers (SupplySheetByRoute.js).
// Dealers on no route are on the Unmapped route there.
// Supply Sheet Return (SupplySheetReturn.js, its own page) puts invoices not delivered back on this
// list; their cases are filled in with the cases that came back.

import React, { useCallback, useState } from 'react';
import { Alert, Snackbar } from '@material-ui/core';

import MainCard from '../../ui-component/cards/MainCard';
import SupplySheetByRoute from './SupplySheetByRoute';

const SupplySheetDownload = () => {
  const [snackbar, setSnackbar] = useState({ open: false, message: '', severity: 'success' });
  const notify = useCallback((message, severity = 'success') => setSnackbar({ open: true, message, severity }), []);

  return (
    <MainCard title="Supply Sheet">
      <SupplySheetByRoute notify={notify} />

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

export default SupplySheetDownload;
