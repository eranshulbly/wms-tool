import React, { useState, useEffect, useCallback, useMemo } from 'react';
import {
  Grid,
  Box,
  Typography,
  Card,
  CardContent,
  FormControl,
  InputLabel,
  Select,
  MenuItem,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TablePagination,
  Paper,
  Chip,
  CircularProgress,
  Button
} from '@material-ui/core';
import { IconRefresh } from '@tabler/icons';

import MainCard from '../../ui-component/cards/MainCard';
import { gridSpacing } from '../../store/constant';
import { getWaConversions } from '../../services/orderService';

// Converted Order Tracking — every part-convertor file the WhatsApp group sent, who sent
// it, which order it was for, and what the bot did with it. Any member of the group may
// send files, so this page is the record of who converted what.
// Backend: GET /api/orders/wa-conversions (api/modules/fulfillment/convertor_bot).

const OUTCOMES = {
  applied: { label: 'Converted ✅', color: 'success' },
  parse_error: { label: 'Unreadable sheet', color: 'error' },
  not_xlsx: { label: 'Not .xlsx', color: 'warning' },
  too_large: { label: 'Too large', color: 'warning' },
  no_match: { label: 'Order not identified', color: 'warning' },
  ambiguous: { label: 'Several orders named', color: 'warning' },
  done: { label: 'Already sent to DMS', color: 'default' },
  converted_by_other: { label: 'Already converted', color: 'default' },
  changed_since: { label: 'Order changed since', color: 'default' }
};

const STAGES = {
  submitted: 'Submitted',
  re_submitted: 'Re-Submitted',
  ready: 'Ready for DMS',
  done: 'DMS downloaded'
};

const fmt = (v) => (v ? new Date(v).toLocaleString() : '—');

const ConvertedOrderTracking = () => {
  const [files, setFiles] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [resultFilter, setResultFilter] = useState('all');
  const [senderFilter, setSenderFilter] = useState('all');
  const [page, setPage] = useState(0);
  const [rowsPerPage, setRowsPerPage] = useState(25);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await getWaConversions();
      setFiles(data.files || []);
    } catch (e) {
      setError(e?.response?.data?.msg || 'Failed to load converted orders');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    setPage(0);
  }, [resultFilter, senderFilter]);

  const senders = useMemo(() => Array.from(new Set(files.map((f) => f.sender))).sort(), [files]);

  const filtered = useMemo(
    () =>
      files.filter(
        (f) =>
          (resultFilter === 'all' ||
            (resultFilter === 'refused' ? f.outcome !== 'applied' : f.outcome === resultFilter)) &&
          (senderFilter === 'all' || f.sender === senderFilter)
      ),
    [files, resultFilter, senderFilter]
  );

  const paged = filtered.slice(page * rowsPerPage, page * rowsPerPage + rowsPerPage);

  return (
    <Grid container spacing={gridSpacing}>
      <Grid item xs={12}>
        <Card>
          <CardContent>
            <Grid container spacing={gridSpacing} alignItems="center">
              <Grid item xs={12} sm={6} md={3}>
                <FormControl fullWidth size="small">
                  <InputLabel>Result</InputLabel>
                  <Select value={resultFilter} label="Result" onChange={(e) => setResultFilter(e.target.value)}>
                    <MenuItem value="all">All results</MenuItem>
                    <MenuItem value="applied">Converted</MenuItem>
                    <MenuItem value="refused">Not converted</MenuItem>
                  </Select>
                </FormControl>
              </Grid>
              <Grid item xs={12} sm={6} md={4}>
                <FormControl fullWidth size="small">
                  <InputLabel>Sender</InputLabel>
                  <Select value={senderFilter} label="Sender" onChange={(e) => setSenderFilter(e.target.value)}>
                    <MenuItem value="all">All senders</MenuItem>
                    {senders.map((s) => (
                      <MenuItem key={s} value={s}>
                        {s}
                      </MenuItem>
                    ))}
                  </Select>
                </FormControl>
              </Grid>
              <Grid item xs={12} md={5} sx={{ textAlign: { md: 'right' } }}>
                <Button size="small" startIcon={<IconRefresh size={16} />} onClick={load} disabled={loading}>
                  Refresh
                </Button>
              </Grid>
            </Grid>
          </CardContent>
        </Card>
      </Grid>

      <Grid item xs={12}>
        <MainCard
          title={`Converted Order Tracking${filtered.length ? ` (${filtered.length})` : ''}`}
          content={false}
        >
          {loading ? (
            <Box sx={{ display: 'flex', justifyContent: 'center', p: 5 }}>
              <CircularProgress />
            </Box>
          ) : error ? (
            <Box sx={{ p: 3 }}>
              <Typography color="error">{error}</Typography>
            </Box>
          ) : filtered.length === 0 ? (
            <Box sx={{ p: 3 }}>
              <Typography color="textSecondary">
                {files.length === 0
                  ? 'No part-convertor files have come in from the WhatsApp group yet.'
                  : 'No files match the filters.'}
              </Typography>
            </Box>
          ) : (
            <>
              <TableContainer component={Paper} elevation={0}>
                <Table>
                  <TableHead>
                    <TableRow>
                      <TableCell>When</TableCell>
                      <TableCell>Sender</TableCell>
                      <TableCell>File</TableCell>
                      <TableCell>Order #</TableCell>
                      <TableCell>Dealer</TableCell>
                      <TableCell>Result</TableCell>
                      <TableCell>Order now</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {paged.map((f) => {
                      const o = OUTCOMES[f.outcome] || { label: f.outcome, color: 'default' };
                      return (
                        <TableRow key={f.id} hover>
                          <TableCell>{fmt(f.received_at)}</TableCell>
                          <TableCell>{f.sender}</TableCell>
                          <TableCell sx={{ maxWidth: 260, wordBreak: 'break-word' }}>{f.file_name || '—'}</TableCell>
                          <TableCell>{f.order_number || '—'}</TableCell>
                          <TableCell>{f.dealer_name || '—'}</TableCell>
                          <TableCell>
                            <Chip size="small" color={o.color} label={o.label} />
                            {f.detail && (
                              <Typography variant="caption" color="textSecondary" display="block">
                                {f.detail}
                              </Typography>
                            )}
                          </TableCell>
                          <TableCell>{STAGES[f.dms_status] || f.dms_status || '—'}</TableCell>
                        </TableRow>
                      );
                    })}
                  </TableBody>
                </Table>
              </TableContainer>
              <TablePagination
                component="div"
                count={filtered.length}
                page={page}
                onPageChange={(e, p) => setPage(p)}
                rowsPerPage={rowsPerPage}
                onRowsPerPageChange={(e) => {
                  setRowsPerPage(parseInt(e.target.value, 10));
                  setPage(0);
                }}
                rowsPerPageOptions={[10, 25, 50, 100]}
              />
            </>
          )}
        </MainCard>
      </Grid>
    </Grid>
  );
};

export default ConvertedOrderTracking;
