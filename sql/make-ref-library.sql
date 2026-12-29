-- Searchable reference library (RAG). Page images live in `books`; these hold the extracted text and
-- the search chunks. LOCAL ONLY: excluded from scripts/sync_to_do.py (copyrighted book text).
-- The LanceDB index in ~/liturgio/ref-index/ is rebuilt from ref_chunk by
-- propers-parser/tools/ref_index.py.

CREATE TABLE IF NOT EXISTS ref_page_text (
    book             VARCHAR(40)  NOT NULL,
    printed_page_num VARCHAR(16)  NOT NULL COMMENT 'books.printed_page_num',
    pdf_page         INT          NOT NULL COMMENT '1-based page in the source PDF (reading order)',
    running_head     VARCHAR(255) NULL,
    page_text        MEDIUMTEXT   NOT NULL COMMENT 'Body text, one printed row per line',
    red_rows         JSON         NOT NULL COMMENT '0-based line numbers of page_text printed in red',
    engine           VARCHAR(80)  NOT NULL COMMENT 'Where the text came from, e.g. PDF text layer',
    PRIMARY KEY (book, printed_page_num),
    CONSTRAINT fk_rpt_page FOREIGN KEY (book, printed_page_num)
        REFERENCES books (book, printed_page_num) ON UPDATE CASCADE ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS ref_chunk (
    book            VARCHAR(40)   NOT NULL,
    seq             INT           NOT NULL COMMENT 'Reading order within the book',
    toc_path        VARCHAR(512)  NOT NULL DEFAULT '',
    context         VARCHAR(255)  NOT NULL DEFAULT '' COMMENT 'Current day and hour headings',
    first_page      VARCHAR(16)   NOT NULL,
    last_page       VARCHAR(16)   NOT NULL,
    chunk_text      MEDIUMTEXT    NOT NULL,
    chunker_version VARCHAR(16)   NOT NULL,
    PRIMARY KEY (book, seq)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
