import React from 'react';
import { useSelector } from 'react-redux';
import { useHistory } from 'react-router-dom';

import {
    Grid,
    Card,
    CardActionArea,
    Box,
    Typography,
    useTheme
} from '@material-ui/core';
import {
    IconTruckDelivery,
    IconClipboardList,
    IconChartBar,
    IconSettings,
    IconArrowRight,
    IconShoppingCart,
    IconClock,
    IconCurrencyRupee,
    IconMapPin,
    IconUpload
} from '@tabler/icons';

import { scopeForRole } from '../../utils/roleScope';

// -----------------------|| SYSTEM LAUNCHER (tile home) ||-----------------------//

const Launcher = () => {
    const theme = useTheme();
    const history = useHistory();
    const { user } = useSelector((state) => state.account);

    const isAdmin = user?.role === 'admin';
    const perms = user?.permissions || {};

    // A single-screen role gets exactly one tile, built from the same table the sidebar
    // and route guard use, so the three can never disagree about where it may go.
    const scope = scopeForRole(user?.role);
    const scopedTile = scope && {
        key: 'scoped',
        title: scope.title,
        description: scope.description,
        icon: IconClipboardList,
        color: theme.palette.success.dark,
        tint: theme.palette.success.light,
        path: scope.home,
        show: true
    };

    // Tiles are gated by the same permission flags the route guards use, so a
    // user only sees the systems they can actually open.
    const allTiles = [
        {
            key: 'orders',
            title: 'Order Tracking',
            description: 'Upload orders, then move them through picking, packing, invoicing and dispatch.',
            icon: IconTruckDelivery,
            color: theme.palette.success.dark,
            tint: theme.palette.success.light,
            path: '/dashboard/default',
            show: true
        },
        {
            key: 'supply',
            title: 'Supply Sheet',
            description: 'Print supply sheets by route; record returns; set up routes.',
            icon: IconClipboardList,
            color: theme.palette.primary.dark,
            tint: theme.palette.primary.light,
            path: '/warehouse/supply-sheet',
            show: isAdmin || perms.supply_sheet === true
        },
        {
            key: 'analytics',
            title: 'Analytics',
            description: "DSR Sale Summary — each executive's dealers' orders and net fulfilment by month.",
            icon: IconChartBar,
            color: theme.palette.error.dark,
            tint: theme.palette.error.light,
            path: '/analytics/master-dashboard',
            // Every analytics page is admin only (the stock list is under TAT Check).
            show: isAdmin
        },
        {
            key: 'admin',
            title: 'Admin',
            description: 'Manage users, roles, dealers, products and uploaded batches.',
            icon: IconSettings,
            color: theme.palette.warning.dark,
            tint: theme.palette.warning.light,
            path: '/admin-controls',
            show: isAdmin
        },
        {
            key: 'po-builder',
            title: 'Primary Order',
            description: "Draft supplier POs with every scheme slab live, and check Ebco's tax invoices (PO Check).",
            icon: IconShoppingCart,
            color: theme.palette.primary.dark,
            tint: theme.palette.primary.light,
            path: '/po-builder/build',
            // Same access as the backend (procurement/po_builder/router.py): admin only.
            show: isAdmin
        },
        {
            key: 'tat-check',
            title: 'TAT Check',
            description: 'Paste a SKU to see qty in stock, in transit and on PO, and the TAT for each.',
            icon: IconClock,
            color: theme.palette.secondary.dark,
            tint: theme.palette.secondary.light,
            path: '/tat-check',
            // Same access as the backend (sales/tat_check/router.py): any logged-in user can
            // check; the uploads on the page are admin (and Ebco ops manager) only.
            show: true
        },
        {
            key: 'dealer-payments',
            title: 'Dealer Payments',
            description: 'Log payments as they arrive; see who to chase, who to wait for (PDC) and who is clear.',
            icon: IconCurrencyRupee,
            color: theme.palette.success.dark,
            tint: theme.palette.success.light,
            // Opens on Outstanding, the first page in the Dealer Payments menu.
            path: '/dealer-payments/outstanding',
            // Same access as the backend (sales/dealer_payments/router.py): admin only —
            // and the Ebco ops manager, whose tiles come from utils/roleScope.js.
            show: isAdmin
        },
        {
            key: 'sku-location',
            title: 'SKU Location',
            description: "Find a product's location, its latest PO invoice date and its stock.",
            icon: IconMapPin,
            color: theme.palette.primary.dark,
            tint: theme.palette.primary.light,
            path: '/sku-location',
            // Admin, and the Ebco ops manager, whose tiles come from utils/roleScope.js. The
            // API (GET /api/orders/sku-locations) allows the same: shared/auth.py.
            show: isAdmin
        },
        {
            // The Ebco ops manager's way in to Analytics → Upload Reports (its tiles come from
            // utils/roleScope.js). Admins reach it under Analytics, so it is not shown to them.
            key: 'upload-reports',
            title: 'Upload Reports',
            description: 'Upload the DMS reports the analytics read: orders, returns, invoices, GRN, outlets and SKU master.',
            icon: IconUpload,
            color: theme.palette.warning.dark,
            tint: theme.palette.warning.light,
            path: '/analytics/upload-reports',
            show: false
        }
    ];

    // A scoped role that lists `tiles` sees exactly those, whatever their `show` says (the
    // server allows that role the same pages: shared/auth.py). Any other scoped role sees
    // only its own screen; everyone else sees their permitted systems.
    let tiles;
    if (scope?.tiles) tiles = allTiles.filter((t) => scope.tiles.includes(t.key));
    else if (scopedTile) tiles = [scopedTile];
    else tiles = allTiles.filter((t) => t.show);

    return (
        <Box>
            <Typography variant="h2" sx={{ fontWeight: 700, mb: 0.5 }}>
                Welcome back, {user?.username || 'there'}
            </Typography>
            <Typography variant="body1" color="textSecondary" sx={{ mb: 3 }}>
                Signed in as {user?.role || 'user'}. Choose a system to get started.
            </Typography>

            <Grid container spacing={3}>
                {tiles.map((tile) => {
                    const Icon = tile.icon;
                    return (
                        <Grid item xs={12} sm={6} md={4} key={tile.key}>
                            <Card
                                elevation={0}
                                sx={{
                                    height: '100%',
                                    border: `1px solid ${theme.palette.divider}`,
                                    borderTop: `3px solid ${tile.color}`,
                                    borderRadius: 2,
                                    transition: 'box-shadow .2s ease, transform .2s ease',
                                    '&:hover': {
                                        boxShadow: theme.shadows[6],
                                        transform: 'translateY(-2px)'
                                    }
                                }}
                            >
                                <CardActionArea
                                    onClick={() => history.push(tile.path)}
                                    sx={{ height: '100%', p: 3, alignItems: 'flex-start' }}
                                >
                                    <Box
                                        sx={{
                                            width: 48,
                                            height: 48,
                                            borderRadius: 2,
                                            display: 'flex',
                                            alignItems: 'center',
                                            justifyContent: 'center',
                                            backgroundColor: tile.tint,
                                            color: tile.color,
                                            mb: 2
                                        }}
                                    >
                                        <Icon stroke={1.7} size={26} />
                                    </Box>
                                    <Typography variant="h4" sx={{ fontWeight: 600, mb: 1 }}>
                                        {tile.title}
                                    </Typography>
                                    <Typography variant="body2" color="textSecondary" sx={{ mb: 2 }}>
                                        {tile.description}
                                    </Typography>
                                    <Box sx={{ display: 'flex', alignItems: 'center', color: tile.color, fontWeight: 600 }}>
                                        <Typography variant="body2" sx={{ fontWeight: 600, mr: 0.5 }}>
                                            Open
                                        </Typography>
                                        <IconArrowRight size={16} stroke={2} />
                                    </Box>
                                </CardActionArea>
                            </Card>
                        </Grid>
                    );
                })}
            </Grid>
        </Box>
    );
};

export default Launcher;
