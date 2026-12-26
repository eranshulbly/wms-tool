// Primary Order menu group (was PO Builder) — supplier POs, the master data behind them,
// and PO Check (Ebco's tax invoices against them). The SKU master and
// scheme uploads are in the Admin group (menu-items/admin.js).

import { IconShoppingCart, IconArrowsRightLeft, IconSettings, IconFileInvoice } from '@tabler/icons';

// ==============================|| PO BUILDER MENU ITEMS ||============================== //

const poBuilder = {
    id: 'po-builder',
    title: 'Primary Order',
    type: 'group',
    children: [
        {
            id: 'po-builder-build',
            title: 'Build PO',
            type: 'item',
            url: '/po-builder/build',
            icon: IconShoppingCart,
            breadcrumbs: false
        },
        {
            id: 'po-builder-sku-mapping',
            title: 'SKU → Scheme Mapping',
            type: 'item',
            url: '/po-builder/sku-mapping',
            icon: IconArrowsRightLeft,
            breadcrumbs: false
        },
        {
            // Ebco's SAP tax invoices, line by line (views/po-check/PoCheck.js). Admin only.
            id: 'po-builder-po-check',
            title: 'PO Check',
            type: 'item',
            url: '/po-builder/po-check',
            icon: IconFileInvoice,
            breadcrumbs: false
        },
        {
            id: 'po-builder-settings',
            title: 'Settings',
            type: 'item',
            url: '/po-builder/settings',
            icon: IconSettings,
            breadcrumbs: false
        }
    ]
};

export default poBuilder;
