// Supply Sheet menu group (shown only while inside the Supply Sheet section).

import { IconArrowBackUp, IconClipboardList, IconHistory, IconRoute } from '@tabler/icons';

const icons = { IconArrowBackUp, IconClipboardList, IconHistory, IconRoute };

// ==============================|| SUPPLY SHEET MENU ITEMS ||============================== //

const supply = {
    id: 'supply',
    title: 'Supply Sheet',
    type: 'group',
    children: [
        {
            id: 'supply-sheet',
            title: 'Supply Sheet',
            type: 'item',
            url: '/warehouse/supply-sheet',
            icon: icons.IconClipboardList,
            breadcrumbs: false
        },
        {
            id: 'supply-sheet-return',
            title: 'Supply Sheet Return',
            type: 'item',
            url: '/warehouse/supply-sheet-return',
            icon: icons.IconArrowBackUp,
            breadcrumbs: false
        },
        {
            id: 'supply-sheet-history',
            title: 'Supply Sheet History',
            type: 'item',
            url: '/warehouse/supply-sheet/history',
            icon: icons.IconHistory,
            breadcrumbs: false
        },
        {
            id: 'supply-routes',
            title: 'Routes',
            type: 'item',
            url: '/warehouse/supply-sheet/routes',
            icon: icons.IconRoute,
            breadcrumbs: false
        }
    ]
};

export default supply;
