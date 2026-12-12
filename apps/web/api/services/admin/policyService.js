import api from "../../axios/client";

const path = (slug) => `/admin/policies/${encodeURIComponent(slug)}`;

/** Settings → Policies: built-in pages (privacy, terms, returns) plus added pages. */
export const adminPolicyService = {
  /** Every page, drafts included, without content. */
  list: async () => {
    const response = await api.get(`/admin/policies`);
    return response.data?.pages || [];
  },

  get: async (slug) => {
    const response = await api.get(path(slug));
    return response.data;
  },

  /** { title, body, slug?, metaDescription?, showInFooter?, published? } */
  create: async (data) => {
    const response = await api.post(`/admin/policies`, data);
    return response.data;
  },

  /** Partial update; `slug` renames an added page (built-in pages keep theirs). */
  update: async (slug, data) => {
    const response = await api.put(path(slug), data);
    return response.data;
  },

  /** Deletes an added page; for a built-in page, resets it to the default. */
  remove: async (slug) => {
    const response = await api.delete(path(slug));
    return response.data;
  },
};
