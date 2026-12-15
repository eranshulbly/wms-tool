// Why an invoice was refused on Upload Orders: the lines billed with discounts other than
// those set in Dealer Discounts (api/modules/sales/dealer_discounts/check.py).
import React from 'react';
import { Alert, Table, TableBody, TableCell, TableHead, TableRow } from '@material-ui/core';

const DiscountIssues = ({ msg, issues }) => (
    <Alert severity="error" sx={{ mt: 1, textAlign: 'left' }}>
        {msg}
        {issues && issues.length > 0 && (
            <Table size="small" sx={{ mt: 1 }}>
                <TableHead>
                    <TableRow>
                        <TableCell>Item</TableCell>
                        <TableCell>Discount</TableCell>
                        <TableCell align="right">On invoice</TableCell>
                        <TableCell>Allowed</TableCell>
                    </TableRow>
                </TableHead>
                <TableBody>
                    {issues.map((x, i) => (
                        <TableRow key={`${x.item_code}-${x.check}-${i}`}>
                            <TableCell>
                                {x.item_code ? <strong>{x.item_code}</strong> : null}
                                {x.item_code && x.item_name ? ' — ' : ''}
                                {x.item_name}
                            </TableCell>
                            <TableCell>{x.check}</TableCell>
                            <TableCell align="right">{x.applied}%</TableCell>
                            <TableCell>{x.allowed}</TableCell>
                        </TableRow>
                    ))}
                </TableBody>
            </Table>
        )}
    </Alert>
);

export default DiscountIssues;
