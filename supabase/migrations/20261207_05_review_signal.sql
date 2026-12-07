-- Hiding a review makes it invisible to visitors, so Realtime (which respects row security) would
-- not tell their phones. Touch the one-row signal table in that case, like for hidden products.
drop trigger if exists reviews_signal_upd on public.product_reviews;
create trigger reviews_signal_upd after update on public.product_reviews
  for each row when (old.status is distinct from new.status)
  execute function app_private.bump_catalog_signal();
drop trigger if exists reviews_signal_del on public.product_reviews;
create trigger reviews_signal_del after delete on public.product_reviews
  for each row execute function app_private.bump_catalog_signal();
