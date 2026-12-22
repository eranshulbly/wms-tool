// Analytics menu group — dashboards and reports (built out over time).

import { IconUsers, IconGift, IconChartLine } from '@tabler/icons';

const icons = { IconUsers, IconGift, IconChartLine };

// ==============================|| ANALYTICS MENU ITEMS ||============================== //

const analytics = {
    id: 'analytics',
    title: 'Analytics',
    type: 'group',
    children: [
        {
            // Admin only (the route and /api/dealer-sales): ordered, fulfilled, returns and
            // margin month by month, per dealer and per DSR.
            id: 'analytics-master-dashboard',
            title: 'Master Dashboard',
            type: 'item',
            url: '/analytics/master-dashboard',
            icon: icons.IconChartLine,
            breadcrumbs: false
        },
        {
            // In Target Tracker's place. Admin only (the route and /api/dealer-sales):
            // each executive's dealers' orders and net fulfilment by month.
            id: 'analytics-sales-executive-monthly',
            title: 'DSR Sale Summary',
            type: 'item',
            url: '/analytics/sales-executive-monthly',
            icon: icons.IconUsers,
            breadcrumbs: false
        },
        {
            // Dealer Slab Tracker (in Scheme Tracker's place). Admin only (the route and
            // /api/dealer-sales/slab).
            id: 'analytics-scheme-tracker',
            title: 'Dealer Slab Tracker',
            type: 'item',
            url: '/analytics/scheme-tracker',
            icon: icons.IconGift,
            breadcrumbs: false
        }
    ]
};

export default analytics;
