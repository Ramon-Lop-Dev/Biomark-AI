begin;

alter table public.contextos_medicos
  add column if not exists sexo text,
  add column if not exists peso numeric(5,2),
  add column if not exists altura numeric(5,2),
  add column if not exists fuma text,
  add column if not exists alcohol text,
  add column if not exists actividad_fisica text,
  add column if not exists entrevista_completada boolean not null default false,
  add column if not exists historial jsonb not null default '[]'::jsonb,
  add column if not exists vacunas jsonb not null default '[]'::jsonb,
  add column if not exists sintomas jsonb not null default '[]'::jsonb,
  add column if not exists seguimiento jsonb not null default '[]'::jsonb;

do $$
declare
  tipo_alergias text;
  tipo_medicamentos text;
  tipo_antecedentes text;
begin
  select data_type into tipo_alergias
  from information_schema.columns
  where table_schema = 'public'
    and table_name = 'contextos_medicos'
    and column_name = 'alergias';

  if tipo_alergias <> 'jsonb' then
    alter table public.contextos_medicos
      rename column alergias to alergias_legacy_text;

    alter table public.contextos_medicos
      add column alergias jsonb not null default '[]'::jsonb;

    update public.contextos_medicos
    set alergias = case
      when alergias_legacy_text is null
        or btrim(alergias_legacy_text) = ''
        then '[]'::jsonb
      else jsonb_build_array(jsonb_build_object(
          'alergeno', btrim(alergias_legacy_text),
          'severidad', 'NO_ESPECIFICADA'
        ))
    end;

    alter table public.contextos_medicos drop column alergias_legacy_text;
  end if;

  select data_type into tipo_medicamentos
  from information_schema.columns
  where table_schema = 'public'
    and table_name = 'contextos_medicos'
    and column_name = 'medicamentos';

  if tipo_medicamentos <> 'jsonb' then
    alter table public.contextos_medicos
      rename column medicamentos to medicamentos_legacy_text;

    alter table public.contextos_medicos
      add column medicamentos jsonb not null default '[]'::jsonb;

    update public.contextos_medicos
    set medicamentos = case
      when medicamentos_legacy_text is null
        or btrim(medicamentos_legacy_text) = ''
        then '[]'::jsonb
      else jsonb_build_array(jsonb_build_object(
          'nombre_medicamento', btrim(medicamentos_legacy_text)
        ))
    end;

    alter table public.contextos_medicos drop column medicamentos_legacy_text;
  end if;

  select data_type into tipo_antecedentes
  from information_schema.columns
  where table_schema = 'public'
    and table_name = 'contextos_medicos'
    and column_name = 'antecedentes';

  if tipo_antecedentes <> 'jsonb' then
    alter table public.contextos_medicos
      rename column antecedentes to antecedentes_legacy_text;

    alter table public.contextos_medicos
      add column antecedentes jsonb not null default '[]'::jsonb;

    update public.contextos_medicos
    set antecedentes = case
      when antecedentes_legacy_text is null
        or btrim(antecedentes_legacy_text) = ''
        then '[]'::jsonb
      else jsonb_build_array(jsonb_build_object(
          'nombre_condicion', btrim(antecedentes_legacy_text)
        ))
    end;

    alter table public.contextos_medicos drop column antecedentes_legacy_text;
  end if;
end $$;

alter table public.contextos_medicos
  alter column alergias set default '[]'::jsonb,
  alter column medicamentos set default '[]'::jsonb,
  alter column antecedentes set default '[]'::jsonb,
  alter column historial set default '[]'::jsonb,
  alter column vacunas set default '[]'::jsonb,
  alter column sintomas set default '[]'::jsonb,
  alter column seguimiento set default '[]'::jsonb;

alter table public.contextos_medicos enable row level security;

drop policy if exists contextos_medicos_propios on public.contextos_medicos;
create policy contextos_medicos_propios
  on public.contextos_medicos
  for all
  to authenticated
  using (usuario_id = auth.uid())
  with check (usuario_id = auth.uid());

create index if not exists idx_contextos_medicos_actualizado
  on public.contextos_medicos(usuario_id, actualizado_en desc);

commit;
