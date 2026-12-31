import React, { useState, useEffect, useMemo, useCallback } from 'react';
import { useSelector } from 'react-redux';
import { Grid, Typography, Snackbar, Alert, IconButton, Tooltip } from '@material-ui/core';
import RefreshIcon from '@material-ui/icons/Refresh';
import { gridSpacing } from '../../store/constant';

import { useOrderManagementStyles } from './styles/orderManagement.styles';
import { useWarehouseDashboardStyles } from './styles/warehouseDashboard.styles';
import { useWarehouse } from '../../context/WarehouseContext';
import { useSnackbar } from '../../hooks/useSnackbar';
import {
  getOrders,
  getOrderStatusCounts,
  getOrderDetails,
  updateOrderStatus,
  setOrderStatus,
  completeDispatch
} from '../../services/orderService';

import OrdersTable from './components/OrdersTable';
import FilterControls from './components/FilterControls';
import CompactStatusSummary from './components/CompactStatusSummary';
import SetStatusDialog from './components/SetStatusDialog';
import { ORDER_STATUS_DATA } from './constants/statuses';
import { formatDate, getTimeInState, filterOrdersByStatus } from './utils';
import OrderDetailsDialog from './components/OrderDetailsDialog';

// Every order is loaded (not the API's default 100) so the search covers them all.
const ALL_ORDERS = 20000;

// The text each column shows, as searched.
const SEARCH_TEXT = {
  dealer: (o) => o.dealer_name || '',
  status: (o) => ORDER_STATUS_DATA[o.status]?.label || o.status || '',
  orderDate: (o) => formatDate(o.order_date) || '',
  timeInStatus: (o) => getTimeInState(o.current_state_time) || '',
  assignedTo: (o) => o.assigned_to || ''
};

