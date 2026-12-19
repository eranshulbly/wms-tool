// Analytics menu group — dashboards and reports (built out over time).

import { IconUsers, IconReportAnalytics, IconCalendarStats, IconGift } from '@tabler/icons';

const icons = { IconUsers, IconReportAnalytics, IconCalendarStats, IconGift };

// ==============================|| ANALYTICS MENU ITEMS ||============================== //

const analytics = {
    id: 'analytics',
    title: 'Analytics',
    type: 'group',
    children: [
        {
            // In Target Tracker's place. Admin only (the route and /api/dealer-sales):
            // each executive's dealers' orders and net fulfilment by month.
            id: 'analytics-sales-executive-monthly',
            title: 'Sales Executive Monthly',
            type: 'item',
            url: '/analytics/sales-executive-monthly',
            icon: icons.IconUsers,
            breadcrumbs: false
        },
        {
            id: 'analytics-inventory-report',
            title: 'Inventory Report',
            type: 'item',
            url: '/analytics/inventory-report',
            icon: icons.IconReportAnalytics,
            breadcrumbs: false
        },
        {
            // Admin only (the route and /api/dealer-sales): dealers' sales.
            id: 'analytics-dealer-monthly-sales',
            title: 'Dealer Monthly Sales',
            type: 'item',
            url: '/analytics/dealer-monthly-sales',
            icon: icons.IconCalendarStats,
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
