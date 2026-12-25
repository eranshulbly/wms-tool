// Minimum Selling Qty as its own page in the Admin section of the left panel
// (menu-items/admin.js). The content is views/admin/tabs/MinQtyTab.js.
import React, { useCallback, useState } from 'react';
import { Alert, Box, Grid, Paper, Snackbar, Typography } from '@material-ui/core';

import MinQtyTab from './tabs/MinQtyTab';

const noop = () => {};

const MinQtyPage = () => {
    const [snackbar, setSnackbar] = useState({ open: false, message: '', severity: 'success' });
    const notify = useCallback((message, severity = 'success') => setSnackbar({ open: true, message, severity }), []);
    const close = () => setSnackbar((s) => ({ ...s, open: false }));
    return (
        <Grid container spacing={2}>
            <Grid item xs={12}>
                <Typography variant="h3" style={{ marginBottom: 16, fontWeight: 600 }}>
                    Minimum Selling Qty
                </Typography>
            </Grid>
            <Grid item xs={12}>
                <Paper elevation={0} variant="outlined">
                    <Box p={3}>
                        <MinQtyTab notify={notify} onCount={noop} />
                    </Box>
                </Paper>
            </Grid>
            <Snackbar open={snackbar.open} autoHideDuration={4000} onClose={close} anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}>
                <Alert onClose={close} severity={snackbar.severity}>
                    {snackbar.message}
                </Alert>
            </Snackbar>
        </Grid>
    );
};

export default MinQtyPage;
