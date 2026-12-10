"""外側のプラグインが、記憶のスクリプトへ足すための、小さく汎用の差し込み口。標準ライブラリだけ（Python 3.9 互換）。

外側のプラグインは、自分の scripts/ に memory_extension.py を置く（one-memory には無い。あれば読む）。
共有のスクリプトは、このモジュール経由で次の名前だけを見る（どれも省略できる。無ければ何も変わらない）。契約は docs/extension.md。

- NAMES: {設定ファイルの「起点ファイルの実名」の役割名: (キー, 既定名)}。vault_names が読む実名のキーを足す
- FOLDER_KEYS: NAMES のうち、フォルダのキー（名前の末尾の / を取る）。記憶のテーマ別フォルダではないので memory_compile は索引に入れない
- ROOT_FILE_KEYS: NAMES のうち、記憶フォルダの直下に置いてよいファイルのキー（vault_check の「余計なファイル」にしない）
- KEY_HEADINGS: セッション開始の文脈に入れる設定ファイルの節の見出し（先頭の語）を足す
- context_sections(vault, names, host, side_effects): 文脈に足す文章のリスト。vault・names が None のときはコネクタ経由
- doctor_items(host): doctor の点検項目のリスト
- add_arguments(parser) / prepare_setup(args): setup.py の引数を足す・指定の検査と、設定を書く関数（config_file, out を受ける）を返す
- starter_folders(names): setup.py が作るフォルダ [(実名, 雛形のフォルダ名)] を足す
- starter_files(names): 記憶フォルダの直下に、無いときだけ作るファイル [(実名, 本文)]（setup.py と、定期の直し migrate.py の段 0004-starter-files）
- starter_text(template_name, text, names): setup.py が写す雛形の本文を加工する
- VAULT_FOLDER_NAME: setup.py が新しく作るときの既定のフォルダ名
"""

import sys

_ext = None          # 先に決めておく（memory_extension が循環 import で、読み込み途中のこのモジュールを見ても NameError にならない）
_loaded = False      # 読み込みを試したか。最初の get / call / has_extension のときに1回だけ試す（遅延読み込み）
_error = None        # 読み込みに失敗したときの理由（doctor が報告する）


def _load():
    """memory_extension を1回だけ読む。無い（ImportError）なら無いものとして動く。壊れている（それ以外の例外）ときは、
    差し込みなしで動き続けるが、理由を load_error() に残し、標準エラーへ1回だけ知らせる（会話は止めない）。"""
    global _ext, _loaded, _error
    if _loaded:
        return
    _loaded = True
    try:
        import memory_extension
        _ext = memory_extension
    except ImportError as error:
        if getattr(error, 'name', None) not in (None, 'memory_extension'):
            _fail(error)   # 差し込みの中で別のモジュールが無いときは、差し込みが壊れている
    except Exception as error:
        _fail(error)


def _fail(error):
    global _error
    _error = '%s: %s' % (error.__class__.__name__, error)
    try:
        sys.stderr.write('[memory_hooks] memory_extension を読み込めませんでした（差し込みなしで続けます）: %s\n' % _error)
    except Exception:
        pass


def load_error():
    """memory_extension の読み込みに失敗した理由。失敗していなければ None（doctor が使う）。"""
    _load()
    return _error


def has_extension():
    _load()
    return _ext is not None


def get(name, default=None):
    """差し込み口の値。無ければ default。"""
    _load()
    return getattr(_ext, name, default) if _ext is not None else default


def call(name, *args, **kwargs):
    """差し込み口の関数を呼ぶ。無い・失敗したときは None（共有のスクリプトは、失敗で止まらない）。"""
    func = get(name)
    if not callable(func):
        return None
    try:
        return func(*args, **kwargs)
    except Exception:
        return None
