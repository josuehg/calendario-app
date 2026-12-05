-- Control Compras — esquema de base de datos (Supabase / Postgres)
-- Ejecuta este script completo en: Supabase > tu proyecto > SQL Editor > New query > Run
--
-- Si ya tenías una base creada con una versión anterior de este archivo,
-- corre en su lugar migracion_2026-09_pins_proveedores.sql (agrega lo que falta
-- sin borrar datos).

create extension if not exists pgcrypto;

-- Sucursales (editable desde la página "Configuración" de la app).
-- pin: PIN de acceso propio de la sucursal — al entrar con él, la app la
-- identifica sola y le da acceso solo a "Registrar factura".
create table if not exists branches (
  id serial primary key,
  name text not null unique,
  pin text
);

insert into branches (name) values
  ('Sucursal 1'), ('Sucursal 2'), ('Sucursal 3'),
  ('Sucursal 4'), ('Sucursal 5'), ('Sucursal 6')
on conflict (name) do nothing;

-- Proveedores (contado o crédito, con su plazo). El administrador los
-- configura en "Configuración"; las sucursales pueden crear uno nuevo
-- desde "Registrar factura" y queda al contado hasta que se reclasifique.
create table if not exists vendors (
  id serial primary key,
  name text not null unique,
  ruc text unique,
  doc_type text not null default 'contado' check (doc_type in ('contado', 'credito')),
  term_days int,                         -- 30/45/60/75/90, null si es contado
  created_at timestamptz not null default now()
);

-- Ajustes globales de la app (una sola fila, id = 1).
create table if not exists app_settings (
  id int primary key default 1,
  track_contado boolean not null default true,
  -- Las letras no se pagan exacto en su vencimiento: hay un plazo de gracia
  -- real con el proveedor (normalmente se paga unos días después). Se usan
  -- para calcular cuándo aparece una letra en Calendario/Presupuesto (fecha
  -- de vencimiento + dias_pago_tipico) y cuándo se considera de verdad
  -- vencida (fecha de vencimiento + dias_gracia_max).
  letra_dias_pago_tipico int not null default 8,
  letra_dias_gracia_max int not null default 10,
  -- Saldo de caja inicial, configurado una sola vez en Configuración: a
  -- partir de esa fecha el saldo se actualiza solo con cada ingreso y cada
  -- pago registrado (ver utils.compute_cash_balance).
  caja_saldo_inicial numeric(12,2) not null default 0,
  caja_saldo_inicial_fecha date
);
insert into app_settings (id) values (1) on conflict (id) do nothing;

-- Ingresos (ventas/cobros) por sucursal, para calcular el saldo de caja real.
create table if not exists incomes (
  id uuid primary key default gen_random_uuid(),
  branch text not null,
  date date not null,
  amount numeric(12,2) not null check (amount >= 0),  -- 0 es válido: local cerrado ese día
  notes text,
  registered_by text,
  source text not null default 'app' check (source in ('app', 'bot')),
  created_at timestamptz not null default now()
);

-- Ingresos fijos mensuales (p. ej. comisiones del agente BCP): una plantilla
-- con monto aproximado y la ventana de días en que suele llegar, y cada mes
-- se confirma lo que llegó de verdad. Van aparte de `incomes` (ventas de los
-- locales) para no inflar los indicadores ni el promedio de venta diaria.

create table if not exists fixed_incomes (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  amount numeric(12,2) not null check (amount > 0),        -- monto aproximado
  day_from int not null check (day_from between 1 and 31), -- suele llegar desde...
  day_to int not null check (day_to between 1 and 31),     -- ...hasta (se planifica con este)
  start_month text not null,                               -- 'YYYY-MM': primer mes esperado
  active boolean not null default true,
  notes text,
  created_at timestamptz not null default now(),
  check (day_from <= day_to)
);

-- Lo que llegó de verdad cada mes. Suma al saldo de caja.
create table if not exists fixed_income_receipts (
  id uuid primary key default gen_random_uuid(),
  fixed_income_id uuid references fixed_incomes(id) on delete set null,
  name text not null,
  period text not null,                                    -- 'YYYY-MM'
  date date not null,
  amount numeric(12,2) not null check (amount >= 0),
  registered_by text,
  created_at timestamptz not null default now(),
  unique (fixed_income_id, period)
);

create index if not exists idx_fixed_income_receipts_date on fixed_income_receipts(date);

-- Mismo esquema de seguridad que el resto: solo la service key (la app) entra.
alter table fixed_incomes enable row level security;
alter table fixed_income_receipts enable row level security;


