-- Mahalaxmi Agro Services: server-side product saving, publishing and customer reviews.
-- Every permission check happens here in the database; the app never decides who may do what.

-- ---------------------------------------------------------------------------
-- save_product: one atomic call for the "Add / Edit product" form.
--   * needs the "products" permission (owner or staff with product rights)
--   * purchase price needs the "purchases" permission
--   * opening stock / stock edits go through change_stock, so they need the "stock" permission
--     and are written to stock history
--   * the owner's starting rating can only be set by the owner
--   * a product can only be published when it has at least one photo and a price
-- ---------------------------------------------------------------------------
create or replace function public.save_product(p jsonb)
returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  v_pid uuid; v_vid uuid; v_created boolean := false; v_variant_created boolean := false;
  v_name text; v_cat uuid; v_brand uuid; v_brand_name text;
  v_label text; v_unit text; v_mrp numeric; v_sell numeric; v_disc numeric; v_damt numeric;
  v_gst numeric; v_min numeric; v_sku text; v_barcode text; v_hsn text;
  v_cost numeric; v_qty numeric; v_cur numeric;
  v_batch text; v_mfg date; v_exp date; v_req uuid;
  v_images text[]; v_removed text[] := '{}'; v_nimg integer; v_published boolean;
  c text;
begin
  if not app_private.has_perm('products') then
    raise exception 'permission_denied: products' using errcode = '42501';
  end if;
  if p is null or jsonb_typeof(p) <> 'object' then raise exception 'invalid_input'; end if;

  v_pid := coalesce(nullif(p ->> 'product_id', '')::uuid, gen_random_uuid());
  v_vid := nullif(p ->> 'variant_id', '')::uuid;
  v_req := nullif(p ->> 'request_id', '')::uuid;

  -- ---- validate ----
  v_name := btrim(coalesce(p ->> 'name', ''));
  if char_length(v_name) not between 1 and 160 then raise exception 'name_required'; end if;
  v_cat := nullif(p ->> 'category_id', '')::uuid;
  if v_cat is null or not exists (select 1 from public.categories where id = v_cat) then
    raise exception 'category_required';
  end if;
  v_label := btrim(coalesce(p ->> 'pack_size', ''));
  if char_length(v_label) not between 1 and 60 then raise exception 'pack_size_required'; end if;
  v_unit := lower(btrim(coalesce(nullif(p ->> 'unit', ''), 'piece')));
  if v_unit <> all (array['piece','bag','bottle','packet','box','can','pouch','set','roll','kg','gram','litre','ml','metre']) then
    raise exception 'invalid_unit';
  end if;
  v_mrp := coalesce(nullif(p ->> 'mrp', '')::numeric, 0);
  v_sell := nullif(p ->> 'selling_price', '')::numeric;
  if v_sell is null then raise exception 'selling_price_required'; end if;
  if v_mrp < 0 or v_sell < 0 or v_mrp > 99999999 or v_sell > 99999999 then raise exception 'invalid_price'; end if;
  if v_mrp > 0 and v_sell > v_mrp then raise exception 'selling_above_mrp'; end if;
  v_disc := nullif(p ->> 'discount_percent', '')::numeric;
  v_damt := nullif(p ->> 'discount_amount', '')::numeric;
  if v_disc is null and v_damt is not null then
    v_disc := case when v_sell > 0 then round(v_damt / v_sell * 100, 2) else 0 end;
  end if;
  v_disc := coalesce(v_disc, 0);
  if v_disc < 0 or v_disc > 100 then raise exception 'invalid_discount'; end if;
  v_gst := coalesce(nullif(p ->> 'gst_rate', '')::numeric, 0);
  if v_gst < 0 or v_gst > 28 then raise exception 'invalid_gst'; end if;
  v_hsn := coalesce(p ->> 'hsn_code', '');
  if v_hsn !~ '^[0-9]{0,8}$' then raise exception 'invalid_hsn'; end if;
  v_min := coalesce(nullif(p ->> 'min_stock', '')::numeric, 0);
  if v_min < 0 then raise exception 'invalid_min_stock'; end if;
  v_sku := nullif(btrim(p ->> 'sku'), '');
  v_barcode := nullif(btrim(p ->> 'barcode'), '');
  v_cost := nullif(p ->> 'purchase_price', '')::numeric;
  if v_cost is not null then
    if not app_private.has_perm('purchases') then
      raise exception 'permission_denied: purchases' using errcode = '42501';
    end if;
    if v_cost < 0 then raise exception 'invalid_price'; end if;
  end if;
  v_qty := nullif(p ->> 'quantity', '')::numeric;
  if v_qty is not null and (v_qty < 0 or v_qty > 999999999) then raise exception 'invalid_quantity'; end if;
  v_batch := nullif(btrim(p ->> 'batch_no'), '');
  v_mfg := nullif(p ->> 'mfg_date', '')::date;
  v_exp := nullif(p ->> 'expiry_date', '')::date;
  if v_mfg is not null and v_exp is not null and v_mfg > v_exp then raise exception 'mfg_after_expiry'; end if;
  if v_mfg is not null and v_batch is null and v_exp is null then
    v_batch := 'MFG-' || to_char(v_mfg, 'YYMMDD');
  end if;

  if p ? 'images' and jsonb_typeof(p -> 'images') = 'array' then
    select coalesce(array_agg(t.x order by t.ord), '{}') into v_images
    from jsonb_array_elements_text(p -> 'images') with ordinality as t(x, ord);
    if cardinality(v_images) > 8 then raise exception 'too_many_images'; end if;
    if (select count(distinct x) from unnest(v_images) x) <> cardinality(v_images) then
      raise exception 'duplicate_image';
    end if;
    foreach c in array v_images loop
      if c !~ '^products/[A-Za-z0-9._-]+$' or not starts_with(c, 'products/' || v_pid::text || '-') then
        raise exception 'invalid_image_path';
      end if;
    end loop;
  end if;

  -- ---- brand (find or create, case-insensitive) ----
  v_brand_name := nullif(btrim(p ->> 'brand'), '');
  if v_brand_name is not null then
    if char_length(v_brand_name) > 100 then raise exception 'invalid_brand'; end if;
    insert into public.brands (name) values (v_brand_name) on conflict ((lower(name))) do nothing;
    select id into v_brand from public.brands where lower(name) = lower(v_brand_name);
  end if;

  -- ---- product ----
  perform 1 from public.products where id = v_pid for update;
  if not found then
    v_created := true;
    insert into public.products
      (id, category_id, brand_id, name, name_mr, name_hi, description, description_mr, description_hi,
       usage_info, subcategory, gst_rate, hsn_code, is_published, is_featured, offer_text,
       owner_rating, owner_rating_count, created_by)
    values
      (v_pid, v_cat, v_brand, v_name, left(coalesce(p ->> 'name_mr', ''), 160), left(coalesce(p ->> 'name_hi', ''), 160),
       coalesce(p ->> 'description', ''), coalesce(p ->> 'description_mr', ''), coalesce(p ->> 'description_hi', ''),
       coalesce(p ->> 'usage_info', ''), btrim(coalesce(p ->> 'subcategory', '')), v_gst, v_hsn, false,
       coalesce((p ->> 'is_featured')::boolean, false), left(coalesce(p ->> 'offer_text', ''), 200),
       nullif(p ->> 'owner_rating', '')::numeric, coalesce(nullif(p ->> 'owner_rating_count', '')::integer, 0),
       (select auth.uid()));
  else
    update public.products set
      category_id = v_cat,
      brand_id = case when p ? 'brand' then v_brand else brand_id end,
      name = v_name,
      name_mr = left(coalesce(p ->> 'name_mr', name_mr), 160),
      name_hi = left(coalesce(p ->> 'name_hi', name_hi), 160),
      description = coalesce(p ->> 'description', description),
      description_mr = coalesce(p ->> 'description_mr', description_mr),
      description_hi = coalesce(p ->> 'description_hi', description_hi),
      usage_info = coalesce(p ->> 'usage_info', usage_info),
      subcategory = btrim(coalesce(p ->> 'subcategory', subcategory)),
      gst_rate = v_gst,
      hsn_code = v_hsn,
      is_featured = coalesce((p ->> 'is_featured')::boolean, is_featured),
      offer_text = left(coalesce(p ->> 'offer_text', offer_text), 200),
      owner_rating = case when p ? 'owner_rating' then nullif(p ->> 'owner_rating', '')::numeric else owner_rating end,
      owner_rating_count = case when p ? 'owner_rating_count'
                                then coalesce(nullif(p ->> 'owner_rating_count', '')::integer, 0)
                                else owner_rating_count end
    where id = v_pid;
  end if;

  -- ---- variant (one pack size) ----
  if v_vid is null then
    select id into v_vid from public.product_variants where product_id = v_pid and label = v_label;
  end if;
  begin
    if v_vid is null then
      insert into public.product_variants
        (product_id, label, unit, sku, barcode, mrp, selling_price, discount_percent, min_stock, sort_order)
      values
        (v_pid, v_label, v_unit, v_sku, v_barcode, round(v_mrp, 2), round(v_sell, 2), round(v_disc, 2), v_min,
         coalesce((select max(sort_order) + 1 from public.product_variants where product_id = v_pid), 0))
      returning id into v_vid;
      v_variant_created := true;
    else
      update public.product_variants set
        label = v_label, unit = v_unit, sku = v_sku, barcode = v_barcode,
        mrp = round(v_mrp, 2), selling_price = round(v_sell, 2), discount_percent = round(v_disc, 2),
        min_stock = v_min, is_active = true
      where id = v_vid and product_id = v_pid;
      if not found then raise exception 'variant_not_found'; end if;
    end if;
  exception when unique_violation then
    get stacked diagnostics c = constraint_name;
    raise exception '%', case c
      when 'product_variants_sku_key' then 'duplicate_sku'
      when 'product_variants_barcode_key' then 'duplicate_barcode'
      when 'product_variants_product_id_label_key' then 'duplicate_pack_size'
      else 'duplicate_value' end;
  end;

  if v_cost is not null then
    update public.product_costs set purchase_price = round(v_cost, 2) where variant_id = v_vid;
  end if;

  -- ---- stock (always through change_stock: history, batches, permission check) ----
  if v_variant_created then
    if coalesce(v_qty, 0) > 0 then
      perform public.change_stock(v_vid, 'in', v_qty, 'Opening stock', v_req, v_batch, v_mfg, v_exp);
    elsif v_batch is not null or v_exp is not null or v_mfg is not null then
      raise exception 'quantity_required_for_batch';
    end if;
  elsif v_qty is not null and coalesce((p ->> 'adjust_stock')::boolean, false) then
    select i.quantity into v_cur from public.inventory i where i.variant_id = v_vid;
    if v_qty <> v_cur then
      perform public.change_stock(v_vid, 'set', v_qty,
        coalesce(nullif(btrim(p ->> 'stock_note'), ''), 'Edited from product form'), v_req);
    end if;
  end if;

  -- ---- photos (first one is the main photo) ----
  if v_images is not null then
    select coalesce(array_agg(i.path), '{}') into v_removed
    from public.product_images i where i.product_id = v_pid and i.path <> all (v_images);
    delete from public.product_images where product_id = v_pid and path <> all (v_images);
    insert into public.product_images (product_id, path, sort_order)
    select v_pid, t.path, t.ord::integer from unnest(v_images) with ordinality as t(path, ord)
    on conflict (path) do update set sort_order = excluded.sort_order;
  end if;

  -- ---- publish / draft ----
  if p ? 'publish' then
    v_published := coalesce((p ->> 'publish')::boolean, false);
  else
    select is_published into v_published from public.products where id = v_pid;
  end if;
  if v_published then
    select count(*) into v_nimg from public.product_images where product_id = v_pid;
    if v_nimg = 0 then raise exception 'photo_required'; end if;
    if v_sell <= 0 then raise exception 'price_required'; end if;
  end if;
  update public.products set is_published = v_published where id = v_pid and is_published is distinct from v_published;

  return jsonb_build_object(
    'product_id', v_pid, 'variant_id', v_vid, 'created', v_created, 'published', v_published,
    'final_price', round(v_sell * (1 - v_disc / 100), 2), 'removed_paths', to_jsonb(v_removed));
