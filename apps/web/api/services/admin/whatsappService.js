import client from "../../axios/client.js";
import { adminEndpoints } from "../../endpoints/admin.js";

const ep = adminEndpoints.whatsapp;

/** WhatsApp Cloud API admin: connection, templates, campaigns, message log. */
export const adminWhatsappService = {
  getSettings: async () => (await client.get(ep.settings)).data,

  /** prefs: { enabled, abandoned: {...}, orders: { CONFIRMED: {...}, ... } } */
  saveSettings: async (prefs) => (await client.put(ep.settings, prefs)).data,

  getTemplates: async () => (await client.get(ep.templates)).data,

  syncTemplates: async () => (await client.post(ep.syncTemplates)).data,

  /** { phone, templateName, language, params, headerMediaUrl, buttonParam } */
  testSend: async (body) => (await client.post(ep.testSend, body)).data,

  listCampaigns: async ({ page = 1, limit = 50 } = {}) =>
    (await client.get(ep.campaigns, { params: { page, limit } })).data,

  getCampaign: async (id) => (await client.get(ep.campaign(id))).data,

  createCampaign: async (body) => (await client.post(ep.campaigns, body)).data,

  updateCampaign: async (id, body) => (await client.put(ep.campaign(id), body)).data,

  deleteCampaign: async (id) => (await client.delete(ep.campaign(id))).data,

  previewAudience: async (audience) => (await client.post(ep.audiencePreview, { audience })).data,

  sendCampaign: async (id) => (await client.post(ep.campaignAction(id, "send"))).data,

  /** scheduledAt: ISO string (UTC) */
  scheduleCampaign: async (id, scheduledAt) =>
    (await client.post(ep.campaignAction(id, "schedule"), { scheduledAt })).data,

  cancelCampaign: async (id) => (await client.post(ep.campaignAction(id, "cancel"))).data,

  /** filters: { page, limit, kind, direction, status, phone, campaignId } */
  listMessages: async (filters = {}) => {
    const params = Object.fromEntries(
      Object.entries(filters).filter(([, v]) => v !== undefined && v !== null && v !== "")
    );
    return (await client.get(ep.messages, { params })).data;
  },

  optOut: async (phone) => (await client.post(ep.contactOptOut(phone))).data,

  optIn: async (phone) => (await client.post(ep.contactOptIn(phone))).data,
};