// Manage Orders, Order Tracking's one page (Dashboard and Manage Orders were merged): the status counts,
// then every order — filtered by warehouse and status, searched column by column — with
// each order's next step, and for an admin a Set status button that moves it to any status.
const OrderManagement = () => {
  const classes = { ...useWarehouseDashboardStyles(), ...useOrderManagementStyles() };
  const user = useSelector((state) => state.account.user);
  const { snackbar, showSnackbar, hideSnackbar } = useSnackbar();

  const allowedStatuses = useMemo(() => {
    const orderStates = user?.permissions?.order_states;
    if (!orderStates || orderStates.length === 0) return null;
    return orderStates.map((name) => name.toLowerCase().replace(/ /g, '-'));
  }, [user]);

  const isAdmin = user?.role === 'admin';
  const {
    warehouses,
    companies,
    selectedWarehouse: warehouse,
    setSelectedWarehouse: setWarehouse,
    selectedCompany: company,
    setSelectedCompany: setCompany
  } = useWarehouse();

  const [statusFilter, setStatusFilter] = useState('all');
  const [statusCounts, setStatusCounts] = useState({});
  const [setStatusOrder, setSetStatusOrder] = useState(null);
  const [allOrders, setAllOrders] = useState([]);
  const [search, setSearch] = useState({});
  const [loading, setLoading] = useState(false);
  const [page, setPage] = useState(0);
  const [rowsPerPage, setRowsPerPage] = useState(25);
  const [selectedOrder, setSelectedOrder] = useState(null);
  const [orderDetailsOpen, setOrderDetailsOpen] = useState(false);

  const fetchOrders = useCallback(async (resetPage = false) => {
    if (!company) return;

    setLoading(true);
    try {
      const [response, counts] = await Promise.all([
        getOrders(warehouse, company, null, ALL_ORDERS),
        getOrderStatusCounts(warehouse, company).catch(() => null)
      ]);
      if (counts?.success) setStatusCounts(counts.status_counts || {});

      if (response.success) {
        const processed = (response.orders || []).map((order) => ({
          ...order,
          status: order.status || 'open',
          current_state_time: order.current_state_time || new Date().toISOString(),
          dealer_name: order.dealer_name || 'Unknown Dealer',
          assigned_to: order.assigned_to || 'Unassigned'
        }));
        setAllOrders(processed);
        if (resetPage) setPage(0);
      } else {
        showSnackbar('Error fetching orders: ' + response.msg, 'error');
        setAllOrders([]);
      }
    } catch (error) {
      console.error('Error fetching orders:', error);
      showSnackbar('Error fetching orders', 'error');
      setAllOrders([]);
    } finally {
      setLoading(false);
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [warehouse, company]);

  useEffect(() => { fetchOrders(true); }, [fetchOrders]);

  const handleOrderClick = async (order) => {
    setLoading(true);
    try {
      const response = await getOrderDetails(order.order_request_id);
      if (response.success) {
        setSelectedOrder(response.order);
        setOrderDetailsOpen(true);
      } else {
        showSnackbar('Error fetching order details: ' + response.msg, 'error');
      }
    } catch (error) {
      showSnackbar('Error fetching order details', 'error');
    } finally {
      setLoading(false);
    }
  };

  const handleOrderDetailsClose = () => {
    setOrderDetailsOpen(false);
    setSelectedOrder(null);
  };

  const handleStatusUpdate = async (order, action, additionalData = null) => {
    setLoading(true);
    try {
      let response;
      let successMessage = '';

      switch (action) {
        case 'open':
        case 'picking':
        case 'packed':
          response = await updateOrderStatus(order.order_request_id, action, additionalData);
          successMessage = `Order ${order.order_request_id} moved to ${action}`;
          break;

        case 'complete-dispatch':
        case 'completed':
          response = await completeDispatch(order.order_request_id);
          if (response.success) {
            successMessage = [
              'Order dispatched successfully!',
              `Order Number: ${response.final_order_number}`,
              `Dispatched: ${new Date(response.dispatched_date).toLocaleString()}`
            ].join('\n');
          }
          break;

        default:
          showSnackbar(`Unknown action: ${action}`, 'error');
          return;
      }

      if (response?.success) {
        showSnackbar(successMessage, 'success');
        if (action === 'completed' || action === 'complete-dispatch') {
          handleOrderDetailsClose();
        }
        await fetchOrders(false);
      } else if (response) {
        throw new Error(response.msg || 'Unknown error occurred');
      }
    } catch (error) {
      showSnackbar('Failed to update order status: ' + error.message, 'error');
    } finally {
      setLoading(false);
    }
  };

  const handleDialogStatusUpdate = async (order, action, additionalData = null) => {
    setLoading(true);
    try {
      let response;
      let successMessage = '';

      switch (action) {
        case 'completed':
        case 'complete-dispatch':
          response = await completeDispatch(order.order_request_id);
          if (response.success) {
            successMessage = [
              'Order dispatched successfully!',
              `Order Number: ${response.final_order_number}`,
              `Dispatched: ${new Date(response.dispatched_date).toLocaleString()}`
            ].join('\n');
          }
          break;

        default:
          response = await updateOrderStatus(order.order_request_id, action, additionalData);
          successMessage = `Order ${order.order_request_id} moved to ${action}`;
          break;
      }

      if (response?.success) {
        showSnackbar(successMessage, 'success');

        // Refresh the dialog with updated order data
        try {
          const updated = await getOrderDetails(order.order_request_id);
          if (updated.success) setSelectedOrder(updated.order);
        } catch {
          handleOrderDetailsClose();
        }

        await fetchOrders(false);

        if (action === 'completed' || action === 'complete-dispatch') {
          handleOrderDetailsClose();
        }
      } else if (response) {
        throw new Error(response.msg || 'Unknown error occurred');
      }
    } catch (error) {
      showSnackbar('Failed to update order status: ' + error.message, 'error');
    } finally {
      setLoading(false);
    }
  };

  const handleSetStatus = async (order, status, reason) => {
    try {
      const res = await setOrderStatus(order.order_request_id, status, reason);
      if (!res?.success) throw new Error(res?.msg || 'Unknown error');
      showSnackbar(res.msg, 'success');
      setSetStatusOrder(null);
      await fetchOrders(false);
    } catch (error) {
      showSnackbar('Could not set the status: ' + (error.response?.data?.msg || error.message), 'error');
    }
  };

  // The status filter, then each column's search box: the row's text in that column
  // contains what is typed.
  const filteredOrders = useMemo(() => {
    const byStatus = filterOrdersByStatus(allOrders, statusFilter);
    const terms = Object.entries(search).filter(([, v]) => v && v.trim());
    if (!terms.length) return byStatus;
    return byStatus.filter((o) =>
      terms.every(([col, v]) => (SEARCH_TEXT[col] ? SEARCH_TEXT[col](o) : '').toLowerCase().includes(v.trim().toLowerCase()))
    );
  }, [allOrders, search, statusFilter]);
  const onSearch = (col, value) => {
    setSearch((s) => ({ ...s, [col]: value }));
    setPage(0);
  };

  const pagedOrders = filteredOrders.slice(page * rowsPerPage, page * rowsPerPage + rowsPerPage);

  return (
    <Grid container spacing={gridSpacing}>
      <Grid item xs={12}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
          <Typography variant="h3" gutterBottom>Manage Orders</Typography>
          <Tooltip title="Refresh">
            <span>
              <IconButton size="small" onClick={() => fetchOrders(false)} disabled={loading}>
                <RefreshIcon />
              </IconButton>
            </span>
          </Tooltip>
        </div>
        <Typography variant="subtitle1" color="textSecondary" gutterBottom>
          Open → Picking → Packed → Invoiced → Dispatch Ready → Completed
        </Typography>
      </Grid>

      <FilterControls
        warehouses={warehouses}
        companies={companies}
        warehouse={warehouse}
        company={company}
        statusFilter={statusFilter}
        onWarehouseChange={(e) => setWarehouse(e.target.value)}
        onCompanyChange={(e) => setCompany(e.target.value)}
        onStatusFilterChange={(e) => { setStatusFilter(e.target.value); setPage(0); }}
        allowedStatuses={allowedStatuses}
        classes={classes}
      />

      <CompactStatusSummary
        statusCounts={statusCounts}
        loading={loading}
        classes={classes}
        allowedStatuses={allowedStatuses}
      />

      <OrdersTable
        orders={pagedOrders}
        totalCount={filteredOrders.length}
        search={search}
        onSearch={onSearch}
        page={page}
        rowsPerPage={rowsPerPage}
        onPageChange={(e, newPage) => setPage(newPage)}
        onRowsPerPageChange={(e) => { setRowsPerPage(parseInt(e.target.value, 10)); setPage(0); }}
        loading={loading}
        statusFilter={statusFilter}
        onOrderClick={handleOrderClick}
        onStatusUpdate={handleStatusUpdate}
        onSetStatus={isAdmin ? setSetStatusOrder : undefined}
        allowedStatuses={allowedStatuses}
        classes={classes}
      />

      <SetStatusDialog order={setStatusOrder} onClose={() => setSetStatusOrder(null)} onConfirm={handleSetStatus} />

      <OrderDetailsDialog
        open={orderDetailsOpen}
        order={selectedOrder}
        onClose={handleOrderDetailsClose}
        onStatusUpdate={handleDialogStatusUpdate}
        allowedStatuses={allowedStatuses}
        classes={classes}
      />

      <Snackbar
        open={snackbar.open}
        autoHideDuration={6000}
        onClose={hideSnackbar}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
      >
        <Alert onClose={hideSnackbar} severity={snackbar.severity}>
          {snackbar.message}
        </Alert>
      </Snackbar>
    </Grid>
  );
};

export default OrderManagement;
