import React from 'react';
import PropTypes from 'prop-types';
import { Chip } from '@material-ui/core';

// A dealer's credit cap, as an admin set it on Dealer Payments → Warning Dealers (0 =
// blacklisted): red when blacklisted or its Effective O/S is over the cap; nothing when there
// is no cap or it is within it (unless `showWithin`).
const inr = (v) => `₹${Number(v || 0).toLocaleString('en-IN', { maximumFractionDigits: 0 })}`;

const CreditCapChip = ({ status, cap, owed, showWithin, sx }) => {
  if (!status) return null;
  if (status === 'blacklisted') {
    return <Chip size="small" color="error" label="Blacklisted" title="Credit cap ₹0: no new order without the owner's say-so" sx={sx} />;
  }
  if (status === 'over_cap') {
    return (
      <Chip
        size="small"
        color="error"
        label={`Over credit cap ${inr(cap)}`}
        title={owed !== undefined && owed !== null ? `Effective O/S ${inr(owed)} is ${inr(owed - cap)} over the cap` : undefined}
        sx={sx}
      />
    );
  }
  return showWithin ? <Chip size="small" variant="outlined" label={`Credit cap ${inr(cap)}`} sx={sx} /> : null;
};

CreditCapChip.propTypes = {
  status: PropTypes.string,
  cap: PropTypes.oneOfType([PropTypes.number, PropTypes.string]),
  owed: PropTypes.oneOfType([PropTypes.number, PropTypes.string]),
  showWithin: PropTypes.bool,
  sx: PropTypes.object
};

export default CreditCapChip;
