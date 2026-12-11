-- Biomark v2 demo alignment
-- Run in the application Supabase SQL editor before starting the v2 backend.
-- Keeps v1 columns for compatibility but adds the v2 contract used by the app.

begin;

create extension if not exists postgis;
create extension if not exists pgcrypto;

alter table public.perfiles add column if not exists nombre_visible text;
update public.perfiles set nombre_visible = coalesce(nombre_visible, nombre_completo)
where nombre_visible is null;

alter table public.sesiones_chat add column if not exists creado_en timestamptz;
alter table public.sesiones_chat add column if not exists cerrada_en timestamptz;
alter table public.sesiones_chat add column if not exists titulo text;
update public.sesiones_chat
set creado_en = coalesce(creado_en, fecha_inicio, now()),
    cerrada_en = coalesce(cerrada_en, fecha_fin)
where creado_en is null or (cerrada_en is null and fecha_fin is not null);
alter table public.sesiones_chat alter column creado_en set not null;
alter table public.sesiones_chat alter column creado_en set default now();

alter table public.mensajes_chat add column if not exists sesion_id uuid;
alter table public.mensajes_chat add column if not exists usuario_id uuid;
alter table public.mensajes_chat add column if not exists rol text;
alter table public.mensajes_chat add column if not exists contenido text;
alter table public.mensajes_chat add column if not exists creado_en timestamptz;
update public.mensajes_chat
set sesion_id = coalesce(sesion_id, sesion_chat_id),
    usuario_id = coalesce(usuario_id, (select usuario_id from public.sesiones_chat s where s.id = mensajes_chat.sesion_chat_id)),
    rol = coalesce(rol, case when lower(emisor::text) in ('asistente', 'assistant') then 'assistant' else 'user' end),
    contenido = coalesce(contenido, mensaje),
    creado_en = coalesce(creado_en, fecha_creacion, now())
where sesion_id is null or usuario_id is null or rol is null or contenido is null or creado_en is null;
do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conname = 'mensajes_chat_sesion_id_fkey'
      and conrelid = 'public.mensajes_chat'::regclass
  ) then
    alter table public.mensajes_chat
      add constraint mensajes_chat_sesion_id_fkey
      foreign key (sesion_id) references public.sesiones_chat(id);
  end;
end $$;
alter table public.mensajes_chat alter column sesion_id set not null;
alter table public.mensajes_chat alter column usuario_id set not null;
alter table public.mensajes_chat alter column rol set not null;
alter table public.mensajes_chat alter column contenido set not null;
alter table public.mensajes_chat alter column creado_en set not null;
alter table public.mensajes_chat alter column creado_en set default now();

alter table public.centros_salud add column if not exists tipo text;
alter table public.centros_salud add column if not exists nivel_atencion integer;
alter table public.centros_salud add column if not exists especialidades_norm jsonb;
alter table public.centros_salud add column if not exists verificado boolean;
alter table public.centros_salud add column if not exists ubicacion geography;
update public.centros_salud
set tipo = coalesce(tipo, tipo_unidad, 'Centro de salud'),
    nivel_atencion = coalesce(nivel_atencion, 1),
    especialidades_norm = coalesce(especialidades_norm, '[]'::jsonb),
    verificado = coalesce(verificado, coordenadas_verificadas, true)
where tipo is null or nivel_atencion is null or especialidades_norm is null or verificado is null;
alter table public.centros_salud alter column tipo set not null;
alter table public.centros_salud alter column nivel_atencion set not null;
alter table public.centros_salud alter column especialidades_norm set not null;
alter table public.centros_salud alter column verificado set not null;
alter table public.centros_salud alter column verificado set default false;

create table if not exists public.consentimientos (
  id uuid primary key default gen_random_uuid(),
  usuario_id uuid not null,
  finalidad text not null check (finalidad in ('orientacion','ubicacion','piloto')),
  version text not null,
  aceptado boolean not null,
  registrado_en timestamptz not null default now(),
  foreign key (usuario_id) references auth.users(id)
);

create table if not exists public.contextos_medicos (
  usuario_id uuid primary key references auth.users(id),
  fecha_nacimiento date,
  alergias text,
  medicamentos text,
  antecedentes text,
  embarazo text check (embarazo in ('si','no','desconocido','no_aplica')),
  actualizado_en timestamptz not null default now()
);

create table if not exists public.archivos_chat (
  id uuid primary key default gen_random_uuid(),
  usuario_id uuid not null references auth.users(id),
  sesion_id uuid not null references public.sesiones_chat(id),
  mensaje_id uuid references public.mensajes_chat(id),
  objeto text not null unique,
  tipo text not null check (tipo in ('imagen','audio')),
  mime text not null,
  bytes bigint not null check (bytes between 1 and 10485760),
  estado text not null default 'pendiente' check (estado in ('pendiente','disponible','rechazado','eliminado')),
  creado_en timestamptz not null default now()
);

create table if not exists public.ejecuciones_ia (
  id uuid primary key default gen_random_uuid(),
  usuario_id uuid not null references auth.users(id),
  sesion_id uuid not null references public.sesiones_chat(id),
  mensaje_id uuid not null references public.mensajes_chat(id),
  respuesta_id uuid references public.mensajes_chat(id),
  modelo_id uuid,
  solicitud_id uuid not null,
  estado text not null default 'pendiente' check (estado in ('pendiente','procesando','completada','fallida','bloqueada')),
  codigo_error text,
  latencia_ms integer check (latencia_ms >= 0),
  creado_en timestamptz not null default now(),
  finalizado_en timestamptz
);

create table if not exists public.evaluaciones_orientacion (
  id uuid primary key default gen_random_uuid(),
  ejecucion_id uuid not null unique references public.ejecuciones_ia(id),
  usuario_id uuid not null references auth.users(id),
  urgencia text not null check (urgencia in ('inmediata','urgente','programada','autocuidado','informacion_insuficiente')),
  informacion_insuficiente boolean not null default false,
  creado_en timestamptz not null default now()
);

create table if not exists public.recomendaciones_establecimientos (
  evaluacion_id uuid not null references public.evaluaciones_orientacion(id),
  usuario_id uuid not null references auth.users(id),
  centro_id uuid not null references public.centros_salud(id),
  distancia_m double precision check (distancia_m >= 0),
  creado_en timestamptz not null default now(),
  primary key (evaluacion_id, centro_id)
);

-- Keep auth profile rows synchronized after registration.
create or replace function public.ensure_profile_from_auth()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
begin
  insert into public.perfiles (usuario_id, nombre_visible)
  values (new.id, coalesce(new.raw_user_meta_data->>'full_name', split_part(new.email, '@', 1)))
  on conflict (usuario_id) do nothing;
  return new;
end;
$$;

drop trigger if exists ensure_profile_from_auth on auth.users;
create trigger ensure_profile_from_auth
after insert on auth.users
for each row execute function public.ensure_profile_from_auth();

commit;