-- Escenarios guardados del Simulador de crédito: los supuestos (crédito,
-- caja, venta, compras), cuánto se cancela de cada deuda y las inversiones.
create table if not exists sim_scenarios (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  data jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

alter table sim_scenarios enable row level security;

-- Última lista numerada que el bot de Telegram le mostró a cada chat (de
-- /hoy, /manana, /atrasados o /resumen), para que /pagar <N> sepa a qué
-- factura/letra/gasto se refiere ese número.
create table if not exists bot_list_cache (
  chat_id bigint primary key,
  items jsonb not null,
  created_at timestamptz not null default now(),
  ultimo_pago jsonb  -- último /pagar de ese chat, para /deshacer
);

-- Facturas registradas por las sucursales
create table if not exists invoices (
  id uuid primary key default gen_random_uuid(),
  branch text not null,
  vendor text not null,
  invoice_number text not null,
  document_type text not null default 'Factura',   -- Factura / Boleta / Nota de compra / Otro
  doc_type text not null check (doc_type in ('contado', 'credito')),
  amount numeric(12,2) not null check (amount > 0),
  issue_date date not null,
  term_days int,                         -- 30/45/60/75/90, null si es contado
  due_date date not null,                -- vencimiento original (antes de cualquier canje)
  status text not null default 'pendiente' check (status in ('pendiente', 'canjeada', 'pagada')),
  notes text,
  paid_at date,                          -- solo cuando se paga directo, sin pasar por canje
  registered_by text,                    -- sucursal o 'Administrador' que registró
  paid_by text,                          -- quién marcó el pago
  created_at timestamptz not null default now(),
  validated boolean not null default false,  -- cruce manual contra Odoo (rol "Validador")
  validated_by text,
  validated_at date
);

-- Un canje agrupa N facturas -> M letras (muchas-a-muchas)
create table if not exists canjes (
  id uuid primary key default gen_random_uuid(),
  notes text,
  created_by text,
  created_at timestamptz not null default now()
);

create table if not exists canje_facturas (
  canje_id uuid not null references canjes(id) on delete cascade,
  invoice_id uuid not null references invoices(id) on delete cascade,
  primary key (canje_id, invoice_id)
);

-- Letras: salen de un canje (canje_id) o se registran sueltas ya programadas
-- (canje_id null, con su propio vendor/branch).
create table if not exists letras (
  id uuid primary key default gen_random_uuid(),
  canje_id uuid references canjes(id) on delete cascade,
  numero text,
  monto numeric(12,2) not null check (monto > 0),
  fecha_vencimiento date not null,
  estado text not null default 'pendiente' check (estado in ('pendiente', 'pagada')),
  fecha_pago date,
  paid_by text,
  vendor text,
  branch text,
  notes text
);

-- Categorías de gasto (lista fija editable desde Configuración)
create table if not exists expense_categories (
  id serial primary key,
  name text not null unique,
  sort_order int not null default 0
);
insert into expense_categories (name, sort_order) values
  ('Alquiler', 1), ('Servicios', 2), ('Planilla', 3), ('Impuestos', 4),
  ('Mantenimiento', 5), ('Transporte', 6), ('Otros', 99)
on conflict (name) do nothing;

-- Subcategorías dentro de una categoría (ej. "Servicios" -> Luz, Agua,
-- Internet), base para un futuro estado de resultados por rubro.
create table if not exists expense_subcategories (
  id serial primary key,
  category text not null,
  name text not null,
  sort_order int not null default 0,
  unique (category, name)
);

-- Plantillas de gasto fijo recurrente. El sistema genera una fila en
-- "expenses" por cada mes a partir de estas.
create table if not exists fixed_expenses (
  id serial primary key,
  name text not null,
  category text not null,
  subcategory text,
  branch text,                       -- null = general / oficina central
  amount numeric(12,2) not null check (amount > 0),
  pay_day int not null check (pay_day between 1 and 31),
  frequency text not null default 'mensual' check (frequency in ('mensual', 'quincenal')),
  pay_day_2 int check (pay_day_2 between 1 and 31),  -- solo si frequency = 'quincenal'
  active boolean not null default true,
  start_month date,
  end_month date,
  notes text,
  created_at timestamptz not null default now()
);

-- Deudas (capital, tasa y saldo) — separado de la cuota mensual de
-- fixed_expenses, para saber cuánto se debe de capital en total, no solo
-- cuánto se paga cada mes.
create table if not exists debts (
  id uuid primary key default gen_random_uuid(),
  creditor text not null,
  debt_type text not null default 'bancario' check (debt_type in ('bancario', 'informal')),
  fixed_expense_id int references fixed_expenses(id) on delete set null,
  principal numeric(12,2) not null check (principal > 0),
  balance numeric(12,2) not null check (balance >= 0),
  rate_pct numeric(6,3),
  rate_period text check (rate_period in ('mensual', 'anual')),
  monthly_payment numeric(12,2),
  start_date date,
  end_date date,
  notes text,
  active boolean not null default true,
  created_at timestamptz not null default now()
);

-- Gastos concretos: instancias mensuales (o quincenales) de los fijos + los variables.
create table if not exists expenses (
  id uuid primary key default gen_random_uuid(),
  kind text not null check (kind in ('fijo', 'variable')),
  fixed_expense_id int references fixed_expenses(id) on delete set null,
  period text,                       -- 'YYYY-MM' para instancias de gasto fijo
  name text not null,
  category text not null,
  subcategory text,
  branch text,
  amount numeric(12,2) not null check (amount > 0),
  due_date date not null,
  status text not null default 'pendiente' check (status in ('pendiente', 'pagado', 'omitido')),
  paid_at date,
  registered_by text,
  paid_by text,
  notes text,
  created_at timestamptz not null default now()
);

create index if not exists idx_invoices_status on invoices(status);
create index if not exists idx_invoices_due_date on invoices(due_date);
create index if not exists idx_letras_estado on letras(estado);
create index if not exists idx_letras_fecha on letras(fecha_vencimiento);
create index if not exists idx_canje_facturas_invoice on canje_facturas(invoice_id);
create unique index if not exists uq_expenses_fixed_period
  on expenses (fixed_expense_id, period) where fixed_expense_id is not null;
create index if not exists idx_expenses_status on expenses(status);
create index if not exists idx_expenses_due_date on expenses(due_date);
create index if not exists idx_incomes_date on incomes(date);
create index if not exists idx_incomes_branch on incomes(branch);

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
