// Order Tracking menu group — order upload, invoicing, and the manage/track table.

import { IconFileUpload, IconTable, IconDashboard, IconClipboardList, IconFileDownload, IconChecklist } from '@tabler/icons';

const icons = { IconFileUpload, IconTable, IconDashboard, IconClipboardList, IconFileDownload, IconChecklist };

// ==============================|| ORDER TRACKING MENU ITEMS ||============================== //

const warehouse = {
    id: 'order-tracking',
    title: 'Order Tracking',
    type: 'group',
    children: [
        {
            id: 'default',
            title: 'Dashboard',
            type: 'item',
            url: '/dashboard/default',
            icon: icons.IconDashboard,
            breadcrumbs: false
        },
        {
            // In place of Submitted Orders (whose page and route stay, for the part-convertor
            // role that lands on it). Admin and the Ebco ops manager (the route and API).
            id: 'order-fulfilment',
            title: 'Order Fulfilment',
            type: 'item',
            url: '/warehouse/order-fulfilment',
            icon: icons.IconChecklist,
            breadcrumbs: false
        },
        {
            id: 'download-dms',
            title: 'Download DMS Input',
            type: 'item',
            url: '/warehouse/download-dms',
            icon: icons.IconFileDownload,
            breadcrumbs: false
        },
        {
            id: 'download-picklist',
            title: 'Download Picklist',
            type: 'item',
            url: '/warehouse/download-picklist',
            icon: icons.IconClipboardList,
            breadcrumbs: false
        },
        {
            // The IRN'd invoice closes picking and makes that invoice's supply sheet.
            id: 'upload-irn-invoices',
            title: 'Upload IRN Invoices',
            type: 'item',
            url: '/warehouse/upload-irn-invoices',
            icon: icons.IconFileUpload,
            breadcrumbs: false
        },
        {
            id: 'upload-orders',
            title: 'Upload Orders',
            type: 'item',
            url: '/warehouse/upload-orders',
            icon: icons.IconFileUpload,
            breadcrumbs: false
        },
        {
            id: 'upload-invoices',
            title: 'Upload Invoice',
            type: 'item',
            url: '/warehouse/upload-invoices',
            icon: icons.IconFileUpload,
            breadcrumbs: false
        },
        {
            id: 'manage-orders',
            title: 'Manage Orders',
            type: 'item',
            url: '/warehouse/manage-orders',
            icon: icons.IconTable,
            breadcrumbs: false
        }
    ]
};

export default warehouse;
