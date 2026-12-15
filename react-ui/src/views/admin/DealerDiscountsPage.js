// Dealer Discounts as its own page in the Admin section of the left panel
// (menu-items/admin.js). The content is views/admin/tabs/DealerDiscounts.js.
import React from 'react';
import { Box, Grid, Paper, Typography } from '@material-ui/core';

import DealerDiscounts from './tabs/DealerDiscounts';

const DealerDiscountsPage = () => (
    <Grid container spacing={2}>
        <Grid item xs={12}>
            <Typography variant="h3" style={{ marginBottom: 16, fontWeight: 600 }}>
                Dealer Discounts
            </Typography>
        </Grid>
        <Grid item xs={12}>
            <Paper elevation={0} variant="outlined">
                <Box p={3}>
                    <DealerDiscounts />
                </Box>
            </Paper>
        </Grid>
    </Grid>
);

export default DealerDiscountsPage;
