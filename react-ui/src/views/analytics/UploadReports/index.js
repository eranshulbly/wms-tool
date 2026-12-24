import React from 'react';
import { Box, Paper, Typography } from '@material-ui/core';
import { UploadRow } from '../../dms-uploads/DmsFeedUpload';
import { ANALYTICS_FILES, useAnalyticsSources } from '../reportFiles';

// Analytics → Upload Reports (admin): every file the analytics reports read, uploaded in
// one place (Master Dashboard, DSR Sale Summary, Dealer Slab Tracker list theirs, read
// only). Each row is the same upload as where the file was uploaded before (the
// Outlet Master is Beat Outstanding's, the GRN TAT Check's, the SKU master Admin's), so
// those pages and this one always show the same last upload.

const UploadReports = () => {
  const [sources, reload] = useAnalyticsSources();
  // The shared upload row takes a feed's status rows ({feed, last_upload}).
  const statuses = (feed) => {
    const s = (sources || []).find((x) => x.key === feed);
    return s?.uploaded_on
      ? [{ feed, last_upload: { uploaded_on: s.uploaded_on, uploaded_by: s.uploaded_by } }]
      : [];
  };
  return (
    <Box>
      <Typography variant="h3" gutterBottom>
        Upload Reports
      </Typography>
      <Typography variant="body2" color="textSecondary" sx={{ mb: 2 }}>
        Every file the analytics reports read — Master Dashboard, DSR Sale Summary and Dealer Slab Tracker. Picking a file
        uploads it at once.
      </Typography>
      <Paper variant="outlined" sx={{ px: 2, borderRadius: 2 }}>
        {ANALYTICS_FILES.map(({ def, use }) => {
          const s = (sources || []).find((x) => x.key === def.feed);
          return (
            <Box key={def.feed}>
              <UploadRow def={def} statuses={statuses(def.feed)} onUploaded={reload} />
              <Typography variant="caption" color="textSecondary" component="div" sx={{ mt: -1, pb: 1 }}>
                {use}
                {s?.filename ? ` · last file: ${s.filename}` : ''}
              </Typography>
            </Box>
          );
        })}
      </Paper>
    </Box>
  );
};

export default UploadReports;
