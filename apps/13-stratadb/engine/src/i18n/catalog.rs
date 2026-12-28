//! 文案目录：键 → [中文, 日本語, English]。
//! 新增文案时三种语言必须同时提供，占位符（`{name}`）必须一致——测试会检查。

pub static CATALOG: &[(&str, [&str; 3])] = &[
    ("err.io", ["读写失败（{what}）：{detail}", "入出力に失敗しました（{what}）：{detail}", "I/O error ({what}): {detail}"]),
    (
        "err.locked",
        [
            "数据目录 {dir} 正被另一个进程使用（例如正在运行的服务）。请先停止它。",
            "データディレクトリ {dir} は別のプロセス（実行中のサーバーなど）が使用しています。先に停止してください。",
            "Data directory {dir} is in use by another process (for example a running server). Stop it first.",
        ],
    ),
    (
        "err.fatal",
        [
            "存储出现不可恢复的错误，数据库已转为只读，请检查磁盘后重启：{detail}",
            "ストレージで回復できないエラーが発生したため、データベースは読み取り専用になりました。ディスクを確認して再起動してください：{detail}",
            "The storage hit an unrecoverable error and the database is now read-only; check the disk and restart: {detail}",
        ],
    ),
    (
        "err.write_stalled",
        [
            "写入被拒绝：后台刷盘 / 合并持续失败（磁盘可能已满）：{detail}",
            "書き込みを拒否しました：バックグラウンドのフラッシュ／コンパクションが失敗し続けています（ディスクがいっぱいの可能性があります）：{detail}",
            "Write rejected: background flush/compaction keeps failing (the disk may be full): {detail}",
        ],
    ),
    ("err.shutting_down", ["数据库正在关闭", "データベースは停止処理中です", "The database is shutting down"]),
    ("err.key_too_large", ["键太长（最多 {max} 字节）", "キーが長すぎます（最大 {max} バイト）", "Key is too long (at most {max} bytes)"]),
    ("err.batch_too_large", ["写批次太大（最多 {max} 字节）", "書き込みバッチが大きすぎます（最大 {max} バイト）", "Write batch is too large (at most {max} bytes)"]),
    ("err.seq_exhausted", ["序列号已用尽", "シーケンス番号を使い切りました", "Sequence numbers are exhausted"]),
    ("err.internal", ["内部错误：{detail}", "内部エラー：{detail}", "Internal error: {detail}"]),
    (
        "err.log_broken",
        [
            "日志文件 {file} 在一次失败的写入后无法恢复到完好状态，已停止写入",
            "ログファイル {file} は書き込み失敗のあと正常な状態に戻せなかったため、書き込みを停止しました",
            "Log file {file} could not be restored to a clean state after a failed write; writes are disabled",
        ],
    ),
    ("err.wal_sync", ["预写日志 {file} 落盘（fsync）失败：{detail}", "先行書き込みログ {file} の fsync に失敗しました：{detail}", "fsync of write-ahead log {file} failed: {detail}"]),
    (
        "err.sst_version",
        ["表文件 {file} 的格式版本 {version} 不受支持", "テーブルファイル {file} のフォーマットバージョン {version} には対応していません", "Table file {file} has unsupported format version {version}"],
    ),
    (
        "err.corrupt.log_header",
        ["数据损坏：日志文件 {file} 的文件头无效", "データ破損：ログファイル {file} のヘッダーが不正です", "Corruption: log file {file} has an invalid header"],
    ),
    (
        "err.corrupt.log_record",
        [
            "数据损坏：日志文件 {file} 偏移 {offset} 处的记录校验失败",
            "データ破損：ログファイル {file} のオフセット {offset} にあるレコードのチェックサムが一致しません",
            "Corruption: record at offset {offset} of log file {file} failed its checksum",
        ],
    ),
    (
        "err.corrupt.wal_batch",
        [
            "数据损坏：预写日志 {file} 偏移 {offset} 处的批次无法解码或序列号不连续",
            "データ破損：先行書き込みログ {file} のオフセット {offset} にあるバッチをデコードできないか、シーケンス番号が連続していません",
            "Corruption: batch at offset {offset} of write-ahead log {file} cannot be decoded or breaks the sequence",
        ],
    ),
    (
        "err.corrupt.sst_footer",
        ["数据损坏：表文件 {file} 的文件尾无效或文件被截断", "データ破損：テーブルファイル {file} のフッターが不正か、ファイルが途中で切れています", "Corruption: table file {file} has an invalid footer or is truncated"],
    ),
    (
        "err.corrupt.sst_block",
        [
            "数据损坏：表文件 {file} 偏移 {offset} 处的数据块校验失败",
            "データ破損：テーブルファイル {file} のオフセット {offset} にあるブロックのチェックサムが一致しません",
            "Corruption: block at offset {offset} of table file {file} failed its checksum",
        ],
    ),
    (
        "err.corrupt.sst_content",
        ["数据损坏：表文件 {file} 的内容不一致（{detail}）", "データ破損：テーブルファイル {file} の内容に矛盾があります（{detail}）", "Corruption: table file {file} is inconsistent ({detail})"],
    ),
    (
        "err.corrupt.size_mismatch",
        [
            "数据损坏：{file} 的大小应为 {expected} 字节，实际为 {actual} 字节",
            "データ破損：{file} のサイズは {expected} バイトのはずですが、実際は {actual} バイトです",
            "Corruption: {file} should be {expected} bytes but is {actual} bytes",
        ],
    ),
    ("err.corrupt.missing_file", ["数据损坏：缺少文件 {file}", "データ破損：ファイル {file} が見つかりません", "Corruption: file {file} is missing"]),
    (
        "err.corrupt.manifest",
        ["数据损坏：清单文件 {file} 无效（{detail}）", "データ破損：マニフェスト {file} が不正です（{detail}）", "Corruption: manifest {file} is invalid ({detail})"],
    ),
    (
        "err.corrupt.current",
        [
            "数据损坏：{file} 文件缺失或内容无效（目录里有数据文件，不能当作新库打开）",
            "データ破損：{file} ファイルが存在しないか内容が不正です（データファイルがあるため、新規データベースとしては開けません）",
            "Corruption: the {file} file is missing or invalid (data files exist, so this cannot be opened as a new database)",
        ],
    ),
    ("err.dest_not_empty", ["目标目录 {dir} 已存在且不为空", "出力先ディレクトリ {dir} は既に存在し、空ではありません", "Destination directory {dir} already exists and is not empty"]),
    ("err.dir_not_found", ["目录 {dir} 不存在", "ディレクトリ {dir} が存在しません", "Directory {dir} does not exist"]),
    ("err.not_a_database", ["{dir} 不是 StrataDB 的数据目录", "{dir} は StrataDB のデータディレクトリではありません", "{dir} is not a StrataDB data directory"]),
];
