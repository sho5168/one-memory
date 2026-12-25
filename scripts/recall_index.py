"""端末ごとの SQLite 索引（依頼ごとの先回りの記憶 memory_recall.py が引く）。標準ライブラリだけ（sqlite3）。どの失敗でも会話を止めない。

- 置き場: 記憶フォルダの外。既定は ~/.work-agent/index/one-memory-<記憶フォルダの絶対パスの sha1 の先頭16文字>.sqlite（環境変数 WORK_AGENT_INDEX_DIR でフォルダを変えられる）。
  クラウドドライブで同期される記憶フォルダの中には作らない（端末ごとの作り物。消えても memory_compile.py が作り直す）。
  環境変数 WORK_AGENT_INDEX_DB=0 のときは使わず、従来どおり .agent/build/index.json・cache.json を作る。
- 表（版は meta の schema。合わない・壊れているときは黙って消して作り直す）:
  - files(rel, mtime_ns, size, kind, hash, entry): 原本ファイルごとの読んだ結果（旧 cache.json の項目。entry は JSON で、行の一覧 a は atoms 側に入れるので持たない）。
    hash は、読んだとき更新時刻が「今」に近かったファイルだけの中身の指紋（更新時刻が粗い環境で、同じ大きさの書き換えを見逃さない）
  - atoms(rowid, file, text, date, kind, key, len, grp, mt): 行。kind は原本の種類（decisions / theme / diary / ledger）。key は台帳の件の ID（置き換えを見るため）、len は語の数、
    grp は、あとで「似たメモのまとまり」を足すための空き、mt は元ファイルの更新時刻（秒。全文検索の順位が同じ行は新しいほうを先に拾うため）
  - replaced(key, file): 「（置換: ^ID）」の印。どのファイルで置き換えられても、その key の行は引かない（台帳の分の file は LEDGER_MARK）
  - 全文: FTS5 の atoms_fts（内容を持たない表。bm25 の順位づけのため位置も持つ（detail=none だと bm25 が常に0になる）。語は空白で区切った terms_of() の語そのまま。tokenize=ascii なので、日本語の2文字組もそのまま残る）と、語ごとの行数を引く fts5vocab の atoms_vocab。
    FTS5 が使えない（作れない）ときは postings(term, atom) の表に切り替える（引き方は同じ）
  - meta(key, value): schema・banned（禁止語の署名）・fts・fingerprint・generated・derived_ok など
- 行数の上限は無い（旧 index.json の MAX_ATOMS=20000 のような、古いテーマ別ファイルの行を黙って落とすことはしない）。
- 作る側（memory_compile.py。ファイルのロックの中）は Builder、引く側（memory_recall.py。読み取り専用で開く。作らない）は Reader。
- 将来、ベクトルの表（atoms の rowid に対応）を足せるよう、atoms の rowid を行の識別子にしている。
"""
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

SCHEMA_VERSION = 1
ENV_DIR = 'WORK_AGENT_INDEX_DIR'
ENV_OFF = 'WORK_AGENT_INDEX_DB'
ENV_SPAWN_OFF = 'WORK_AGENT_INDEX_SPAWN'
LEDGER_MARK = '\0ledger'
MAX_QUERY_TERMS = 40       # 全文検索に渡す依頼文の語の数の上限（まれな語から）
MAX_RARE_TERMS = 8         # 「まれな語」の数の上限
RARE_MIN = 1000            # この行数以下の語は、まれな語とみなす
RARE_RATE = 0.01           # 全部の行のこの割合以下の語も、まれな語とみなす
CANDIDATES = 200          # 全文検索で拾う候補の数（そのあと memory_recall が従来の式で点数をつけ直す）
BUILD_TIMEOUT = 5.0
READ_TIMEOUT = 0.25
SPAWN_GAP_SECONDS = 120   # 背景の作り直しを起動する間隔の下限
TERM_BATCH = 500

SCHEMA = (
    'CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)',
    'CREATE TABLE files(rel TEXT PRIMARY KEY, mtime_ns INTEGER, size INTEGER, kind TEXT, hash TEXT, entry TEXT)',
    'CREATE TABLE atoms(rowid INTEGER PRIMARY KEY, file TEXT, text TEXT, date TEXT, kind TEXT, key TEXT, len INTEGER, grp TEXT, mt INTEGER)',
    'CREATE INDEX atoms_file ON atoms(file)',
    'CREATE INDEX atoms_key ON atoms(key) WHERE key IS NOT NULL',
    'CREATE TABLE replaced(key TEXT, file TEXT)',
    'CREATE INDEX replaced_key ON replaced(key)',
    'CREATE INDEX replaced_file ON replaced(file)',
)