end $$;

revoke execute on function public.save_product(jsonb) from public, anon;
grant execute on function public.save_product(jsonb) to authenticated;

-- ---------------------------------------------------------------------------
-- set_product_published: publish / unpublish from the product list
-- ---------------------------------------------------------------------------
create or replace function public.set_product_published(p_product_id uuid, p_publish boolean)
returns void
language plpgsql security definer set search_path = '' as $$
begin
  if not app_private.has_perm('products') then
    raise exception 'permission_denied: products' using errcode = '42501';
  end if;
  perform 1 from public.products where id = p_product_id and archived_at is null for update;
  if not found then raise exception 'item_not_found'; end if;
  if p_publish then
    if not exists (select 1 from public.product_images where product_id = p_product_id) then
      raise exception 'photo_required';
    end if;
    if not exists (select 1 from public.product_variants where product_id = p_product_id and is_active and selling_price > 0) then
      raise exception 'price_required';
    end if;
  end if;
  update public.products set is_published = p_publish where id = p_product_id and is_published is distinct from p_publish;
end $$;

revoke execute on function public.set_product_published(uuid, boolean) from public, anon;
grant execute on function public.set_product_published(uuid, boolean) to authenticated;

-- ---------------------------------------------------------------------------
-- submit_review: farmers rate a product. Rating stays separate from the owner's starting rating.
--   * verified_purchase is true only for a signed-in customer whose own account bought the product
--   * one review per phone number per product, and a rate limit against spam
-- ---------------------------------------------------------------------------
create or replace function public.submit_review(
  p_product_id uuid, p_name text, p_phone text, p_rating integer, p_comment text default '')
