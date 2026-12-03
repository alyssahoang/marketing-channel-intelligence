-- Synthetic CRM hosted in Supabase Postgres and served through its REST API (PostgREST).
-- Table and column names mirror Salesforce objects and API field names, so the API responses
-- look like a Salesforce REST query: {"Id": "006...", "StageName": "Closed Won", ...}.
-- Load order respects the foreign keys: account, campaign, opportunity, lead, contact, campaign_member.

create table if not exists public.sf_account (
    "Id"                text primary key,
    "Name"              text not null,
    "BillingCountry"    text,
    "Region__c"         text,
    "Segment__c"        text,
    "NumberOfEmployees" integer,
    "Tax_ID__c"         text,
    "CreatedDate"       timestamptz not null,
    "SystemModstamp"    timestamptz not null
);

create table if not exists public.sf_campaign (
    "Id"                  text primary key,
    "Name"                text not null,
    "Type"                text,
    "Campaign_Channel__c" text,
    "UTM_Code__c"         text unique,
    "Product_Category__c" text,
    "Target_Segment__c"   text,
    "Region__c"           text,
    "StartDate"           date,
    "EndDate"             date,
    "BudgetedCost"        numeric(14, 2),
    "Status"              text,
    "SystemModstamp"      timestamptz not null
);

create table if not exists public.sf_opportunity (
    "Id"                    text primary key,
    "Opportunity_Number__c" text unique not null,
    "Name"                  text,
    "AccountId"             text not null references public.sf_account ("Id"),
    "StageName"             text not null,
    "Amount"                numeric(16, 2),
    "CurrencyIsoCode"       text not null,
    "IsClosed"              boolean not null,
    "IsWon"                 boolean not null,
    "CreatedDate"           timestamptz not null,
    "CloseDate"             date,
    "Product_Category__c"   text,
    "Contact_Lead_Id__c"    text,
    "SystemModstamp"        timestamptz not null
);

create table if not exists public.sf_lead (
    "Id"                     text primary key,
    "FirstName"              text,
    "LastName"               text,
    "Email"                  text,
    "Company"                text,
    "Matched_Account__c"     text references public.sf_account ("Id"),
    "LeadSource"             text,
    "Status"                 text,
    "Qualified_Date__c"      date,
    "IsConverted"            boolean not null default false,
    "ConvertedDate"          date,
    "ConvertedAccountId"     text references public.sf_account ("Id"),
    "ConvertedContactId"     text,
    "ConvertedOpportunityId" text references public.sf_opportunity ("Id"),
    "CreatedDate"            timestamptz not null,
    "SystemModstamp"         timestamptz not null
);

create table if not exists public.sf_contact (
    "Id"             text primary key,
    "AccountId"      text references public.sf_account ("Id"),
    "FirstName"      text,
    "LastName"       text,
    "Email"          text,
    "CreatedDate"    timestamptz not null,
    "SystemModstamp" timestamptz not null
);

create table if not exists public.sf_campaign_member (
    "Id"                 text primary key,
    "CampaignId"         text not null references public.sf_campaign ("Id"),
    "LeadId"             text not null references public.sf_lead ("Id"),
    "Status"             text,
    "HasResponded"       boolean,
    "FirstRespondedDate" date,
    "CreatedDate"        timestamptz not null,
    "SystemModstamp"     timestamptz not null
);

-- Incremental pulls filter and order on SystemModstamp, then Id; index both.
create index if not exists sf_account_modstamp         on public.sf_account ("SystemModstamp", "Id");
create index if not exists sf_campaign_modstamp        on public.sf_campaign ("SystemModstamp", "Id");
create index if not exists sf_opportunity_modstamp     on public.sf_opportunity ("SystemModstamp", "Id");
create index if not exists sf_lead_modstamp            on public.sf_lead ("SystemModstamp", "Id");
create index if not exists sf_contact_modstamp         on public.sf_contact ("SystemModstamp", "Id");
create index if not exists sf_campaign_member_modstamp on public.sf_campaign_member ("SystemModstamp", "Id");

-- An update that changes a row stamps it, as Salesforce does, so the record reaches the next
-- incremental pull. Re-sending an identical row (an idempotent reload) leaves the stamp alone.
create or replace function public.touch_system_modstamp() returns trigger
language plpgsql set search_path = '' as $$
begin
    if new is distinct from old and new."SystemModstamp" is not distinct from old."SystemModstamp" then
        new."SystemModstamp" := now();
    end if;
    return new;
end;
$$;

do $$
declare t text;
begin
    foreach t in array array['sf_account', 'sf_campaign', 'sf_opportunity', 'sf_lead', 'sf_contact', 'sf_campaign_member']
    loop
        execute format('drop trigger if exists %I on public.%I', t || '_modstamp', t);
        execute format('create trigger %I before update on public.%I for each row execute function public.touch_system_modstamp()',
                       t || '_modstamp', t);
        -- Row level security: API consumers holding the publishable key may read, never write.
        -- The loader writes with the secret key, which bypasses RLS and never leaves the loading machine.
        execute format('alter table public.%I enable row level security', t);
        execute format('drop policy if exists %I on public.%I', t || '_read', t);
        execute format('create policy %I on public.%I for select to anon, authenticated using (true)', t || '_read', t);
        -- Newer Supabase projects grant API roles nothing on tables created in SQL; grant least privilege.
        execute format('grant select on public.%I to anon, authenticated', t);
        execute format('grant select, insert, update on public.%I to service_role', t);
    end loop;
end;
$$;
