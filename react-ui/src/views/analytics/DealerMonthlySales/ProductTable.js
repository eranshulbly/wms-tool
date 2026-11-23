import React, { Fragment, useMemo, useState } from 'react';
import { Box, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Typography } from '@material-ui/core';
import { IconChevronDown, IconChevronRight } from '@tabler/icons';

// Dealer Monthly Sales → By product: each product (DMS SKU) by month, the states picked
// adding up, for every dealer or one. Open a product for the dealers that ordered it.

const nf = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });
const show = (v) => (v ? nf.format(v) : '—');

// {month: value, total} from cells, for the states picked (and the dealer, when one is).
const rowOf = (cells, months, measure) => {
  const row = { total: 0 };
  months.forEach((m) => {
    row[m] = 0;
  });
  cells.forEach((c) => {
    row[c.month] = (row[c.month] || 0) + c[measure];
    row.total += c[measure];
  });
  return row;
};

const ProductTable = ({ data, months, monthLabel, measure, states, search, dealerId }) => {
  const [open, setOpen] = useState({});
  const dealers = data?.dealers || {};

  const products = useMemo(() => {
    const term = search.trim().toLowerCase();
    return (data?.products || [])
      .filter((p) => !term || `${p.sku_code} ${p.sku_name} ${p.category}`.toLowerCase().includes(term))
      .map((p) => {
        const cells = p.cells.filter((c) => states.includes(c.state) && (!dealerId || c.outlet_id === dealerId));
        return { ...p, cells, row: rowOf(cells, months, measure) };
      })
      .filter((p) => p.row.total)
      .sort((a, b) => b.row.total - a.row.total || a.sku_code.localeCompare(b.sku_code));
  }, [data, months, measure, states, search, dealerId]);

  const allRow = useMemo(() => rowOf(products.flatMap((p) => p.cells), months, measure), [products, months, measure]);

  // The dealers that ordered one product, largest first.
  const byDealer = (p) => {
    const groups = {};
    p.cells.forEach((c) => {
      (groups[c.outlet_id] = groups[c.outlet_id] || []).push(c);
    });
    return Object.entries(groups)
      .map(([oid, cells]) => ({ oid, row: rowOf(cells, months, measure) }))
      .sort((a, b) => b.row.total - a.row.total);
  };

  const cellsFor = (row, bold, muted) => (
    <>
      {months.map((m) => (
        <TableCell key={m} align="right" sx={{ fontWeight: bold ? 700 : 400, color: muted ? 'text.secondary' : undefined }}>
          {show(row[m])}
        </TableCell>
      ))}
      <TableCell align="right" sx={{ fontWeight: 700, color: muted ? 'text.secondary' : undefined }}>
        {show(row.total)}
      </TableCell>
    </>
  );

  return (
    <TableContainer sx={{ maxHeight: '68vh' }}>
      <Table size="small" stickyHeader>
        <TableHead>
          <TableRow>
            <TableCell sx={{ fontWeight: 600, bgcolor: '#fff' }}>Product</TableCell>
            <TableCell sx={{ fontWeight: 600, bgcolor: '#fff' }}>Category</TableCell>
            {months.map((m) => (
              <TableCell key={m} align="right" sx={{ fontWeight: 600, bgcolor: '#fff' }}>
                {monthLabel(m)}
              </TableCell>
            ))}
            <TableCell align="right" sx={{ fontWeight: 600, bgcolor: '#fff' }}>
              Total
            </TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          <TableRow>
            <TableCell sx={{ fontWeight: 700 }} colSpan={2}>
              All products ({products.length})
            </TableCell>
            {cellsFor(allRow, true)}
          </TableRow>
          {products.map((p) => (
            <Fragment key={p.sku_id}>
              <TableRow hover onClick={() => setOpen((o) => ({ ...o, [p.sku_id]: !o[p.sku_id] }))} sx={{ cursor: 'pointer' }}>
                <TableCell>
                  <Box display="flex" alignItems="center" gap={0.5}>
                    {open[p.sku_id] ? <IconChevronDown size={14} /> : <IconChevronRight size={14} />}
                    <Box>
                      <Typography variant="body2" sx={{ fontWeight: 500 }}>
                        {p.sku_code}
                      </Typography>
                      {p.sku_name && (
                        <Typography variant="caption" color="textSecondary">
                          {p.sku_name}
                        </Typography>
                      )}
                    </Box>
                  </Box>
                </TableCell>
                <TableCell sx={{ color: 'text.secondary' }}>{p.category}</TableCell>
                {cellsFor(p.row)}
              </TableRow>
              {open[p.sku_id] &&
                byDealer(p).map(({ oid, row }) => (
                  <TableRow key={`${p.sku_id}-${oid}`} sx={{ bgcolor: '#fafbfc' }}>
                    <TableCell sx={{ pl: 6, color: 'text.secondary' }}>{dealers[oid]?.outlet_name || oid}</TableCell>
                    <TableCell sx={{ color: 'text.secondary' }}>{dealers[oid]?.district}</TableCell>
                    {cellsFor(row, false, true)}
                  </TableRow>
                ))}
            </Fragment>
          ))}
          {!products.length && (
            <TableRow>
              <TableCell colSpan={months.length + 3} sx={{ color: 'text.secondary' }}>
                No product matches.
              </TableCell>
            </TableRow>
          )}
        </TableBody>
      </Table>
    </TableContainer>
  );
};

export default ProductTable;