returns uuid
language plpgsql security definer set search_path = '' as $$
declare v_phone text; v_id uuid; v_title text; v_verified boolean := false;
begin
  v_phone := regexp_replace(coalesce(p_phone, ''), '[^0-9]', '', 'g');
  if length(v_phone) = 12 and left(v_phone, 2) = '91' then v_phone := right(v_phone, 10); end if;
  if length(v_phone) = 11 and left(v_phone, 1) = '0' then v_phone := right(v_phone, 10); end if;
  if v_phone !~ '^[6-9][0-9]{9}$' then raise exception 'invalid_phone'; end if;
  if char_length(btrim(coalesce(p_name, ''))) not between 2 and 60 then raise exception 'invalid_name'; end if;
  if p_rating is null or p_rating not between 1 and 5 then raise exception 'invalid_rating'; end if;
  if char_length(coalesce(p_comment, '')) > 1000 then raise exception 'message_too_long'; end if;

  select name into v_title from public.products where id = p_product_id and is_published and archived_at is null;
  if not found then raise exception 'item_not_found'; end if;

  if exists (select 1 from public.product_review_contacts where product_id = p_product_id and phone = v_phone) then
    raise exception 'already_reviewed';
  end if;
  if (select count(*) from public.product_review_contacts where phone = v_phone and created_at > now() - interval '1 hour') >= 5
     or (select count(*) from public.product_reviews where created_at > now() - interval '1 minute') >= 30 then
    raise exception 'rate_limited';
  end if;

  if (select auth.uid()) is not null then
    v_verified := exists (
      select 1 from public.customers c
        join public.sales s on s.customer_id = c.id and s.status = 'completed'
        join public.sale_items si on si.sale_id = s.id
        join public.product_variants v on v.id = si.variant_id
      where c.user_id = (select auth.uid()) and v.product_id = p_product_id);
  end if;

  begin
    insert into public.product_reviews (product_id, reviewer_name, rating, comment, verified_purchase)
    values (p_product_id, btrim(p_name), p_rating, btrim(coalesce(p_comment, '')), v_verified)
    returning id into v_id;
    insert into public.product_review_contacts (review_id, product_id, phone) values (v_id, p_product_id, v_phone);
  exception when unique_violation then
    raise exception 'already_reviewed';
  end;

  perform app_private.notify('team', 'review', 'New review: ' || left(v_title, 120),
    p_rating::text || '/5 from ' || btrim(p_name), '/reviews');
  return v_id;
end $$;

revoke execute on function public.submit_review(uuid, text, text, integer, text) from public;
grant execute on function public.submit_review(uuid, text, text, integer, text) to anon, authenticated;
