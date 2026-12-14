import React, { useCallback, useEffect, useState } from 'react';
import { Box, Button, Typography, CircularProgress, Grid, Paper, Alert } from '@material-ui/core';
import { makeStyles } from '@material-ui/styles';
import { IconUpload } from '@tabler/icons';
import { getFeedStatus, uploadFeed } from '../../services/tatCheckService';
import { getBeatFeedStatus, uploadBeatFeed } from '../../services/beatOutstandingService';
import DmsReportLink, { DMS_REPORTS } from '../../ui-component/DmsReportLink';

// The DMS / Tally uploads. Each replaces the previous one of the same kind.
//   FEEDS       read by TAT Check (views/tat-check/TatCheck.js) — Admin pages, one per file
//   BEAT_FEEDS  read by Beat Outstanding (views/beat-outstanding/BeatOutstanding.js) — the
//               Outlet Master, uploaded on the Beat Outstanding page (UploadRow below) by
//               admins and the Ebco ops manager. There is no Beat Plan upload: the day's
//               beats are set on the Beat Outstanding page. The Tally outstanding
//               report is not an upload: it is never stored (see BeatOutstanding.js)

const TAT_API = { getStatus: getFeedStatus, upload: uploadFeed, usedBy: 'TAT Check' };
const BEAT_API = { getStatus: getBeatFeedStatus, upload: uploadBeatFeed, usedBy: 'Beat Outstanding' };

// `replacedText` (optional) says what an upload replaces, when not simply the last one.
// Where each file comes from: `report` is a DMS report (path, link, date range — see
// DMS_REPORTS); `hint` the plain source when there is no report to link to.
export const FEEDS = [
  {
    feed: 'inventory',
    label: 'DMS Inventory',
    title: 'DMS Inventory Upload',
    report: DMS_REPORTS.inventory,
    accept: '.csv,.xlsx',
    ...TAT_API,
  },
  {
    feed: 'dispatch_pending',
    label: 'Dispatch and Pending',
    title: 'Dispatch and Pending Upload',
    hint: 'Ebco → Email',
    accept: '.xlsx',
    ...TAT_API,
  },
  {
    feed: 'grn',
    label: 'GRN',
    title: 'GRN Upload',
    report: DMS_REPORTS.grn,
    accept: '.csv,.xlsx',
    replacedText: 'Bills already here updated, new ones added; all other bills kept.',
    ...TAT_API,
  },
  {
    // DMS orders: those not on Ebco's Pending sheet yet are counted In PO on TAT Check.
    feed: 'primary_orders',
    label: 'DMS Primary Orders',
    title: 'DMS Primary Order Upload',
    report: DMS_REPORTS.primary_orders,
    accept: '.csv,.xlsx',
    replacedText: 'Orders already here updated, new ones added; all other orders kept.',
    ...TAT_API,
  },
];

export const BEAT_FEEDS = [
  {
    feed: 'outlets',
    label: 'Outlet Master',
    title: 'Outlet Master Upload',
    accept: '.csv,.xlsx',
    ...BEAT_API,
  },
];

const ALL_FEEDS = [...FEEDS, ...BEAT_FEEDS];

const useStyles = makeStyles(() => ({
  muted: { color: '#7a869a' },
  mono: { fontFamily: 'monospace', fontSize: '0.85rem' },
}));

const nf = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 });
const fmtDateTime = (iso) => {
  if (!iso) return '—';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' });
};
const errMsg = (e, fallback) => e?.response?.data?.msg || fallback;

const lastText = (s) => {
  const last = s?.last_upload;
  if (!last) return 'Not uploaded yet';
  const who = s.distributor ? `${s.distributor}${s.report_to ? ` (up to ${s.report_to})` : ''}: ` : '';
  return `${who}${fmtDateTime(last.uploaded_on)}${last.uploaded_by ? ` by ${last.uploaded_by}` : ''}`;
};

// Whether a picked file is of a type `accept` ('.csv,.xlsx') allows; no `accept` allows any.
export const acceptsFile = (file, accept) => {
  const exts = (accept || '').split(',').map((x) => x.trim().toLowerCase()).filter((x) => x.startsWith('.'));
  return !exts.length || exts.some((x) => file.name.toLowerCase().endsWith(x));
};
export const wrongTypeText = (file, accept) =>
  `${file.name} is not a ${accept.split(',').map((x) => x.trim()).join(' or ')} file — nothing was uploaded.`;

