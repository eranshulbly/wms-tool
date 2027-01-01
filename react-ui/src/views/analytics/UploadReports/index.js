import React from 'react';
import { Box, Paper, Typography } from '@material-ui/core';
import { UploadRow } from '../../dms-uploads/DmsFeedUpload';
import { UPLOAD_SECTIONS, useAnalyticsSources } from '../reportFiles';

// Analytics → Upload Reports (admin and the Ebco ops manager): every file the analytics
// reports read, and TAT Check's, uploaded in one place, in sections by where each is needed
// (UPLOAD_SECTIONS: Order Tracking, TAT Check, Analytics; a file read by several is in the first) (Master Dashboard, DSR Sale Summary, Dealer Slab Tracker list theirs, read
// only). Each row is the same upload as where the file was uploaded before (the
// Outlet Master is Dealer Payments → Outstanding's, the GRN TAT Check's, the SKU master Admin's), so
// those pages and this one always show the same last upload.

// Numbered 1, 2, 3 … down the page, across the sections.
const NUMBERED = (() => {
  let n = 0;
  return UPLOAD_SECTIONS.map((section) => ({
    ...section,
    files: section.files.map(({ def }) => {
      n += 1;
      return { def: { ...def, label: `${n}. ${def.label}` } };
    })
  }));
})();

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
        Every file the analytics reports read — Master Dashboard, DSR Sale Summary and Dealer Slab Tracker — and TAT
        Check&apos;s. Picking a file uploads it at once.
      </Typography>
      {NUMBERED.map((section) => (
        <Box key={section.title} sx={{ mb: 3 }}>
          <Typography variant="h4" sx={{ mb: 1 }}>
            {section.title}
          </Typography>
          <Paper variant="outlined" sx={{ px: 2, borderRadius: 2 }}>
            {section.files.map(({ def }) => (
              <UploadRow key={def.feed} def={def} statuses={statuses(def.feed)} onUploaded={reload} />
            ))}
          </Paper>
        </Box>
      ))}
    </Box>
  );
};

export default UploadReports;
