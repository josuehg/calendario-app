-- Estrategia comercial: campañas, capacitaciones, bitácora y metas.
-- Ejecutar una vez en Supabase > SQL Editor. Solo crea tablas nuevas.

create table if not exists campaigns (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  campaign_type text not null default 'Comercial',
  start_date date not null,
  end_date date not null check (end_date >= start_date),
  status text not null default 'planificada'
    check (status in ('planificada', 'preparacion', 'ejecucion', 'finalizada', 'cancelada')),
  branches jsonb not null default '[]'::jsonb,   -- vacío = todas las sucursales
  owner text,
  objective text,
  mechanic text,
  products text,
  budget numeric(12,2) not null default 0,
  actual_cost numeric(12,2),
  sales_target numeric(12,2) not null default 0,
  actual_sales numeric(12,2),
  tasks jsonb not null default '[]'::jsonb,      -- [{task, due, done}]
  promotions jsonb not null default '[]'::jsonb, -- [{type, detail, products, slow}]
  created_at timestamptz not null default now()
);

create table if not exists trainings (
  id uuid primary key default gen_random_uuid(),
  topic text not null,
  category text not null,
  date date not null,
  hours numeric(5,2) not null default 1 check (hours > 0),
  mode text not null default 'Presencial',
  trainer text,
  audience text,
  branches jsonb not null default '[]'::jsonb,
  status text not null default 'programada'
    check (status in ('programada', 'realizada', 'reprogramada', 'cancelada')),
  campaign_id uuid references campaigns(id) on delete set null,
  objective text,
  invited int not null default 0,
  attended int,
  passed int,
  avg_score numeric(4,2) check (avg_score between 0 and 20),
  created_at timestamptz not null default now()
);

-- Bitácora común. ref_id apunta a la campaña o capacitación (null = general);
-- sin llave foránea para que el historial sobreviva si se borra el origen.
create table if not exists strategy_log (
  id uuid primary key default gen_random_uuid(),
  area text not null check (area in ('campanas', 'capacitaciones')),
  ref_id uuid,
  ref_name text,
  entry_date date not null,
  branch text,
  author text,
  entry_type text not null default 'nota',
  detail text not null,
  follow_up boolean not null default false,      -- queda pendiente de seguimiento
  created_at timestamptz not null default now()
);

create table if not exists strategy_goals (
  id uuid primary key default gen_random_uuid(),
  year int not null,
  area text not null check (area in ('campanas', 'capacitaciones')),
  name text not null,
  indicator text not null default 'manual',
  unit text,
  target numeric(14,2) not null default 0,
  manual_value numeric(14,2),
  lower_is_better boolean not null default false,
  created_at timestamptz not null default now()
);

create index if not exists idx_campaigns_start on campaigns(start_date);
create index if not exists idx_trainings_date on trainings(date);
create index if not exists idx_strategy_log_date on strategy_log(entry_date);

-- La app usa la service key (que ignora RLS); esto cierra el acceso público.
alter table campaigns enable row level security;
alter table trainings enable row level security;
alter table strategy_log enable row level security;
alter table strategy_goals enable row level security;
