\c analytics

CREATE SCHEMA IF NOT EXISTS analytics;

-- 1. Tabel Dimensi: 21 Rumah Sakit Surabaya Timur
CREATE TABLE IF NOT EXISTS analytics.dim_hospital (
    hospital_id SERIAL PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    hospital_type TEXT NOT NULL,
    hospital_class TEXT,
    area TEXT NOT NULL,
    address TEXT NOT NULL
);

INSERT INTO analytics.dim_hospital (name, hospital_type, hospital_class, area, address) VALUES
    ('RSUD Dr. Soetomo', 'RSU', 'A', 'Gubeng', 'Jl. Mayjen Prof. Dr. Moestopo No. 6'),
    ('Siloam Hospitals Surabaya', 'RSU', 'B', 'Gubeng', 'Jl. Raya Gubeng No. 70'),
    ('RS Jiwa Menur', 'RS Khusus Jiwa', 'A', 'Gubeng', 'Jl. Raya Menur No. 120'),
    ('RSIA Pura Raharja', 'RS Khusus Ibu & Anak', 'C', 'Gubeng', 'Jl. Pucang Adi No. 12'),
    ('RSIA Ferina', 'RS Khusus Ibu & Anak', 'C', 'Gubeng', 'Jl. Irian Barat No. 7'),
    ('RSUD Haji Provinsi Jawa Timur', 'RSU', 'B', 'Sukolilo', 'Jl. Manyar Kertoadi No. 13'),
    ('RS Premier Surabaya', 'RSU', 'B', 'Sukolilo', 'Jl. Nginden Intan Barat No. 9'),
    ('RS Gotong Royong', 'RSU', 'D', 'Sukolilo', 'Jl. Medokan Semampir Indah No. 97'),
    ('RS Onkologi Surabaya', 'RS Khusus Kanker', 'C', 'Sukolilo', 'Jl. Arief Rahman Hakim No. 7'),
    ('RSGM Nala Husada', 'RS Khusus Gigi & Mulut', 'B', 'Sukolilo', 'Jl. Arief Rahman Hakim No. 150'),
    ('RSIA Putri Surabaya', 'RS Khusus Ibu & Anak', 'C', 'Sukolilo', 'Jl. Arief Rahman Hakim No. 122'),
    ('RS Universitas Airlangga (RSUA)', 'RSU', 'B', 'Mulyorejo', 'Jl. Dharma Husada Permai No. 16'),
    ('RS Mitra Keluarga Kenjeran', 'RSU', 'C', 'Mulyorejo', 'Jl. Kenjeran No. 506'),
    ('RS Bedah Manyar Medical Centre', 'RS Khusus Bedah', 'B', 'Mulyorejo', 'Jl. Raya Manyar No. 9'),
    ('RSIA Kendangsari MERR', 'RS Khusus Ibu & Anak', 'C', 'Mulyorejo', 'Jl. Dr. Ir. H. Soekarno No. 2'),
    ('RS Husada Utama', 'RSU', 'B', 'Tambaksari', 'Jl. Mayjen Prof. Dr. Moestopo No. 31'),
    ('RSGM Universitas Airlangga', 'RS Khusus Gigi & Mulut', NULL, 'Tambaksari', 'Jl. Prof. Dr. Moestopo No. 47'),
    ('RS Royal Surabaya', 'RSU', 'B', 'Tenggilis Mejoyo', 'Jl. Rungkut Industri I No. 1'),
    ('RSIA Kendangsari', 'RS Khusus Ibu & Anak', 'C', 'Tenggilis Mejoyo', 'Jl. Raya Kendangsari No. 38'),
    ('RS UBAYA', 'RSU', NULL, 'Tenggilis Mejoyo', 'Jl. Raya Panjang Jiwo Permai No. 87-89'),
    ('RSUD Eka Candrarini', 'RSU', 'C', 'Rungkut', 'Jl. Medokan Asri Tengah No. 2')
ON CONFLICT (name) DO NOTHING;

-- 2. Tabel Raw Posts: ulasan mentah dari Google Maps
CREATE TABLE IF NOT EXISTS analytics.raw_posts (
    id BIGSERIAL PRIMARY KEY,
    source TEXT NOT NULL DEFAULT 'google_maps',
    source_id TEXT NOT NULL,
    hospital_name TEXT NOT NULL,
    author TEXT,
    rating INT CHECK (rating BETWEEN 1 AND 5),
    review_date DATE,
    text_raw TEXT NOT NULL,
    is_analyzed BOOLEAN NOT NULL DEFAULT FALSE,
    crawl_run_id UUID NOT NULL DEFAULT gen_random_uuid(),
    inserted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (source, source_id)
);

