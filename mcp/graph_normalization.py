from __future__ import annotations

from typing import Any, Callable

from postgres_tools import _readonly


_ALIAS_NORM="lower(regexp_replace(btrim(alias),'[[:space:]]+',' ','g'))"
_NAME_NORM="lower(regexp_replace(btrim(canonical_name),'[[:space:]]+',' ','g'))"


def run(args:dict[str,Any],connect:Callable[[],Any])->dict[str,Any]:
    dry_run=bool(args.get("dry_run",True))
    with connect() as connection:
        with connection.cursor() as cursor:
            if dry_run: cursor.execute("SET TRANSACTION READ ONLY")
            cursor.execute("SELECT count(*) FROM public.graph_entity_aliases WHERE alias<>regexp_replace(btrim(alias),'[[:space:]]+',' ','g') OR canonical_name<>regexp_replace(btrim(canonical_name),'[[:space:]]+',' ','g') OR entity_type<>regexp_replace(lower(regexp_replace(btrim(entity_type),'[[:space:]-]+','_','g')),'_+','_','g')")
            alias_normalizations=int(cursor.fetchone()[0])
            cursor.execute(f"SELECT coalesce(sum(n-1),0) FROM (SELECT count(*) n FROM public.graph_entity_aliases GROUP BY chunk_id,{_ALIAS_NORM} HAVING count(*)>1) duplicates")
            duplicate_alias_rows=int(cursor.fetchone()[0])
            cursor.execute("SELECT count(*) FROM (SELECT tenant_id,lower(regexp_replace(btrim(canonical_name),'[[:space:]]+',' ','g')) normalized FROM public.graph_entity_aliases GROUP BY tenant_id,normalized HAVING count(DISTINCT canonical_name)>1) merged")
            canonical_merge_groups=int(cursor.fetchone()[0])
            cursor.execute("""WITH canonical_map AS (
                            SELECT tenant_id,lower(regexp_replace(btrim(canonical_name),'[[:space:]]+',' ','g')) normalized,
                                   min(regexp_replace(btrim(canonical_name),'[[:space:]]+',' ','g') COLLATE \"C\") canonical
                            FROM public.graph_entity_aliases GROUP BY tenant_id,normalized
                        ) SELECT count(*) FROM public.graph_assertions a WHERE subject<>regexp_replace(btrim(subject),'[[:space:]]+',' ','g')
                            OR object<>regexp_replace(btrim(object),'[[:space:]]+',' ','g')
                            OR predicate<>regexp_replace(lower(regexp_replace(btrim(predicate),'[[:space:]-]+','_','g')),'_+','_','g')
                            OR EXISTS(SELECT 1 FROM canonical_map m WHERE m.tenant_id=a.tenant_id AND m.normalized=lower(regexp_replace(btrim(a.subject),'[[:space:]]+',' ','g')) AND a.subject<>m.canonical)
                            OR EXISTS(SELECT 1 FROM canonical_map m WHERE m.tenant_id=a.tenant_id AND m.normalized=lower(regexp_replace(btrim(a.object),'[[:space:]]+',' ','g')) AND a.object<>m.canonical)""")
            assertions_normalized=int(cursor.fetchone()[0])
            changed={"duplicate_alias_rows_removed":0,"alias_rows_normalized":0,"assertion_rows_normalized":0}
            if not dry_run:
                cursor.execute(f"""WITH ranked AS (
                                SELECT ctid,row_number() OVER (PARTITION BY chunk_id,{_ALIAS_NORM}
                                  ORDER BY (lower(btrim(alias))=lower(btrim(canonical_name))) DESC,canonical_name COLLATE \"C\",alias COLLATE \"C\") AS ordinal
                                FROM public.graph_entity_aliases
                            ) DELETE FROM public.graph_entity_aliases a USING ranked r WHERE a.ctid=r.ctid AND r.ordinal>1""")
                changed["duplicate_alias_rows_removed"]=cursor.rowcount
                cursor.execute(f"""WITH canonical_map AS (
                                SELECT tenant_id,lower(regexp_replace(btrim(canonical_name),'[[:space:]]+',' ','g')) normalized,
                                       min(regexp_replace(btrim(canonical_name),'[[:space:]]+',' ','g') COLLATE \"C\") canonical
                                FROM public.graph_entity_aliases GROUP BY tenant_id,normalized
                            ) UPDATE public.graph_entity_aliases a
                            SET alias=regexp_replace(btrim(a.alias),'[[:space:]]+',' ','g'),canonical_name=m.canonical,
                                entity_type=regexp_replace(lower(regexp_replace(btrim(a.entity_type),'[[:space:]-]+','_','g')),'_+','_','g')
                            FROM canonical_map m
                            WHERE m.tenant_id=a.tenant_id AND m.normalized=lower(regexp_replace(btrim(a.canonical_name),'[[:space:]]+',' ','g'))
                              AND (a.alias<>regexp_replace(btrim(a.alias),'[[:space:]]+',' ','g') OR a.canonical_name<>m.canonical OR
                                   a.entity_type<>regexp_replace(lower(regexp_replace(btrim(a.entity_type),'[[:space:]-]+','_','g')),'_+','_','g'))""")
                changed["alias_rows_normalized"]=cursor.rowcount
                cursor.execute("""WITH canonical_map AS (
                                SELECT tenant_id,lower(regexp_replace(btrim(canonical_name),'[[:space:]]+',' ','g')) normalized,
                                       min(regexp_replace(btrim(canonical_name),'[[:space:]]+',' ','g') COLLATE \"C\") canonical
                                FROM public.graph_entity_aliases GROUP BY tenant_id,normalized
                            ) UPDATE public.graph_assertions a
                            SET subject=coalesce((SELECT m.canonical FROM canonical_map m WHERE m.tenant_id=a.tenant_id AND m.normalized=lower(regexp_replace(btrim(a.subject),'[[:space:]]+',' ','g'))),
                                                 regexp_replace(btrim(a.subject),'[[:space:]]+',' ','g')),
                                object=coalesce((SELECT m.canonical FROM canonical_map m WHERE m.tenant_id=a.tenant_id AND m.normalized=lower(regexp_replace(btrim(a.object),'[[:space:]]+',' ','g'))),
                                                regexp_replace(btrim(a.object),'[[:space:]]+',' ','g')),
                                predicate=regexp_replace(lower(regexp_replace(btrim(a.predicate),'[[:space:]-]+','_','g')),'_+','_','g')
                            WHERE a.subject<>regexp_replace(btrim(a.subject),'[[:space:]]+',' ','g')
                               OR a.object<>regexp_replace(btrim(a.object),'[[:space:]]+',' ','g')
                               OR a.predicate<>regexp_replace(lower(regexp_replace(btrim(a.predicate),'[[:space:]-]+','_','g')),'_+','_','g')
                               OR EXISTS(SELECT 1 FROM canonical_map m WHERE m.tenant_id=a.tenant_id AND m.normalized=lower(regexp_replace(btrim(a.subject),'[[:space:]]+',' ','g')) AND a.subject<>m.canonical)
                               OR EXISTS(SELECT 1 FROM canonical_map m WHERE m.tenant_id=a.tenant_id AND m.normalized=lower(regexp_replace(btrim(a.object),'[[:space:]]+',' ','g')) AND a.object<>m.canonical)""")
                changed["assertion_rows_normalized"]=cursor.rowcount
    return {"dry_run":dry_run,"planned":{"alias_rows_normalized":alias_normalizations,
            "duplicate_alias_rows_removed":duplicate_alias_rows,"canonical_merge_groups":canonical_merge_groups,
            "assertion_rows_normalized":assertions_normalized},"changed":changed,
            "age_projection_updated":False,
            "note":"Normalization trims and collapses whitespace, normalizes predicate/entity-type casing and separators, and merges case/whitespace-only canonical-name variants. AGE graph projections are not updated by this relational-table operation."}
