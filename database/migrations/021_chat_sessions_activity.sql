begin;

create or replace function public.listar_sesiones_chat_usuario(p_usuario_id uuid)
returns table (
  id uuid,
  titulo text,
  creado_en timestamptz,
  cerrada_en timestamptz,
  actualizado_en timestamptz,
  ultimo_mensaje_en timestamptz,
  ultimo_mensaje text,
  tiene_mensajes boolean
)
language sql
stable
security invoker
as $$
  select
    s.id,
    s.titulo,
    s.creado_en,
    s.cerrada_en,
    coalesce(max(m.creado_en), s.creado_en) as actualizado_en,
    max(m.creado_en) as ultimo_mensaje_en,
    (
      select m2.contenido
      from public.mensajes_chat m2
      where m2.sesion_id = s.id
      order by m2.creado_en desc
      limit 1
    ) as ultimo_mensaje,
    count(m.id) > 0 as tiene_mensajes
  from public.sesiones_chat s
  left join public.mensajes_chat m on m.sesion_id = s.id
  where s.usuario_id = p_usuario_id
  group by s.id, s.titulo, s.creado_en, s.cerrada_en
  order by coalesce(max(m.creado_en), s.creado_en) desc;
$$;

grant execute on function public.listar_sesiones_chat_usuario(uuid) to authenticated, service_role;

commit;
