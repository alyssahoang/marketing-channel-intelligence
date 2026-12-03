-- Run once if the tables were created before crm_schema.sql carried these grants.
-- Readers (publishable key) may only select; the loader (secret key) may insert and update, never delete.
grant select on public.sf_account, public.sf_campaign, public.sf_opportunity,
                public.sf_lead, public.sf_contact, public.sf_campaign_member
    to anon, authenticated;
grant select, insert, update on public.sf_account, public.sf_campaign, public.sf_opportunity,
                                public.sf_lead, public.sf_contact, public.sf_campaign_member
    to service_role;