def enabled():
    """SQLite の索引を使うか（WORK_AGENT_INDEX_DB=0 で止める）。"""
    return (os.environ.get(ENV_OFF) or '').strip() != '0'


def index_dir():
    env = (os.environ.get(ENV_DIR) or '').strip()
    return Path(env).expanduser() if env else Path.home() / '.work-agent' / 'index'


def db_path(vault):
    digest = hashlib.sha1(str(Path(vault).resolve()).encode('utf-8')).hexdigest()[:16]
    return index_dir() / ('one-memory-' + digest + '.sqlite')   # プラグインごとに分ける（版の違う写し同士で作り直し合わない）


def _remove_db_files(path):
    for suffix in ('', '-wal', '-shm', '-journal'):
        try:
            os.remove(str(path) + suffix)
        except OSError:
            pass


def _clear(conn):
    """索引の中の表を全部消す（ファイルを消せなかったとき用）。全文索引の仮想表を先に消し、残りの表を消す。"""
    rows = conn.execute("SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()
    for name, sql in rows:
        if (sql or '').upper().startswith('CREATE VIRTUAL'):
            conn.execute('DROP TABLE IF EXISTS "%s"' % name.replace('"', '""'))
    for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        conn.execute('DROP TABLE IF EXISTS "%s"' % name.replace('"', '""'))

def drop(vault):
    """索引を消す（作り直せる作り物）。"""
    try:
        _remove_db_files(db_path(vault))
    except Exception:
        pass


def _create_fts(conn):
    conn.execute("CREATE VIRTUAL TABLE atoms_fts USING fts5(terms, content='', tokenize='ascii')")
    conn.execute("CREATE VIRTUAL TABLE atoms_vocab USING fts5vocab(atoms_fts, 'row')")


def _create_postings(conn):
    conn.execute('CREATE TABLE postings(term TEXT, atom INTEGER, PRIMARY KEY(term, atom)) WITHOUT ROWID')
    conn.execute('CREATE INDEX postings_atom ON postings(atom)')


def _quote(term):
    return '"%s"' % term.replace('"', '""')


def _chunks(items, size=TERM_BATCH):
    items = list(items)
    for start in range(0, len(items), size):
        yield items[start:start + size]


class Builder(object):
    """書く側。open() で開き、begin() ... commit() の1回の取引で差分を入れる（途中で失敗したら rollback。壊れたら呼び出し側が drop）。"""

    def __init__(self, conn, path, fts, fresh):
        self.conn, self.path, self.fts, self.fresh = conn, path, fts, fresh
        self.changed = False
        self._next = None

    @classmethod
    def open(cls, vault, signature):
        """索引を開く。無い・版や禁止語の署名が違う・壊れているときは、黙って消して作り直す。"""
        path = db_path(vault)
        for attempt in (0, 1):
            conn = None
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                existed = path.is_file()
                conn = sqlite3.connect(str(path), timeout=BUILD_TIMEOUT, isolation_level=None)
                conn.execute('PRAGMA journal_mode=WAL')
                conn.execute('PRAGMA synchronous=NORMAL')
                if existed:
                    meta = dict(conn.execute('SELECT key, value FROM meta').fetchall())
                    if (meta.get('schema') == str(SCHEMA_VERSION) and meta.get('banned') == signature and meta.get('complete') == '1'
                            and meta.get('fts') in ('0', '1')):
                        conn.execute('SELECT 1 FROM atoms LIMIT 1').fetchall()
                        return cls(conn, path, meta['fts'] == '1', False)
                    conn.close()
                    conn = None
                    _remove_db_files(path)
                    conn = sqlite3.connect(str(path), timeout=BUILD_TIMEOUT, isolation_level=None)
                    conn.execute('PRAGMA journal_mode=WAL')
                    conn.execute('PRAGMA synchronous=NORMAL')
                    _clear(conn)   # Windows では、ほかの接続が開いているとファイルを消せない。そのときは中の表を消して作り直す
                conn.execute('BEGIN IMMEDIATE')
                for statement in SCHEMA:
                    conn.execute(statement)
                try:
                    _create_fts(conn)
                    fts = True
                except sqlite3.OperationalError:
                    _create_postings(conn)
                    fts = False
                conn.execute('INSERT INTO meta VALUES(?, ?)', ('schema', str(SCHEMA_VERSION)))
                conn.execute('INSERT INTO meta VALUES(?, ?)', ('banned', signature))
                conn.execute('INSERT INTO meta VALUES(?, ?)', ('fts', '1' if fts else '0'))
                conn.execute('INSERT INTO meta VALUES(?, ?)', ('complete', '0'))
                conn.execute('COMMIT')
                return cls(conn, path, fts, True)
            except sqlite3.Error:
                if conn is not None:
                    try:
                        conn.close()
                    except sqlite3.Error:
                        pass
                _remove_db_files(path)
                if attempt:
                    raise
        raise sqlite3.DatabaseError('索引を開けませんでした')

    def close(self):
        try:
            self.conn.close()
        except sqlite3.Error:
            pass

    def begin(self):
        self.conn.execute('BEGIN IMMEDIATE')

    def commit(self):
        self.conn.execute('COMMIT')

    def rollback(self):
        try:
            self.conn.execute('ROLLBACK')
        except sqlite3.Error:
            pass

    def set_meta(self, **values):
        self.conn.executemany('INSERT OR REPLACE INTO meta VALUES(?, ?)', [(k, str(v)) for k, v in values.items()])

    def get_meta(self, key, default=None):
        row = self.conn.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()
        return row[0] if row else default

    def known_files(self):
        """{相対パス: (mtime_ns, size, kind, hash)}"""
        return dict((r[0], tuple(r[1:])) for r in self.conn.execute('SELECT rel, mtime_ns, size, kind, hash FROM files'))

    def entry(self, rel):
        row = self.conn.execute('SELECT entry FROM files WHERE rel=?', (rel,)).fetchone()
        return _loads(row[0]) if row else None

    def theme_entries(self):
        """[(相対パス, 項目)]（テーマ別ファイル全部）。"""
        for rel, text in self.conn.execute("SELECT rel, entry FROM files WHERE kind='theme' ORDER BY rel"):
            entry = _loads(text)
            if entry is not None:
                yield rel, entry

    def clear_hash(self, rel):
        self.conn.execute('UPDATE files SET hash=NULL WHERE rel=?', (rel,))

    def atom_count(self):
        return self.conn.execute('SELECT COUNT(*) FROM atoms').fetchone()[0]

    def _next_rowid(self):
        if self._next is None:
            self._next = (self.conn.execute('SELECT COALESCE(MAX(rowid), 0) FROM atoms').fetchone()[0] or 0) + 1
        value = self._next
        self._next += 1
        return value

    def _drop_atoms(self, where, args, terms_fn):
        """条件に合う行を、全文の表・postings・atoms から消す。terms_fn(text) は、入れたときと同じ語の一覧を返す。"""
        rows = self.conn.execute('SELECT rowid, text FROM atoms WHERE ' + where, args).fetchall()
        if not rows:
            return 0
        if self.fts:
            self.conn.executemany("INSERT INTO atoms_fts(atoms_fts, rowid, terms) VALUES('delete', ?, ?)",
                                  [(number, ' '.join(terms_fn(text))) for number, text in rows])
        else:
            self.conn.executemany('DELETE FROM postings WHERE term=? AND atom=?',
                                  [(term, number) for number, text in rows for term in terms_fn(text)])
        self.conn.executemany('DELETE FROM atoms WHERE rowid=?', [(number,) for number, text in rows])
        self.changed = True
        return len(rows)

    def _add_atoms(self, rows):
        """rows: [(file, text, date, kind, key, len, terms の一覧, 元ファイルの更新時刻（秒）)]。"""
        if not rows:
            return
        atom_rows, fts_rows, post_rows = [], [], []
        for file, text, date, kind, key, length, terms, mtime in rows:
            number = self._next_rowid()
            atom_rows.append((number, file, text, date, kind, key, length, None, mtime))
            if self.fts:
                fts_rows.append((number, ' '.join(terms)))
            else:
                post_rows.extend((term, number) for term in terms)
        self.conn.executemany('INSERT INTO atoms(rowid, file, text, date, kind, key, len, grp, mt) VALUES(?,?,?,?,?,?,?,?,?)', atom_rows)
        if self.fts:
            self.conn.executemany('INSERT INTO atoms_fts(rowid, terms) VALUES(?, ?)', fts_rows)
        else:
            self.conn.executemany('INSERT OR IGNORE INTO postings(term, atom) VALUES(?, ?)', post_rows)
        self.changed = True

    def remove_file(self, rel, terms_fn):
        """原本が無くなった・読めなくなったファイルの行・置換の印・控えを消す。terms_fn(text, alias の語の集合)。"""
        old = self.entry(rel)
        alias = _alias_terms(old, terms_fn)
        self._drop_atoms("file=? AND kind!='ledger'", (rel,), lambda text: terms_fn(text, alias))
        self.conn.execute('DELETE FROM replaced WHERE file=?', (rel,))
        self.conn.execute('DELETE FROM files WHERE rel=?', (rel,))
        self.changed = True

    def put_file(self, rel, mtime_ns, size, kind, digest, entry, atoms, replaced, terms_fn):
        """ファイル1つの行・置換の印・控えを入れ替える。atoms: [(text, date, key)]（入れる行。禁止語のパスなら空）。
        entry: 読んだ結果（行の一覧 a は持たない）。replaced: このファイルが置き換えた件の ID。"""
        old = self.conn.execute('SELECT entry FROM files WHERE rel=?', (rel,)).fetchone()
        if old is not None:
            old_alias = _alias_terms(_loads(old[0]), terms_fn)
            self._drop_atoms("file=? AND kind!='ledger'", (rel,), lambda text: terms_fn(text, old_alias))
            self.conn.execute('DELETE FROM replaced WHERE file=?', (rel,))
        alias = _alias_terms(entry, terms_fn)
        rows = []
        for text, date, key in atoms:
            terms, length = terms_fn.both(text, alias)
            rows.append((rel, text, date, kind, key, length, terms, mtime_ns // 1000000000))
        self._add_atoms(rows)
        self.conn.executemany('INSERT INTO replaced(key, file) VALUES(?, ?)', [(k, rel) for k in sorted(set(replaced))])
        self.conn.execute('INSERT OR REPLACE INTO files(rel, mtime_ns, size, kind, hash, entry) VALUES(?,?,?,?,?,?)',
                          (rel, mtime_ns, size, kind, digest, json.dumps(entry, ensure_ascii=False, separators=(',', ':'))))
        self.changed = True

    def put_stat(self, rel, mtime_ns, size, kind):
        """行を読まないファイル（台帳）の、更新時刻・大きさだけの控え。"""
        self.conn.execute('INSERT OR REPLACE INTO files(rel, mtime_ns, size, kind, hash, entry) VALUES(?,?,?,?,NULL,?)', (rel, mtime_ns, size, kind, '{}'))

    def replace_ledger(self, atoms, replaced, terms_fn, mtimes=None):
        """台帳の分（毎回読み直す）を入れ替える。atoms: [(file, text, date, key)]。mtimes: {ファイル: 更新時刻（ナノ秒）}。同じ内容なら何もしない。"""
        mtimes = mtimes or {}
        have = set(self.conn.execute("SELECT file, text, date, key FROM atoms WHERE kind='ledger'"))
        have_replaced = set(r[0] for r in self.conn.execute('SELECT key FROM replaced WHERE file=?', (LEDGER_MARK,)))
        want = set((f, t, d, k) for f, t, d, k in atoms)
        if have == want and have_replaced == set(replaced):
            return
        self._drop_atoms("kind='ledger'", (), lambda text: terms_fn(text, ()))
        self.conn.execute('DELETE FROM replaced WHERE file=?', (LEDGER_MARK,))
        seen, rows = set(), []
        for file, text, date, key in atoms:
            if (file, text) in seen:
                continue
            seen.add((file, text))
            terms, length = terms_fn.both(text, ())
            rows.append((file, text, date, 'ledger', key, length, terms, mtimes.get(file, 0) // 1000000000))
        self._add_atoms(rows)
        self.conn.executemany('INSERT INTO replaced(key, file) VALUES(?, ?)', [(k, LEDGER_MARK) for k in sorted(set(replaced))])
        self.changed = True

    def stats(self):
        count, total = self.conn.execute('SELECT COUNT(*), COALESCE(SUM(len), 0) FROM atoms').fetchone()
        return count, total


def _loads(text):
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else None
    except (TypeError, ValueError):
        return None


def _alias_terms(entry, terms_fn):
    """テーマ別ファイルの項目の別名（冒頭の枠の aliases）から、そのファイルの全部の行に足す検索の語の集合。"""
    if not isinstance(entry, dict) or not isinstance(entry.get('f'), dict):
        return frozenset()
    aliases = entry['f'].get('aliases') or ()
    return frozenset(terms_fn.alias(aliases))


class Reader(object):
    """引く側。読み取り専用で開く（索引を作らない・書かない）。"""

    def __init__(self, conn, fts, meta):
        self.conn, self.fts, self.meta = conn, fts, meta
        self.count = int(meta.get('atom_count') or 0)
        self.len_sum = int(meta.get('len_sum') or 0)
        self.fingerprint = meta.get('fingerprint') or ''
        self._aliases = {}

    @classmethod
    def open(cls, vault):
        """作ってある索引を読み取り専用で開く。無い・版が違う・作りかけ・壊れているときは None。"""
        conn = None
        try:
            path = db_path(vault)
            if not path.is_file():
                return None
            conn = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=READ_TIMEOUT, isolation_level=None)
            meta = dict(conn.execute('SELECT key, value FROM meta').fetchall())
            if meta.get('schema') != str(SCHEMA_VERSION) or meta.get('complete') != '1' or meta.get('fts') not in ('0', '1'):
                conn.close()
                return None
            return cls(conn, meta['fts'] == '1', meta)
        except Exception:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
            return None

    def close(self):
        try:
            self.conn.close()
        except Exception:
            pass

    def candidates(self, frequency, limit=CANDIDATES):
        """依頼文の語（frequency: {語: その語を含む行の数}）のうち2語以上を含む行の rowid を、全文検索の順（FTS5 の bm25。同じ順位は元ファイルの新しい順）で最大 limit 件。
        置き換えられた件の行は除く。ありふれた語だけで2語そろう行は拾わない（その語の全部の行を舐めると遅いため。少なくとも1語はまれな語を含む行を拾う）。"""
        terms = sorted(frequency, key=lambda t: (frequency[t], t))
        terms = [t for t in terms if frequency[t] > 0][:MAX_QUERY_TERMS]
        if len(terms) < 2:
            return []
        rare_limit = max(RARE_MIN, int(self.count * RARE_RATE))
        rare = [t for t in terms if frequency[t] <= rare_limit][:MAX_RARE_TERMS] or terms[:1]
        replaced = ('(a.key IS NULL OR NOT EXISTS (SELECT 1 FROM replaced r WHERE r.key = a.key))')
        if self.fts:
            clauses = []
            for term in rare:
                others = [t for t in terms if t != term]
                clauses.append('(%s AND (%s))' % (_quote(term), ' OR '.join(_quote(t) for t in others)))
            rows = self.conn.execute(
                'SELECT atoms_fts.rowid FROM atoms_fts JOIN atoms a ON a.rowid = atoms_fts.rowid '
                'WHERE atoms_fts MATCH ? AND ' + replaced + ' ORDER BY bm25(atoms_fts), a.mt DESC LIMIT ?', (' OR '.join(clauses), limit)).fetchall()
            return [r[0] for r in rows]
        # FTS5 なし: 全文検索と同じ条件（まれな語を1語以上含み、全体で2語以上そろう行）を postings で引く。順は、そろった語の多い順・元ファイルの新しい順
        marks_all = ','.join('?' * len(terms))
        marks_rare = ','.join('?' * len(rare))
        # まれな語の行から始め、その行の語だけを数える（ありふれた語の全部の行は舐めない）
        rows = self.conn.execute(
            'SELECT p.atom FROM postings p JOIN atoms a ON a.rowid = p.atom '
            'WHERE p.atom IN (SELECT r.atom FROM postings r WHERE r.term IN (%s)) AND p.term IN (%s) AND %s GROUP BY p.atom '
            'HAVING COUNT(*) >= 2 ORDER BY COUNT(*) DESC, a.mt DESC, p.atom LIMIT ?'
            % (marks_rare, marks_all, replaced), list(rare) + list(terms) + [limit]).fetchall()
        return [r[0] for r in rows]

    def document_frequency(self, terms):
        """{語: その語を含む行の数}（FTS5 は fts5vocab。無ければ postings の数）。"""
        result = {}
        for chunk in _chunks(sorted(terms)):
            marks = ','.join('?' * len(chunk))
            if self.fts:
                sql = 'SELECT term, doc FROM atoms_vocab WHERE term IN (%s)' % marks
            else:
                sql = 'SELECT term, COUNT(*) FROM postings WHERE term IN (%s) GROUP BY term' % marks
            result.update(self.conn.execute(sql, chunk).fetchall())
        return result

    def atoms(self, numbers):
        """{rowid: (file, text, date, kind, key, len)}"""
        result = {}
        for chunk in _chunks(numbers):
            marks = ','.join('?' * len(chunk))
            for row in self.conn.execute('SELECT rowid, file, text, date, kind, key, len FROM atoms WHERE rowid IN (%s)' % marks, chunk):
                result[row[0]] = row[1:]
        return result

    def file_stat(self, rel):
        """索引を作ったときの [mtime_ns, size]。無ければ None。"""
        row = self.conn.execute('SELECT mtime_ns, size FROM files WHERE rel=?', (rel,)).fetchone()
        return [row[0], row[1]] if row else None

    def aliases(self, rel, terms_fn):
        """そのファイルの別名の語の集合（キャッシュあり）。"""
        if rel not in self._aliases:
            row = self.conn.execute('SELECT entry FROM files WHERE rel=?', (rel,)).fetchone()
            self._aliases[rel] = _alias_terms(_loads(row[0]) if row else None, terms_fn)
        return self._aliases[rel]


class FilesView(object):
    """index['files'] と同じ使い方（.get(相対パス) → [更新時刻, 大きさ] か None）で、索引の files の表を引く。"""

    def __init__(self, reader):
        self.reader = reader

    def get(self, rel, default=None):
        try:
            found = self.reader.file_stat(rel)
        except Exception:
            found = None
        return default if found is None else found


# ---- セッション開始で、作り直しを背景で起動する ---------------------------------------

def _newest_cheap_change(vault, names):
    """記憶フォルダの変化を、安く（数十回の stat で）調べる。決定ログ・月別フォルダ・日記・台帳・最上位のフォルダの更新時刻の最大（ナノ秒）。"""
    newest = 0
    candidates = [vault]
    for key in ('decisions', 'diary', 'ledger'):
        value = names.get(key)
        if value:
            candidates.append(vault / value)
    decisions = names.get('decisions')
    if decisions:
        import vault_names
        candidates.append(vault / vault_names.monthly_dir(names))
    try:
        with os.scandir(str(vault)) as handle:
            candidates.extend(Path(e.path) for e in handle if e.is_dir() and not e.name.startswith('.'))
    except OSError:
        pass
    for path in candidates:
        try:
            newest = max(newest, os.stat(str(path)).st_mtime_ns)
        except OSError:
            continue
    return newest


def needs_build(vault, names):
    """索引を作る・作り直すとよいか（無い・読めない・記憶フォルダの安く分かる変化より古い）。"""
    path = db_path(vault)
    try:
        if not path.is_file():
            return True
        reader = Reader.open(vault)
        if reader is None:
            return True
        built = int(reader.meta.get('built_ns') or 0)
        reader.close()
        return built < _newest_cheap_change(Path(vault), names)
    except Exception:
        return True


def spawn_build(vault):
    """memory_compile.py を、待たずに別のプロセスで起動する（標準の入出力は捨てる）。起動できたか。短い間に何度も起動しないよう、印のファイルの時刻で間隔をあける。"""
    try:
        path = db_path(vault)
        path.parent.mkdir(parents=True, exist_ok=True)
        mark = path.with_suffix('.building')
        try:
            if time.time() - os.stat(str(mark)).st_mtime < SPAWN_GAP_SECONDS:
                return False
        except OSError:
            pass
        with open(str(mark), 'w') as stream:
            stream.write('0')
        script = Path(__file__).resolve().with_name('memory_compile.py')
        kwargs = {'stdin': subprocess.DEVNULL, 'stdout': subprocess.DEVNULL, 'stderr': subprocess.DEVNULL, 'close_fds': True}
        if os.name == 'nt':
            kwargs['creationflags'] = 0x00000008 | 0x00000200 | 0x08000000   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
        else:
            kwargs['start_new_session'] = True
        subprocess.Popen([sys.executable, '-X', 'utf8', str(script), '--vault', str(vault)], **kwargs)
        return True
    except Exception:
        return False


def ensure_built_in_background(vault, names=None):
    """セッション開始用。索引が無い・古いとき、背景で作り直しを起動する。何も待たない・何も出さない・失敗しても何も起きない。"""
    try:
        if not enabled() or (os.environ.get(ENV_SPAWN_OFF) or '').strip() == '0':
            return False
        if names is None:
            import vault_names
            names = vault_names.load(vault)
        if needs_build(Path(vault), names):
            return spawn_build(vault)
    except Exception:
        pass
    return False
