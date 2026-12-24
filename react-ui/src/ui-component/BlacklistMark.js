import React, { useEffect, useState } from 'react';
import PropTypes from 'prop-types';
import { Chip } from '@material-ui/core';
import api from '../services/api';

// The red "Blacklisted" mark beside a party's name, on every screen that shows parties.
// Who is blacklisted is set on Dealer Payments → Warning Dealers (a credit cap of ₹0, for a
// Tally dealer or a DMS-only one); the server hands out their names (GET
// dealer-payments/blacklist) and a party is marked when its name, reduced as the server
// reduces names (nameKey), is among them. The list is read once and kept for a few minutes.

// beat_outstanding/parser.py name_key: case, the 'M/S' prefix, '&' vs 'AND', punctuation and
// repeated spaces ignored; a run of single letters is one word of initials ('V K' -> 'VK').
export const nameKey = (name) => {
  let s = String(name ?? '')
    .trim()
    .toUpperCase()
    .replace(/&/g, ' AND ');
  s = s.replace(/^\s*M\s*\/\s*S\b\.?/, '');
  s = s.replace(/[^A-Z0-9]+/g, ' ');
  const words = [];
  s.split(' ')
    .filter(Boolean)
    .forEach((w) => {
      const last = words[words.length - 1];
      if (w.length === 1 && last && last.initials) last.w += w;
      else words.push({ w, initials: w.length === 1 });
    });
  return words.map((x) => x.w).join(' ');
};

const KEEP_MS = 3 * 60 * 1000;
let cache = null; // { at, names: Set }
let pending = null;
const listeners = new Set();

const load = () => {
  if (cache && Date.now() - cache.at < KEEP_MS) return Promise.resolve(cache.names);
  if (!pending) {
    pending = api
      .get('dealer-payments/blacklist')
      .then((res) => new Set(res.data?.names || []))
      .catch(() => (cache ? cache.names : new Set()))
      .then((names) => {
        cache = { at: Date.now(), names };
        pending = null;
        listeners.forEach((fn) => fn(names));
        return names;
      });
  }
  return pending;
};

/** Read the list again at once (after a dealer is blacklisted or taken off). */
export const refreshBlacklist = () => {
  cache = null;
  return load();
};

/** The blacklisted name keys (a Set), and isBlacklisted(name). */
export const useBlacklist = () => {
  const [names, setNames] = useState(() => (cache ? cache.names : new Set()));
  useEffect(() => {
    listeners.add(setNames);
    load().then(setNames);
    return () => listeners.delete(setNames);
  }, []);
  return { names, isBlacklisted: (name) => !!name && names.has(nameKey(name)) };
};

// A label like "Dealer Name (Town)": the name without the town in brackets at the end.
const withoutTown = (label) => String(label ?? '').replace(/\s*\([^()]*\)\s*$/, '');

const BlacklistMark = ({ name, townInBrackets, sx }) => {
  const { names } = useBlacklist();
  if (!name) return null;
  const hit = names.has(nameKey(name)) || (townInBrackets && names.has(nameKey(withoutTown(name))));
  if (!hit) return null;
  return (
    <Chip
      size="small"
      color="error"
      label="Blacklisted"
      title="Blacklisted on Warning Dealers: check with Sir before any order, picklist or dispatch for this party"
      sx={{ ml: 0.75, height: 20, fontSize: '0.7rem', fontWeight: 600, verticalAlign: 'middle', ...sx }}
    />
  );
};

BlacklistMark.propTypes = {
  name: PropTypes.string,
  townInBrackets: PropTypes.bool, // the name may end with "(Town)", as Dealer Payments labels do
  sx: PropTypes.object
};

export default BlacklistMark;
