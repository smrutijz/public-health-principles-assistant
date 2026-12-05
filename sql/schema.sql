-- Run once in the Supabase SQL editor.
create extension if not exists vector;

create table if not exists ph_documents (
    id          uuid primary key default gen_random_uuid(),
    filename    text not null,
    sha256      text not null unique,          -- dedup key: hash of file bytes
    pages       int,
    status      text not null default 'processing'
                check (status in ('processing', 'done', 'failed')),
    ingested_at timestamptz not null default now()
);

create table if not exists ph_chunks (
    id          bigint generated always as identity primary key,
    document_id uuid not null references ph_documents(id) on delete cascade,
    chunk_id    text not null,                 -- human-readable id, e.g. "ch1_air_03"
    content     text not null,
    page_start  int,
    page_end    int,
    chapter     text,
    section     text,
    embedding   vector(1536) not null,         -- text-embedding-3-small
    fts         tsvector generated always as (to_tsvector('english', content)) stored,
    unique (document_id, chunk_id)
);

create index if not exists ph_chunks_embedding_idx on ph_chunks using hnsw (embedding vector_cosine_ops);
create index if not exists ph_chunks_fts_idx       on ph_chunks using gin (fts);

-- Hybrid search: dense + lexical rankings fused with Reciprocal Rank Fusion.
create or replace function ph_hybrid_search(
    query_text      text,
    query_embedding vector(1536),
    match_count     int default 10,
    rrf_k           int default 60
)
returns table (
    id bigint, document_id uuid, chunk_id text, content text,
    page_start int, page_end int, chapter text, section text, score float
)
language sql stable as $$
    with semantic as (
        select c.id, row_number() over (order by c.embedding <=> query_embedding) as rank
        from ph_chunks c
        order by c.embedding <=> query_embedding
        limit match_count * 4
    ),
    lexical as (
        -- OR the terms (plainto gives AND, too strict for natural-language questions)
        select c.id, row_number() over (order by ts_rank_cd(c.fts, q.tsq) desc) as rank
        from ph_chunks c,
             lateral (select replace(plainto_tsquery('english', query_text)::text, '&', '|')::tsquery as tsq) q
        where c.fts @@ q.tsq
        order by ts_rank_cd(c.fts, q.tsq) desc
        limit match_count * 4
    )
    select c.id, c.document_id, c.chunk_id, c.content, c.page_start, c.page_end,
           c.chapter, c.section,
           (coalesce(1.0 / (rrf_k + s.rank), 0) + coalesce(1.0 / (rrf_k + l.rank), 0))::float as score
    from semantic s
    full outer join lexical l on s.id = l.id
    join ph_chunks c on c.id = coalesce(s.id, l.id)
    order by score desc
    limit match_count;
$$;
