import React, { useState } from 'react';
import {
    Grid,
    Typography,
    Tabs,
    Tab,
    Box,
    Paper,
} from '@material-ui/core';
import { makeStyles } from '@material-ui/styles';
import { IconTrash, IconMapPin, IconCurrentLocation, IconUsers, IconX, IconDiscount2 } from '@tabler/icons';

import DeleteUploads from './tabs/DeleteUploads';
import DeleteOrders from './tabs/DeleteOrders';
import CancelPicklist from './tabs/CancelPicklist';
import DealerTownUpload from './tabs/DealerTownUpload';
import DealerAdmin from './tabs/DealerAdmin';
import UserManagement from './tabs/UserManagement';
import DealerDiscounts from './tabs/DealerDiscounts';

// ---------------------------------------------------------------------------
// Tab registry — add future admin tabs here only.
// ---------------------------------------------------------------------------
const TABS = [
    {
        id:        'users',
        label:     'Users & Logins',
        icon:      <IconUsers size={16} />,
        component: UserManagement,
    },
    {
        id:        'delete-uploads',
        label:     'Delete Uploads',
        icon:      <IconTrash size={16} />,
        component: DeleteUploads,
    },
    {
        // Sits next to Delete Uploads on purpose: same job, different grain — that one
        // reverts a whole upload, this one removes individual orders from within one.
        id:        'delete-orders',
        label:     'Delete Orders',
        icon:      <IconTrash size={16} />,
        component: DeleteOrders,
    },
    {
        // Admin-only by virtue of living here: this whole page is gated to admins, and the
        // endpoints behind it refuse anyone else independently.
        id:        'cancel-picklist',
        label:     'Cancel Picklist',
        icon:      <IconX size={16} />,
        component: CancelPicklist,
    },
    {
        id:        'dealer-town',
        label:     'Dealer Town Master',
        icon:      <IconMapPin size={16} />,
        component: DealerTownUpload,
    },
    {
        id:        'dealers',
        label:     'Dealers',
        icon:      <IconCurrentLocation size={16} />,
        component: DealerAdmin,
    },
    {
        // Discount %, Cash Discount % per dealer (from the Outlet Master) and SD % per
        // product (the scheme file). Ebco only; nothing checks an order against them yet.
        id:        'dealer-discounts',
        label:     'Dealer Discounts',
        icon:      <IconDiscount2 size={16} />,
        component: DealerDiscounts,
    },
];

// ---------------------------------------------------------------------------
// Styles
// ---------------------------------------------------------------------------
const useStyles = makeStyles((theme) => ({
    pageTitle: {
        marginBottom: theme.spacing(2),
        fontWeight:   600,
    },
    tabsWrapper: {
        borderBottom: `1px solid ${theme.palette.divider}`,
        padding:      theme.spacing(0, 3),
    },
    tab: {
        textTransform: 'none',
        minWidth:      120,
        fontWeight:    500,
    },
    tabPanel: {
        padding: theme.spacing(3),
    },
}));

// ---------------------------------------------------------------------------
// TabPanel
// ---------------------------------------------------------------------------
function TabPanel({ children, activeIndex, index }) {
    return activeIndex === index ? (
        <Box role="tabpanel" id={`admin-tabpanel-${index}`} aria-labelledby={`admin-tab-${index}`}>
            {children}
        </Box>
    ) : null;
}

// ---------------------------------------------------------------------------
// AdminControls
// ---------------------------------------------------------------------------
const AdminControls = () => {
    const classes = useStyles();
    const [activeTab, setActiveTab] = useState(0);

    return (
        <Grid container spacing={2}>
            <Grid item xs={12}>
                <Typography variant="h3" className={classes.pageTitle}>
                    Admin Controls
                </Typography>
            </Grid>

            <Grid item xs={12}>
                <Paper elevation={0} variant="outlined">
                    <Box className={classes.tabsWrapper}>
                        <Tabs
                            value={activeTab}
                            onChange={(_, newVal) => setActiveTab(newVal)}
                            indicatorColor="primary"
                            textColor="primary"
                        >
                            {TABS.map((tab, idx) => (
                                <Tab
                                    key={tab.id}
                                    className={classes.tab}
                                    label={
                                        <Box display="flex" alignItems="center" style={{ gap: 6 }}>
                                            {tab.icon}
                                            {tab.label}
                                        </Box>
                                    }
                                    id={`admin-tab-${idx}`}
                                    aria-controls={`admin-tabpanel-${idx}`}
                                />
                            ))}
                        </Tabs>
                    </Box>

                    <Box className={classes.tabPanel}>
                        {TABS.map((tab, idx) => (
                            <TabPanel key={tab.id} activeIndex={activeTab} index={idx}>
                                <tab.component />
                            </TabPanel>
                        ))}
                    </Box>
                </Paper>
            </Grid>
        </Grid>
    );
};

export default AdminControls;
