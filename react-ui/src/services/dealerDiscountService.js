import api from './api';

// Dealer Discounts (/api/dealer-discounts/*) — Ebco only, admin only. The Outlet Master is
// uploaded through Beat Outstanding's upload (uploadBeatFeed('outlets', file)), one copy
// shared with the Outstanding page.

const data = (p) => p.then((res) => res.data);

export const getDealerDiscounts = (search) =>
  data(api.get('dealer-discounts/dealers', { params: search ? { search } : {} }));

// changes: { discount_pct?: number|null, cash_discount_pct?: number|null }
export const saveDealerDiscount = (outletId, changes) =>
  data(api.put(`dealer-discounts/dealers/${encodeURIComponent(outletId)}`, changes));

export const getSchemeDiscounts = (search) =>
  data(api.get('dealer-discounts/schemes', { params: search ? { search } : {} }));

export const uploadSchemeDiscounts = (file) => {
  const fd = new FormData();
  fd.append('file', file);
  return data(api.post('dealer-discounts/schemes/upload', fd, { headers: { 'Content-Type': 'multipart/form-data' } }));
};

// SD % set by hand per dealer and product (used instead of the product's own SD %).
export const getAllDealerSd = () => data(api.get('dealer-discounts/dealer-sd'));

// One SD % for a dealer on several products at once.
export const addDealerSd = (outletId, productCodes, sdPct) =>
  data(api.post('dealer-discounts/dealer-sd', { outlet_id: outletId, product_codes: productCodes, sd_pct: sdPct }));

// sdPct: a number, or null to remove it (the product's own SD % applies again)
export const setDealerSd = (outletId, productCode, sdPct) =>
  data(api.put('dealer-discounts/dealer-sd', { outlet_id: outletId, product_code: productCode, sd_pct: sdPct }));

// hideDiscontinued leaves out SKUs the SKU master files under the Discontinued category.
export const searchDiscountProducts = (search, { hideDiscontinued = false } = {}) =>
  data(api.get('dealer-discounts/products', { params: { search, ...(hideDiscontinued ? { hide_discontinued: 1 } : {}) } }));

// Product code meaning "all products" for a dealer's SD %.
export const ALL_PRODUCTS = '*';

// Scheme groups (SG1, ...) of PO Builder's SKU-to-scheme map, and one group's products.
export const getSchemeGroups = () => data(api.get('dealer-discounts/scheme-groups'));
export const getSchemeGroupProducts = (schemeNo) =>
  data(api.get(`dealer-discounts/scheme-groups/${encodeURIComponent(schemeNo)}/products`));

// SD % per product for every dealer on one Discount % (e.g. 44% dealers get 22%).
export const getSdRules = () => data(api.get('dealer-discounts/sd-rules'));

export const addSdRules = (productCodes, discountPct, sdPct) =>
  data(api.post('dealer-discounts/sd-rules', { product_codes: productCodes, discount_pct: discountPct, sd_pct: sdPct }));

// sdPct: a number, or null to remove it (those dealers get the scheme file's SD % again)
export const setSdRule = (productCode, discountPct, sdPct) =>
  data(api.put('dealer-discounts/sd-rules', { product_code: productCode, discount_pct: discountPct, sd_pct: sdPct }));

// Discount % per product for every dealer (e.g. 50.2%), instead of the dealer's own.
export const getProductDiscounts = () => data(api.get('dealer-discounts/product-discounts'));

export const addProductDiscounts = (productCodes, discountPct) =>
  data(api.post('dealer-discounts/product-discounts', { product_codes: productCodes, discount_pct: discountPct }));

// discountPct: a number, or null to remove it (each dealer's own Discount % again)
export const setProductDiscount = (productCode, discountPct) =>
  data(api.put('dealer-discounts/product-discounts', { product_code: productCode, discount_pct: discountPct }));

// Pack Size per product: billed only in multiples of it (whole boxes) on Upload Orders.
export const getProductMinQtys = () => data(api.get('dealer-discounts/product-min-qty'));

export const addProductMinQtys = (productCodes, minQty) =>
  data(api.post('dealer-discounts/product-min-qty', { product_codes: productCodes, min_qty: minQty }));

// minQty: a number, or null to remove it (any quantity may be billed again)
export const setProductMinQty = (productCode, minQty) =>
  data(api.put('dealer-discounts/product-min-qty', { product_code: productCode, min_qty: minQty }));
