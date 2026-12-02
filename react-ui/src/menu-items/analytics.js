// Analytics menu group — dashboards and reports (built out over time).

import { IconTargetArrow, IconReportAnalytics, IconCalendarStats, IconGift } from '@tabler/icons';

const icons = { IconTargetArrow, IconReportAnalytics, IconCalendarStats, IconGift };

// ==============================|| ANALYTICS MENU ITEMS ||============================== //

const analytics = {
    id: 'analytics',
    title: 'Analytics',
    type: 'group',
    children: [
        {
            id: 'analytics-target-tracker',
            title: 'Target Tracker',
            type: 'item',
            url: '/analytics/target-tracker',
            icon: icons.IconTargetArrow,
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
