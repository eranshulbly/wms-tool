// Updated MainRoutes.js file with Invoice Management routes

import React, { lazy } from 'react';
import { Route, Switch, Redirect, useLocation } from 'react-router-dom';

// project imports
import MainLayout from './../layout/MainLayout';
import Loadable from '../ui-component/Loadable';
import AuthGuard from './../utils/route-guard/AuthGuard';
import AdminGuard from './../utils/route-guard/AdminGuard';
import { EXTRA_ROLES_FOR_PATH } from './../utils/roleScope';
import EwayFillingGuard from './../utils/route-guard/EwayFillingGuard';
import UploadPermissionGuard from './../utils/route-guard/UploadPermissionGuard';
import SupplySheetGuard from './../utils/route-guard/SupplySheetGuard';

// system launcher (tile home)
const Launcher = Loadable(lazy(() => import('../views/launcher/Launcher')));

// warehouse management routing
const OrderUpload = Loadable(lazy(() => import('../views/warehouse/OrderUpload')));
const WarehouseDashboard = Loadable(lazy(() => import('../views/warehouse/WarehouseDashboard')));
const OrderManagement = Loadable(lazy(() => import('../views/warehouse/OrderManagement')));
const SubmittedOrders = Loadable(lazy(() => import('../views/warehouse/SubmittedOrders')));
const OrderFulfilment = Loadable(lazy(() => import('../views/warehouse/OrderFulfilment')));
const DownloadDmsInput = Loadable(lazy(() => import('../views/warehouse/DownloadDmsInput')));
const DownloadPicklist = Loadable(lazy(() => import('../views/warehouse/DownloadPicklist')));
const UploadIrnInvoices = Loadable(lazy(() => import('../views/warehouse/UploadIrnInvoices')));
const SupplySheetDownload = Loadable(lazy(() => import('../views/warehouse/SupplySheetDownload')));
const InvoiceUpload = Loadable(lazy(() => import('../views/warehouse/InvoiceUpload')));
const ProductUpload = Loadable(lazy(() => import('../views/warehouse/ProductUpload')));
const EwayBillGenerator = Loadable(lazy(() => import('../views/warehouse/EwayBillGenerator')));

// analytics routing
const TargetTracker = Loadable(lazy(() => import('../views/analytics/TargetTracker')));
const InventoryReport = Loadable(lazy(() => import('../views/analytics/InventoryReport')));
const DealerMonthlySales = Loadable(lazy(() => import('../views/analytics/DealerMonthlySales')));
const SchemeTracker = Loadable(lazy(() => import('../views/analytics/SchemeTracker')));

// admin routing
const AdminControls = Loadable(lazy(() => import('../views/admin/AdminControls')));
const DealerDiscountsPage = Loadable(lazy(() => import('../views/admin/DealerDiscountsPage')));

// PO Builder (top-level, admin only) — draft supplier POs with live scheme slabs
const BuildPo = Loadable(lazy(() => import('../views/po-builder/BuildPo')));
const PoBuilderMasters = Loadable(lazy(() => import('../views/po-builder/PoBuilderMasters')));
const TatCheck = Loadable(lazy(() => import('../views/tat-check/TatCheck')));

// dealer payment tracker — Tally outstanding + receipts, payments logged here, PDCs
const DealerPayments = Loadable(lazy(() => import('../views/dealer-payments/DealerPayments')));
const PaymentLog = Loadable(lazy(() => import('../views/dealer-payments/PaymentLog')));
const DptExecutiveBeats = Loadable(lazy(() => import('../views/dealer-payments/ExecutiveBeats')));
const DptOutstanding = Loadable(lazy(() => import('../views/dealer-payments/DealerOutstanding')));
const DptWarningDealers = Loadable(lazy(() => import('../views/dealer-payments/WarningDealers')));
const LogPaymentPage = Loadable(lazy(() =>
    import('../views/dealer-payments/PaymentLog').then((m) => ({ default: m.LogPaymentPage }))));

//-----------------------|| MAIN ROUTING ||-----------------------//

