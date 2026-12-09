select a, 'x' as b, 1 from t where c = null
-- <- keyword
--        ^ string
--            ^ keyword
--                  ^ number
--                    ^ keyword
--                           ^ keyword
--                                     ^ constant.builtin
select cast(a as int), coalesce(b, true) from t
--               ^ type
--                     ^ function.call
--                                 ^ boolean
select 1 /* a note */
--       ^ comment
with a as (select 1) select * from a
--     ^ keyword