CREATE INDEX IF NOT EXISTS idx_raw_posts_hospital_name ON analytics.raw_posts (hospital_name);
CREATE INDEX IF NOT EXISTS idx_raw_posts_is_analyzed ON analytics.raw_posts (is_analyzed);

-- 3. Tabel Fact Sentiment: hasil analisis AI per ulasan
CREATE TABLE IF NOT EXISTS analytics.fact_sentiment (
    id BIGSERIAL PRIMARY KEY,
    post_id BIGINT NOT NULL REFERENCES analytics.raw_posts (id) ON DELETE CASCADE,
    hospital_id INT REFERENCES analytics.dim_hospital (hospital_id),
    sentiment_label TEXT NOT NULL CHECK (sentiment_label IN ('positif', 'netral', 'negatif')),
    sentiment_score NUMERIC(5, 4),
    aspect TEXT,
    summary TEXT,
    analyzed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    model_version TEXT,
    UNIQUE (post_id)
);

CREATE INDEX IF NOT EXISTS idx_fact_sentiment_label ON analytics.fact_sentiment (sentiment_label);
CREATE INDEX IF NOT EXISTS idx_fact_sentiment_aspect ON analytics.fact_sentiment (aspect);

-- 4. View Detail untuk Power BI & Export
CREATE OR REPLACE VIEW analytics.v_hospital_sentiment_detail AS
SELECT
    f.id AS fact_id,
    h.name AS nama_rumah_sakit,
    h.hospital_type AS tipe_rs,
    h.hospital_class AS kelas_rs,
    h.area AS kecamatan,
    r.rating AS rating_bintang,
    r.review_date AS tanggal_ulasan,
    r.author AS pengulas,
    r.text_raw AS ulasan_asli,
    f.sentiment_label AS label_sentimen,
    f.sentiment_score AS skor_sentimen,
    f.aspect AS kategori_aspek,
    f.summary AS ringkasan_ai,
    (f.analyzed_at AT TIME ZONE 'Asia/Jakarta') AS dianalisis_pada
FROM analytics.fact_sentiment f
JOIN analytics.raw_posts r ON r.id = f.post_id
JOIN analytics.dim_hospital h ON h.hospital_id = f.hospital_id;

-- 5. View Ringkasan per RS (LEFT JOIN; rata-rata tetap NULL bila belum ada ulasan)
CREATE OR REPLACE VIEW analytics.v_hospital_summary AS
SELECT
    h.name AS nama_rumah_sakit,
    h.hospital_type AS tipe_rs,
    h.hospital_class AS kelas_rs,
    h.area AS kecamatan,
    COUNT(f.id)::INT AS total_ulasan,
    ROUND(AVG(r.rating)::NUMERIC, 2) AS rata_rata_bintang,
    ROUND(AVG(f.sentiment_score)::NUMERIC, 4) AS rata_skor_sentimen,
    COUNT(f.id) FILTER (WHERE f.sentiment_label = 'positif')::INT AS ulasan_positif,
    COUNT(f.id) FILTER (WHERE f.sentiment_label = 'netral')::INT AS ulasan_netral,
    COUNT(f.id) FILTER (WHERE f.sentiment_label = 'negatif')::INT AS ulasan_negatif,
    COALESCE(
        ROUND(100.0 * COUNT(f.id) FILTER (WHERE f.sentiment_label = 'positif') / NULLIF(COUNT(f.id), 0), 2),
        0
    ) AS persentase_positif,
    COALESCE(
        ROUND(100.0 * COUNT(f.id) FILTER (WHERE f.sentiment_label = 'negatif') / NULLIF(COUNT(f.id), 0), 2),
        0
    ) AS persentase_negatif
FROM analytics.dim_hospital h
LEFT JOIN analytics.fact_sentiment f ON f.hospital_id = h.hospital_id
LEFT JOIN analytics.raw_posts r ON r.id = f.post_id
GROUP BY h.hospital_id, h.name, h.hospital_type, h.hospital_class, h.area;