const MainRoutes = () => {
    const location = useLocation();

    return (
        <Route
            path={[
                '/home',
                '/dashboard/default',
                '/warehouse/submitted-orders',
                '/warehouse/order-fulfilment',
                '/warehouse/download-dms',
                '/warehouse/download-picklist',
                '/warehouse/upload-irn-invoices',
                '/warehouse/upload-orders',
                '/warehouse/manage-orders',
                '/warehouse/upload-invoices',
                '/warehouse/upload-products',
                '/warehouse/supply-sheet',
                '/warehouse/eway-bill',
                '/analytics',
                '/analytics/target-tracker',
                '/analytics/inventory-report',
                '/analytics/dealer-monthly-sales',
                '/analytics/scheme-tracker',
                // Admin routes
                '/admin-controls',
                '/dealer-discounts',
                '/sku-master-upload',
                '/scheme-upload',
                '/dealer-payments',
                '/dealer-payments/log',
                '/dealer-payments/payments',
                '/dealer-payments/executive-beats',
                '/dealer-payments/outstanding',
                '/dealer-payments/warning-dealers',
                '/po-builder',
                '/tat-check',
            ]}
        >
            <MainLayout>
                <Switch location={location} key={location.pathname}>
                    {/* System launcher — the post-login landing */}
                    <Route path="/home" render={() => <AuthGuard><Launcher /></AuthGuard>} />
                    <Route path="/dashboard/default" render={() => <AuthGuard><WarehouseDashboard /></AuthGuard>} />

                    {/* Warehouse Management Routes */}
                    <Route path="/warehouse/submitted-orders" render={() => <AuthGuard><SubmittedOrders /></AuthGuard>} />
                    <Route
                        path="/warehouse/order-fulfilment"
                        render={() => (
                            <AuthGuard>
                                <AdminGuard alsoRoles={EXTRA_ROLES_FOR_PATH['/warehouse/order-fulfilment']}>
                                    <OrderFulfilment />
                                </AdminGuard>
                            </AuthGuard>
                        )}
                    />
                    <Route path="/warehouse/download-dms" render={() => <AuthGuard><DownloadDmsInput /></AuthGuard>} />
                    <Route path="/warehouse/download-picklist" render={() => <AuthGuard><DownloadPicklist /></AuthGuard>} />
                    <Route path="/warehouse/upload-irn-invoices" render={() => <AuthGuard><UploadIrnInvoices /></AuthGuard>} />
                    <Route path="/warehouse/upload-orders" render={() => <AuthGuard><OrderUpload /></AuthGuard>} />
                    <Route path="/warehouse/manage-orders" render={() => <AuthGuard><OrderManagement /></AuthGuard>} />
                    <Route
                        path="/warehouse/upload-products"
                        render={() => (
                            <AuthGuard>
                                <UploadPermissionGuard uploadType="products">
                                    <ProductUpload />
                                </UploadPermissionGuard>
                            </AuthGuard>
                        )}
                    />
                    <Route path="/warehouse/upload-invoices" render={() => <AuthGuard><InvoiceUpload /></AuthGuard>} />
                    <Route
                        path="/warehouse/supply-sheet"
                        render={() => (
                            <AuthGuard>
                                <SupplySheetGuard>
                                    <SupplySheetDownload />
                                </SupplySheetGuard>
                            </AuthGuard>
                        )}
                    />
                    <Route
                        path="/warehouse/eway-bill"
                        render={() => (
                            <AuthGuard>
                                <EwayFillingGuard>
                                    <EwayBillGenerator />
                                </EwayFillingGuard>
                            </AuthGuard>
                        )}
                    />

                    {/* Analytics — /analytics lands on Target Tracker */}
                    <Route path="/analytics/target-tracker" render={() => <AuthGuard><TargetTracker /></AuthGuard>} />
                    <Route path="/analytics/inventory-report" render={() => <AuthGuard><InventoryReport /></AuthGuard>} />
                    <Route
                        path="/analytics/dealer-monthly-sales"
                        render={() => (
                            <AuthGuard>
                                <AdminGuard>
                                    <DealerMonthlySales />
                                </AdminGuard>
                            </AuthGuard>
                        )}
                    />
                    <Route
                        path="/analytics/scheme-tracker"
                        render={() => (
                            <AuthGuard>
                                <AdminGuard>
                                    <SchemeTracker />
                                </AdminGuard>
                            </AuthGuard>
                        )}
                    />
                    <Route exact path="/analytics" render={() => <Redirect to="/analytics/target-tracker" />} />

                    {/* Admin routes */}
                    <Route
                        path="/admin-controls"
                        render={() => (
                            <AuthGuard>
                                <AdminGuard>
                                    <AdminControls />
                                </AdminGuard>
                            </AuthGuard>
                        )}
                    />
                    <Route
                        path="/dealer-discounts"
                        render={() => (
                            <AuthGuard>
                                <AdminGuard>
                                    <DealerDiscountsPage />
                                </AdminGuard>
                            </AuthGuard>
                        )}
                    />

                    {/* Dealer Payment Tracker — admin and the Ebco ops manager (sales/dealer_payments/router.py). */}
                    <Route
                        path="/dealer-payments/log"
                        render={() => (
                            <AuthGuard>
                                <AdminGuard alsoRoles={EXTRA_ROLES_FOR_PATH['/dealer-payments']}>
                                    <LogPaymentPage />
                                </AdminGuard>
                            </AuthGuard>
                        )}
                    />
                    <Route
                        path="/dealer-payments/outstanding"
                        render={() => (
                            <AuthGuard>
                                <AdminGuard alsoRoles={EXTRA_ROLES_FOR_PATH['/dealer-payments']}>
                                    <DptOutstanding />
                                </AdminGuard>
                            </AuthGuard>
                        )}
                    />
                    <Route
                        path="/dealer-payments/warning-dealers"
                        render={() => (
                            <AuthGuard>
                                <AdminGuard alsoRoles={EXTRA_ROLES_FOR_PATH['/dealer-payments']}>
                                    <DptWarningDealers />
                                </AdminGuard>
                            </AuthGuard>
                        )}
                    />
                    <Route
                        path="/dealer-payments/executive-beats"
                        render={() => (
                            <AuthGuard>
                                <AdminGuard alsoRoles={EXTRA_ROLES_FOR_PATH['/dealer-payments']}>
                                    <DptExecutiveBeats />
                                </AdminGuard>
                            </AuthGuard>
                        )}
                    />
                    <Route
                        path="/dealer-payments/payments"
                        render={() => (
                            <AuthGuard>
                                <AdminGuard alsoRoles={EXTRA_ROLES_FOR_PATH['/dealer-payments']}>
                                    <PaymentLog />
                                </AdminGuard>
                            </AuthGuard>
                        )}
                    />
                    <Route
                        path="/dealer-payments"
                        render={() => (
                            <AuthGuard>
                                <AdminGuard alsoRoles={EXTRA_ROLES_FOR_PATH['/dealer-payments']}>
                                    <DealerPayments />
                                </AdminGuard>
                            </AuthGuard>
                        )}
                    />

                    {/* PO Builder masters that live in the Admin menu (menu-items/admin.js). */}
                    <Route
                        path="/sku-master-upload"
                        render={() => (
                            <AuthGuard>
                                <AdminGuard>
                                    <PoBuilderMasters key="sku-master" section="sku-master" />
                                </AdminGuard>
                            </AuthGuard>
                        )}
                    />
                    <Route
                        path="/scheme-upload"
                        render={() => (
                            <AuthGuard>
                                <AdminGuard>
                                    <PoBuilderMasters key="schemes" section="schemes" />
                                </AdminGuard>
                            </AuthGuard>
                        )}
                    />
                    <Redirect exact from="/po-builder/sku-master" to="/sku-master-upload" />
                    <Redirect exact from="/po-builder/schemes" to="/scheme-upload" />

                    {/* PO Builder — supplier POs with live scheme slabs, admin only.
                        Each master-data page is its own sidebar item (menu-items/poBuilder.js). */}
                    <Redirect exact from="/po-builder" to="/po-builder/build" />
                    <Route
                        path="/po-builder/build"
                        render={() => (
                            <AuthGuard>
                                <AdminGuard>
                                    <BuildPo />
                                </AdminGuard>
                            </AuthGuard>
                        )}
                    />
                    <Route
                        path="/po-builder/:section(sku-mapping|settings)"
                        render={() => (
                            <AuthGuard>
                                <AdminGuard>
                                    <PoBuilderMasters />
                                </AdminGuard>
                            </AuthGuard>
                        )}
                    />

                    {/* TAT Check — stock / in transit / in PO for a SKU. Any logged-in user
                        can check; the files it reads are uploaded from the Admin menu. */}
                    <Route path="/tat-check" render={() => <AuthGuard><TatCheck /></AuthGuard>} />
                </Switch>
            </MainLayout>
        </Route>
    );
};

export default MainRoutes;