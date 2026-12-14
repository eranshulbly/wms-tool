// Opens the browser's print dialog for a PDF without leaving the page: the PDF is loaded
// into a hidden frame and printed from there. Where a browser will not print a PDF from a
// frame, the PDF opens in a new tab to print from instead.
const printPdf = (blob) => {
  const url = window.URL.createObjectURL(blob);
  const frame = document.createElement('iframe');
  frame.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0';
  frame.src = url;
  frame.onload = () => {
    setTimeout(() => {
      try {
        frame.contentWindow.focus();
        frame.contentWindow.print();
      } catch (e) {
        window.open(url, '_blank');
      }
    }, 300);
  };
  document.body.appendChild(frame);
  // Kept long enough for the print dialog to have read it.
  setTimeout(() => {
    frame.remove();
    window.URL.revokeObjectURL(url);
  }, 120000);
};

export default printPdf;
