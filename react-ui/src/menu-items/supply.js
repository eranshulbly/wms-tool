// Supply Sheet menu group (shown only while inside the Supply Sheet section).

import { IconClipboardList, IconRoute } from '@tabler/icons';

const icons = { IconClipboardList, IconRoute };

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
