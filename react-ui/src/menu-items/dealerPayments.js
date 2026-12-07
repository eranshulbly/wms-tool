// Dealer Payment Tracker menu group (views/dealer-payments/).

import { IconAlertTriangle, IconCurrencyRupee, IconPlus, IconReceipt2, IconRoute, IconUsers } from '@tabler/icons';

// ==============================|| DEALER PAYMENTS MENU ITEMS ||============================== //

const dealerPayments = {
    id: 'dealer-payments',
    title: 'Dealer Payments',
    type: 'group',
    children: [
        {
            id: 'dealer-payments-outstanding',
            title: 'Outstanding',
            type: 'item',
            url: '/dealer-payments/outstanding',
            icon: IconRoute,
            breadcrumbs: false
        },
        {
            id: 'dealer-payments-screen',
            title: 'Dealer screen',
            type: 'item',
            url: '/dealer-payments',
            icon: IconCurrencyRupee,
            breadcrumbs: false
        },
        {
            id: 'dealer-payments-warning',
            title: 'Warning Dealers',
            type: 'item',
            url: '/dealer-payments/warning-dealers',
            icon: IconAlertTriangle,
            breadcrumbs: false
        },
        {
            id: 'dealer-payments-log',
            title: 'Log payment',
            type: 'item',
            url: '/dealer-payments/log',
            icon: IconPlus,
            breadcrumbs: false
        },
        {
            id: 'dealer-payments-history',
            title: 'Payment log',
            type: 'item',
            url: '/dealer-payments/payments',
            icon: IconReceipt2,
            breadcrumbs: false
        },
        {
            id: 'dealer-payments-executive-beats',
            title: 'Executive Beats',
            type: 'item',
            url: '/dealer-payments/executive-beats',
            icon: IconUsers,
            breadcrumbs: false
        }
    ]
};

export default dealerPayments;
