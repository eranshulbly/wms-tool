// Scoped roles: accounts that may see a fixed set of pages and nothing else.
//
// One table drives all three places the restriction shows up — the launcher tiles, the
// sidebar items, and the route guard. They used to be three separate `role ===` tests,
// which is how a role ends up hidden in two of them and reachable in the third.
//
// `menuIds` and `paths` are LISTS because a scope is not always a single screen. The
// part-convertor and DMS operator each get one; the ops manager runs the whole order desk
// and needs five. A single-screen role is just a list of one, so there is one shape here
// rather than two code paths that can drift apart.
//
// This is presentation only. The same scopes are enforced server-side in
// api/shared/auth.py, because hiding a menu does not stop anyone calling the API with
// their own token; these entries and that allowlist have to be kept in step.
export const SCOPED_ROLES = {
    part_convertor: {
        // Reads paper-order photos and uploads the sheet that turns them into order lines.
        home: '/warehouse/submitted-orders',
        menuIds: ['submitted-orders'],
        paths: ['/warehouse/submitted-orders'],
        title: 'Submitted Orders',
        description: 'Review submitted (photo / app) orders and build part-convertor sheets.'
    },
    dms_operator: {
        // Uploads stock, downloads DMS files, raises manual orders, rejects bad ones.
        home: '/warehouse/download-dms',
        menuIds: ['download-dms'],
        paths: ['/warehouse/download-dms'],
        title: 'Download DMS Input',
        description: 'Upload inventory, then generate and download DMS input files.'
    },
    ebco_opsmanager: {
        // Four systems: the order desk end to end (orders in, through their states,
        // picked, billed), the Supply Sheet that dispatches them, TAT Check, and Dealer
        // Payments in full. Lands on the launcher, which shows exactly the tiles in
        // `tiles`, and keeps the sidebar's Home link to move between them.
        home: '/home',
        tiles: ['orders', 'supply', 'tat-check', 'dealer-payments', 'sku-location', 'upload-reports'],
        menuIds: [
            'launcher',             // Home
            'default',              // Dashboard
            'order-fulfilment',
            'upload-orders',
            'upload-invoices',
            'manage-orders',
            'download-picklist',
            'upload-irn-invoices',
            'supply-sheet',
            'supply-sheet-return',
            'supply-sheet-history',
            'supply-routes',
            'dealer-payments-outstanding',
            'dealer-payments-screen',
            'dealer-payments-log',
            'dealer-payments-history',
            'dealer-payments-executive-beats',
            'analytics-upload-reports'     // Analytics → Upload Reports only
        ],
        paths: [
            '/home',
            '/dashboard/default',
            '/warehouse/order-fulfilment',
            '/warehouse/upload-orders',
            '/warehouse/upload-invoices',
            '/warehouse/manage-orders',
            '/warehouse/download-picklist',
            '/warehouse/upload-irn-invoices',
            '/warehouse/supply-sheet',     // and Supply Sheet Return, Supply Sheet History and Routes (/warehouse/supply-sheet/...)
            '/tat-check',
            // Every Dealer Payments page (the server allows the same: shared/auth.py).
            '/dealer-payments',
            // SKU Location: locations, latest PO invoice dates and stock (read only).
            '/sku-location',
            // Analytics → Upload Reports, and no other analytics page (the server allows its
            // uploads only: shared/auth.py).
            { path: '/analytics/upload-reports', exact: true }
        ],
        // Admin-only actions this role may also take. The server allows the same:
        // UPLOAD_ROLES in sales/tat_check/router.py and this role's list in shared/auth.py.
        actions: ['tat-check-upload'],
        title: 'Order Tracking',
        description: 'Upload orders, print picklists, upload IRN invoices and print supply sheets.'
    }
};

// Roles other than admin that may open an admin-guarded page, per path. The server
// checks the same in the page's own router (e.g. sales/dealer_payments/router.py).
export const EXTRA_ROLES_FOR_PATH = {
    '/warehouse/order-fulfilment': ['ebco_opsmanager'],
    '/dealer-payments': ['ebco_opsmanager'],
    '/analytics/upload-reports': ['ebco_opsmanager']
};

// Kept under its old name so nothing that imported it breaks. The two original entries
// are still single-screen; the name is simply no longer true of every row.
export const SINGLE_SCREEN_ROLES = SCOPED_ROLES;

// The scope this role is confined to, or null when the role is unrestricted.
export const scopeForRole = (role) => SCOPED_ROLES[role] || null;

// Whether this role may take an admin-only action (admin always may).
export const roleMay = (role, action) => role === 'admin' || !!scopeForRole(role)?.actions?.includes(action);

// Whether a scoped role may open this path. Matched by prefix against each allowed path,
// so '/warehouse/manage-orders/42' is inside '/warehouse/manage-orders' — but
// '/warehouse/upload-products' is NOT inside '/warehouse/upload-orders', because the
// comparison is per entry rather than against a shared stem. An entry written
// { path, exact: true } matches that path only (a trailing '/' allowed).
export const scopeAllowsPath = (scope, pathname) =>
    !!scope &&
    (scope.paths || []).some((p) =>
        typeof p === 'string' ? pathname.startsWith(p) : pathname.replace(/\/+$/, '') === p.path
    );
