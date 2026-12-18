-- Aviso por Telegram cada vez que se registra una factura (o boleta) nueva.
-- Corre esto UNA SOLA VEZ en Supabase → proyecto APP CALENDARIO CUENTAS →
-- SQL Editor → New query → Run. No hay que pegar ninguna clave: reutiliza la
-- dirección del bot y la clave del cron del reporte diario (ya configurado).
--
-- El grupo que recibe los avisos se elige con el secret TELEGRAM_CHAT_FACTURAS
-- del bot. Sin ese secret, el bot no manda nada (el registro sigue normal).

create or replace function public.avisar_factura_nueva()
returns trigger
language plpgsql
security definer
set search_path = public, extensions
as $$
declare
  cmd text;
  url text;
  secreto text;
begin
  select command into cmd from cron.job where jobname = 'reporte-diario-telegram' limit 1;
  url := substring(cmd from 'url\s*:=\s*''([^'']+)''');
  secreto := substring(cmd from '''cron_secret''\s*,\s*''([^'']+)''');
  if url is null or secreto is null then
    return new;
  end if;
  begin
    perform net.http_post(
      url := url,
      headers := jsonb_build_object('Content-Type', 'application/json'),
      body := jsonb_build_object('type', 'nueva_factura', 'cron_secret', secreto, 'invoice_id', new.id)
    );
  exception when others then
    null;  -- si el aviso falla, el registro de la factura NO se bloquea
  end;
  return new;
end;
$$;

revoke all on function public.avisar_factura_nueva() from public, anon, authenticated;

drop trigger if exists trg_avisar_factura_nueva on public.invoices;
create trigger trg_avisar_factura_nueva
  after insert on public.invoices
  for each row execute function public.avisar_factura_nueva();

-- Para quitarlo algún día:
--   drop trigger if exists trg_avisar_factura_nueva on public.invoices;