// Picking a file uploads it at once — no separate Upload button. A file of the wrong type is
// refused here; one in the wrong layout is refused by the server (nothing is changed).
export const UploadRow = ({ def, statuses, onUploaded }) => {
  const classes = useStyles();
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const inputId = `feed-upload-${def.feed}`;

  const upload = async (picked) => {
    if (!picked) return;
    setFile(picked);
    setMsg(null);
    if (!acceptsFile(picked, def.accept)) {
      setMsg({ type: 'error', text: wrongTypeText(picked, def.accept) });
      return;
    }
    setBusy(true);
    try {
      const res = await def.upload(def.feed, picked);
      const counts = Object.entries(res.result.counts)
        .map(([k, n]) => `${nf.format(n)} ${k} rows`)
        .join(', ');
      const warn = res.result.warning_count ? ` · ${res.result.warning_count} warning(s)` : '';
      const whose = res.result.distributor ? ` for ${res.result.distributor}` : '';
      setMsg({
        type: 'success',
        text: `Loaded ${counts}${whose}${warn}. ${def.replacedText || 'Previous upload replaced.'}`,
        warnings: res.result.warnings || [],
      });
      setFile(null);
      onUploaded();
    } catch (e) {
      setMsg({ type: 'error', text: errMsg(e, 'Upload failed — nothing was changed.') });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Box py={1.5} style={{ borderBottom: '1px solid #eef0f3' }}>
      <Grid container spacing={1} alignItems="center">
        <Grid item xs={12} sm={5}>
          <Typography variant="subtitle2">{def.label}</Typography>
          <Typography variant="caption" className={classes.muted} component="div">
            {def.report ? <DmsReportLink report={def.report} /> : def.hint}
          </Typography>
          {(statuses.length ? statuses : [null]).map((st, i) => (
            <Typography key={i} variant="caption" component="div" style={{ color: '#b91c1c', fontWeight: 600 }}>
              Last Updated: {lastText(st)}
            </Typography>
          ))}
        </Grid>
        <Grid item xs={12} sm={7}>
          <Box display="flex" alignItems="center" gap={1} flexWrap="wrap">
            <label htmlFor={inputId}>
              <input
                id={inputId}
                type="file"
                accept={def.accept}
                style={{ display: 'none' }}
                disabled={busy}
                onChange={(e) => {
                  const picked = e.target.files?.[0] || null;
                  e.target.value = '';
                  upload(picked);
                }}
              />
              <Button
                component="span"
                size="small"
                variant="contained"
                disabled={busy}
                startIcon={busy ? <CircularProgress size={14} /> : <IconUpload size={14} />}
              >
                {busy ? 'Uploading…' : 'Upload file'}
              </Button>
            </label>
            {file && (
              <Typography variant="body2" className={classes.mono}>
                {file.name}
              </Typography>
            )}
          </Box>
        </Grid>
      </Grid>
      {msg && (
        <Alert severity={msg.type} style={{ marginTop: 8 }}>
          {msg.text}
          {msg.warnings?.slice(0, 10).map((w) => (
            <div key={w} className={classes.mono}>
              {w}
            </div>
          ))}
        </Alert>
      )}
    </Box>
  );
};

const DmsFeedUpload = ({ feed }) => {
  const classes = useStyles();
  const def = ALL_FEEDS.find((f) => f.feed === feed);
  const [feeds, setFeeds] = useState([]);

  const loadStatus = useCallback(() => {
    def
      .getStatus()
      .then((res) => setFeeds(res.feeds || []))
      .catch(() => setFeeds([]));
  }, [def]);

  useEffect(() => {
    loadStatus();
  }, [loadStatus]);

  return (
    <Box>
      <Typography variant="h4" gutterBottom>
        {def.title}
      </Typography>
      <Typography variant="body2" className={classes.muted} style={{ marginBottom: 16 }}>
        Used by {def.usedBy}. Each upload replaces the previous one.
      </Typography>
      <Paper variant="outlined" style={{ padding: 16 }}>
        <UploadRow def={def} statuses={feeds.filter((f) => f.feed === def.feed)} onUploaded={loadStatus} />
      </Paper>
    </Box>
  );
};

export default DmsFeedUpload;
