// User/customer-facing services
export {
  authService,
  productService,
  collectionService,
  orderService,
  paymentService,
  shippingService,
  couponService,
  reelsService,
  contactService,
  returnService,
  reviewService,
  trackingService,
} from "./user/index.js";

// Admin services
export {
  adminUserService,
  adminProductService,
  adminOrderService,
  adminCategoryService,
  adminCollectionService,
  adminProductColorService,
  adminShippingService,
  abandonedCheckoutService,
  adminCouponService,
  adminTaxClassService,
  adminCompanyProfileService,
  adminStockService,
  adminErpService,
  adminSettingsService,
  adminMediaService,
  adminReturnsService,
  adminReviewsService,
  adminStoreThemeService,
  adminWhatsappService,
} from "./admin/index.js";
