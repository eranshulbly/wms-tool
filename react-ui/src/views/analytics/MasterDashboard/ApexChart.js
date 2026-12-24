import React, { useEffect, useRef } from 'react';
import ApexCharts from 'apexcharts';

// A chart drawn straight with apexcharts. Not react-apexcharts: its newer builds
// (1.9, what a fresh install gets) resolve under this app's webpack to a file that
// expects React as a global, and the page goes blank.
const ApexChart = ({ type, height, options, series }) => {
  const el = useRef(null);
  const chart = useRef(null);

  useEffect(() => {
    chart.current = new ApexCharts(el.current, { ...options, chart: { ...options.chart, type, height }, series });
    chart.current.render();
    return () => {
      chart.current.destroy();
      chart.current = null;
    };
    // Drawn once; later changes go through updateOptions below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [type, height]);

  useEffect(() => {
    if (chart.current) chart.current.updateOptions({ ...options, chart: { ...options.chart, type, height }, series });
  }, [options, series, type, height]);

  return <div ref={el} />;
};

export default ApexChart;