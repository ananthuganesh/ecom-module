/**
 * API endpoints used by admin flows. Matches backend routes and schema.
 */
const users = {
  base: "/admin/users",
  byId: (id) => `/admin/users/${id}`,
  orders: (id) => `/admin/users/${id}/orders`,
  neighbors: (id) => `/admin/users/${id}/neighbors`,
  addresses: (id) => `/admin/users/${id}/addresses`,
  address: (id, addressId) => `/admin/users/${id}/addresses/${addressId}`,
  addressDefault: (id, addressId) => `/admin/users/${id}/addresses/${addressId}/default`,
};

const products = {
  base: "/admin/products",
  byId: (id) => `/admin/products/${id}`,
  bulkUpdate: "/admin/products/bulk-update",
};

const orders = {
  base: "/admin/orders",
  counts: "/admin/orders/counts",
  stats: "/orders/stats",
  byId: (id) => `/admin/orders/${id}`,
  status: (id) => `/admin/orders/${id}/status`,
  cancel: (id) => `/admin/orders/${id}/cancel`,
  markDelivered: (id) => `/admin/orders/${id}/mark-delivered`,
  shippingAddress: (id) => `/admin/orders/${id}/shipping-address`,
  refund: (id) => `/admin/orders/${id}/refund`,
  archive: (id) => `/admin/orders/${id}/archive`,
  bulkStatus: "/admin/orders/bulk-update",
  deliveryDate: (id) => `/admin/orders/${id}/delivery-date`,
};

const categories = {
  base: "/admin/categories",
  byId: (id) => `/admin/categories/${id}`,
};

const collections = {
  base: "/admin/collections",
  byId: (id) => `/admin/collections/${id}`,
  addProducts: (id) => `/admin/collections/${id}/products`,
  removeProducts: (id) => `/admin/collections/${id}/products/remove`,
};

const productColors = {
  base: "/admin/product-colors",
};

const taxClasses = {
  base: "/admin/tax-classes",
  byId: (id) => `/admin/tax-classes/${id}`,
};

const companyProfile = {
  base: "/admin/company-profile",
};

const stock = {
  base: "/admin/stock",
  movements: "/admin/stock/movements",
  adjust: "/admin/stock/adjust",
  product: (id) => `/admin/stock/product/${id}`,
  backfill: "/admin/stock/backfill",
};

const whatsapp = {
  settings: "/admin/whatsapp/settings",
  templates: "/admin/whatsapp/templates",
  syncTemplates: "/admin/whatsapp/templates/sync",
  testSend: "/admin/whatsapp/test-send",
  campaigns: "/admin/whatsapp/campaigns",
  audiencePreview: "/admin/whatsapp/campaigns/audience-preview",
  campaign: (id) => `/admin/whatsapp/campaigns/${encodeURIComponent(id)}`,
  campaignAction: (id, action) => `/admin/whatsapp/campaigns/${encodeURIComponent(id)}/${action}`,
  messages: "/admin/whatsapp/messages",
  contactOptOut: (phone) => `/admin/whatsapp/contacts/${encodeURIComponent(phone)}/opt-out`,
  contactOptIn: (phone) => `/admin/whatsapp/contacts/${encodeURIComponent(phone)}/opt-in`,
};

export const adminEndpoints = {
  users,
  products,
  orders,
  categories,
  collections,
  productColors,
  taxClasses,
  companyProfile,
  stock,
  whatsapp,
};
