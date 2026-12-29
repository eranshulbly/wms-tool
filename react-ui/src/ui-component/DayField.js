import React, { useEffect, useRef, useState } from 'react';
import PropTypes from 'prop-types';
import { IconButton, InputAdornment, TextField } from '@material-ui/core';
import { IconCalendar } from '@tabler/icons';

// A date box typed and shown day first, with the month as a name ("9 Dec 2026"), whatever
// language the computer is set to (the browser's own date box follows the computer, so on an
// English (US) machine 9/12/2026 is read as 12 September). The calendar button opens the
// browser's calendar. `value` and `onChange` are YYYY-MM-DD; onChange fires when a date is
// settled — leaving the box, Enter, or a calendar pick — not on every key.

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export const fmtDay = (iso) => {
  const [y, m, d] = (iso || '').split('-').map(Number);
  return y && m && d ? `${d} ${MONTHS[m - 1]} ${y}` : '';
};

// Day first: "9/12/2026", "9-12-26", "9.12", "9 Dec", "9 December 2026". No year: this year.
export const parseDay = (text) => {
  const m = /^\s*(\d{1,2})\s*[/\-. ]\s*(\d{1,2}|[a-z]{3,})\.?\s*(?:[/\-., ]\s*(\d{2}|\d{4}))?\s*$/i.exec(text || '');
  if (!m) return '';
  const day = Number(m[1]);
  let month = Number(m[2]);
  if (Number.isNaN(month)) month = MONTHS.findIndex((n) => m[2].toLowerCase().startsWith(n.toLowerCase())) + 1;
  let year = m[3] ? Number(m[3]) : new Date().getFullYear();
  if (year < 100) year += 2000;
  const d = new Date(Date.UTC(year, month - 1, day));
  if (!month || d.getUTCFullYear() !== year || d.getUTCMonth() !== month - 1 || d.getUTCDate() !== day) return '';
  return d.toISOString().slice(0, 10);
};

const DayField = ({ label, value, onChange, min, max, sx }) => {
  const [text, setText] = useState(fmtDay(value));
  const pickerRef = useRef(null);
  useEffect(() => setText(fmtDay(value)), [value]);

  const parsed = parseDay(text);
  // Only a date typed here is held to min / max; the one in use is shown as it is.
  const outside = parsed && parsed !== value && ((min && parsed < min) || (max && parsed > max));
  const settle = () => {
    if (parsed && !outside && parsed !== value) onChange(parsed);
    else if (!parsed || outside) setText(fmtDay(value)); // a bad entry goes back to the date in use
  };

  return (
    <TextField
      size="small"
      label={label}
      value={text}
      onChange={(e) => setText(e.target.value)}
      onBlur={settle}
      onKeyDown={(e) => {
        if (e.key === 'Enter') {
          e.preventDefault();
          settle();
        }
      }}
      error={!!text && (!parsed || !!outside)}
      helperText={text && !parsed ? 'Day first, e.g. 9/12/2026' : outside ? `${fmtDay(min)} to ${fmtDay(max)}` : undefined}
      InputLabelProps={{ shrink: true }}
      InputProps={{
        endAdornment: (
          <InputAdornment position="end">
            <IconButton
              size="small"
              aria-label="Pick the date from a calendar"
              onClick={() => {
                const el = pickerRef.current;
                if (!el) return;
                if (el.showPicker) el.showPicker();
                else el.click();
              }}
            >
              <IconCalendar size={16} />
            </IconButton>
            {/* The browser calendar, hidden: only its pop-up is used. */}
            <input
              ref={pickerRef}
              type="date"
              value={value || ''}
              min={min || undefined}
              max={max || undefined}
              onChange={(e) => e.target.value && onChange(e.target.value)}
              tabIndex={-1}
              aria-hidden="true"
              style={{ position: 'absolute', right: 0, bottom: 0, width: 0, height: 0, opacity: 0, border: 0, padding: 0 }}
            />
          </InputAdornment>
        )
      }}
      sx={{ width: 170, ...sx }}
    />
  );
};

DayField.propTypes = {
  label: PropTypes.string.isRequired,
  value: PropTypes.string,
  onChange: PropTypes.func.isRequired,
  min: PropTypes.string,
  max: PropTypes.string,
  sx: PropTypes.object
};

export default DayField;
