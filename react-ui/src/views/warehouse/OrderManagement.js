import React, { useState, useEffect, useMemo, useCallback } from 'react';
import { useSelector } from 'react-redux';
import { Grid, Typography, Snackbar, Alert } from '@material-ui/core';
import { gridSpacing } from '../../store/constant';

import { useOrderManagementStyles } from './styles/orderManagement.styles';
import { useWarehouse } from '../../context/WarehouseContext';
import { useSnackbar } from '../../hooks/useSnackbar';
import {
  getOrders,
  getOrderDetails,
  updateOrderStatus,
  completeDispatch
} from '../../services/orderService';

import OrdersTable from './components/OrdersTable';
import { ORDER_STATUS_DATA } from './constants/statuses';
import { formatDate, getTimeInState } from './utils';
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

const OrderManagement = () => {
  const classes = useOrderManagementStyles();
  const user = useSelector((state) => state.account.user);
  const { snackbar, showSnackbar, hideSnackbar } = useSnackbar();

  const allowedStatuses = useMemo(() => {
    const orderStates = user?.permissions?.order_states;
    if (!orderStates || orderStates.length === 0) return null;
    return orderStates.map((name) => name.toLowerCase().replace(/ /g, '-'));
  }, [user]);

  const { selectedCompany: company } = useWarehouse();

  // No warehouse / status filter: every order the user may see, searched column by column.
  const statusFilter = 'all';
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
      const response = await getOrders('all', company, null, ALL_ORDERS);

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
  }, [company]);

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

  // Each column's search box: the row's text in that column contains what is typed.
  const filteredOrders = useMemo(() => {
    const terms = Object.entries(search).filter(([, v]) => v && v.trim());
    if (!terms.length) return allOrders;
    return allOrders.filter((o) =>
      terms.every(([col, v]) => (SEARCH_TEXT[col] ? SEARCH_TEXT[col](o) : '').toLowerCase().includes(v.trim().toLowerCase()))
    );
  }, [allOrders, search]);
  const onSearch = (col, value) => {
    setSearch((s) => ({ ...s, [col]: value }));
    setPage(0);
  };

  const pagedOrders = filteredOrders.slice(page * rowsPerPage, page * rowsPerPage + rowsPerPage);

  return (
    <Grid container spacing={gridSpacing}>
      <Grid item xs={12}>
        <Typography variant="h3" gutterBottom>Order Management</Typography>
        <Typography variant="subtitle1" color="textSecondary" gutterBottom>
          Manage orders through their lifecycle: Open → Picking → Packed → Invoiced → Dispatch Ready → Completed
        </Typography>
      </Grid>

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
        allowedStatuses={allowedStatuses}
        classes={classes}
      />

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
